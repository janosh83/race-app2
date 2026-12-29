"""Order, retries and delivery status of registration emails."""
import logging
import socket
import time
from datetime import datetime, timedelta

import pytest

from app import db, mail
from app.models import (
    Race, RaceCategory, Registration, RegistrationEmailLog, RegistrationPaymentAttempt, Team, User,
)
from app.services.email_service import EmailService
from app.services.email_tracking_service import apply_brevo_event, queue_registration_email, send_queued_email
from app.utils import utc_now

CONFIRMATION = 'registration_confirmation'


@pytest.fixture
def paid_checkout(test_app, monkeypatch):
    """A two-member team whose Stripe checkout is about to be confirmed."""
    test_app.config.update(REGISTRATION_ADMIN_EMAILS=['admin@example.com'])
    with test_app.app_context():
        now = utc_now()
        race = Race(
            name='Race', description='', start_showing_checkpoints_at=now, end_showing_checkpoints_at=now,
            start_logging_at=now, end_logging_at=now,
        )
        category = RaceCategory(name='Open')
        team = Team(name='Owls')
        for name in ('ann', 'bob'):
            user = User(name=name, email=f'{name}@example.com')
            user.set_password('password')
            team.members.append(user)
        db.session.add_all([race, category, team])
        db.session.flush()
        registration = Registration(race_id=race.id, team_id=team.id, race_category_id=category.id)
        db.session.add(registration)
        db.session.flush()
        db.session.add(RegistrationPaymentAttempt(
            registration_id=registration.id, stripe_session_id='cs_1', payment_type='team', status='pending',
        ))
        db.session.commit()
        ids = {'race': race.id, 'team': team.id, 'registration': registration.id}

    monkeypatch.setattr('app.routes.race_api.registration.get_checkout_receipt_url', lambda **kwargs: None)
    monkeypatch.setattr('app.routes.race_api.registration.construct_stripe_event', lambda **kwargs: {
        'type': 'checkout.session.completed',
        'data': {'object': {'id': 'cs_1', 'metadata': {
            'race_id': str(ids['race']), 'team_id': str(ids['team']), 'payment_type': 'team',
        }}},
    })
    return ids


def _confirm_payment(test_client):
    return test_client.post('/api/race/registration/stripe/webhook/', data=b'{}')


def _statuses():
    db.session.expire_all()
    return {log.email_address: log.status for log in RegistrationEmailLog.query.order_by(RegistrationEmailLog.id)}


def test_payment_and_links_are_saved_before_any_email_is_sent(test_client, test_app, paid_checkout, monkeypatch):
    seen = []

    def fake_send(message):
        db.session.rollback()  # only what is committed survives this
        registration = db.session.get(Registration, paid_checkout['registration'])
        tokens = [user.reset_token for user in registration.team.members]
        seen.append((registration.payment_confirmed, all(tokens), RegistrationEmailLog.query.count()))
        # Brevo can report the delivery before our request is finished.
        result = apply_brevo_event({
            'event': 'delivered', 'X-Mailin-custom': message.extra_headers['X-Mailin-custom'],
        })
        assert result['updated'] == 1
        db.session.commit()

    monkeypatch.setattr('app.services.email_service.mail.send', fake_send)

    assert _confirm_payment(test_client).json['message'] == 'Payment confirmed.'
    assert seen == [(True, True, 3)] * 3
    with test_app.app_context():
        # The faster Brevo status isn't overwritten with 'sent'.
        assert set(_statuses().values()) == {'delivered'}
        assert db.session.get(Registration, paid_checkout['registration']).email_sent is True


def test_failed_emails_do_not_affect_the_payment(test_client, test_app, paid_checkout, monkeypatch):
    calls = []

    def fake_send(message):
        calls.append(message.recipients[0])
        if message.recipients == ['ann@example.com']:
            raise LookupError('unexpected')

    monkeypatch.setattr('app.services.email_service.mail.send', fake_send)

    assert _confirm_payment(test_client).status_code == 200
    with test_app.app_context():
        assert _statuses() == {'ann@example.com': 'failed', 'bob@example.com': 'sent', 'admin@example.com': 'sent'}
        registration = db.session.get(Registration, paid_checkout['registration'])
        assert registration.payment_confirmed is True
        assert registration.email_sent is False

    # Stripe delivering the event again sends nothing twice.
    assert _confirm_payment(test_client).json['message'] == 'Payment already confirmed.'
    assert len(calls) == 3


def _add_log(ids, email, status, **kwargs):
    user = User.query.filter_by(email=email).first()
    log = RegistrationEmailLog(
        registration_id=ids['registration'], user_id=user.id, email_address=email, template_type=CONFIRMATION,
        status=status, last_attempted_at=kwargs.pop('last_attempted_at', utc_now()), **kwargs,
    )
    db.session.add(log)
    db.session.commit()
    return log.id


@pytest.fixture
def recipients(monkeypatch):
    sent = []
    monkeypatch.setattr('app.services.email_service.mail.send', lambda message: sent.extend(message.recipients))
    return sent


def test_retry_does_not_make_bulk_send_email_everyone(
    test_client, test_app, admin_auth_headers, paid_checkout, recipients,
):
    race_url = f"/api/team/race/{paid_checkout['race']}"
    with test_app.app_context():
        db.session.get(Registration, paid_checkout['registration']).payment_confirmed = True
        _add_log(paid_checkout, 'ann@example.com', 'delivered')
        _add_log(paid_checkout, 'bob@example.com', 'failed')

    response = test_client.post(f'{race_url}/retry-failed-emails/', headers=admin_auth_headers)
    assert response.json['sent'] == 1
    with test_app.app_context():
        assert db.session.get(Registration, paid_checkout['registration']).email_sent is True

    # The old failed row was retried successfully, so it isn't retried again.
    response = test_client.post(f'{race_url}/retry-failed-emails/', headers=admin_auth_headers)
    assert response.json['retried'] == 0
    test_client.post(f'{race_url}/send-registration-emails/', headers=admin_auth_headers)
    assert recipients == ['bob@example.com']


@pytest.mark.parametrize('ann_log, expected', [
    ({'status': 'opened'}, ['bob@example.com']),
    ({'status': 'bounced'}, ['ann@example.com', 'bob@example.com']),
    # Left behind by a server that stopped while sending.
    ({'status': 'pending'}, ['ann@example.com', 'bob@example.com']),
    # From before the current payment, e.g. for the previous team.
    ({'status': 'sent', 'last_attempted_at': datetime(2020, 1, 1)}, ['ann@example.com', 'bob@example.com']),
])
def test_bulk_send_only_emails_members_without_confirmation(
    test_client, test_app, admin_auth_headers, paid_checkout, recipients, ann_log, expected,
):
    with test_app.app_context():
        registration = db.session.get(Registration, paid_checkout['registration'])
        registration.payment_confirmed = True
        registration.payment_confirmed_at = utc_now() - timedelta(minutes=5)
        _add_log(paid_checkout, 'ann@example.com', **ann_log)

    test_client.post(f"/api/team/race/{paid_checkout['race']}/send-registration-emails/", headers=admin_auth_headers)

    assert sorted(recipients) == expected
    with test_app.app_context():
        assert db.session.get(Registration, paid_checkout['registration']).email_sent is True


@pytest.mark.parametrize('events, expected', [
    (['soft_bounce', 'delivered'], 'delivered'),
    (['soft_bounce', 'soft_bounce', 'opened'], 'opened'),
    (['delivered', 'soft_bounce'], 'delivered'),
    (['request', 'soft_bounce'], 'bounced'),
    (['soft_bounce', 'hard_bounce', 'delivered'], 'bounced'),
    (['hard_bounce', 'soft_bounce', 'delivered'], 'bounced'),
])
def test_soft_bounce_is_not_final(test_app, paid_checkout, events, expected):
    with test_app.app_context():
        log_id = _add_log(paid_checkout, 'ann@example.com', 'sent', provider_message_id='id-1')
        for event in events:
            apply_brevo_event({'event': event, 'X-Mailin-custom': 'id-1', 'reason': 'mailbox full'})
            db.session.commit()
        log = db.session.get(RegistrationEmailLog, log_id)
        assert log.status == expected
        assert log.error_message == ('mailbox full' if expected == 'bounced' else None)


def test_delivery_overrides_our_own_smtp_error(test_app, paid_checkout):
    """The connection can break after the server has accepted the email."""
    with test_app.app_context():
        log_id = _add_log(paid_checkout, 'ann@example.com', 'failed', provider_message_id='id-1', error_message='timed out')
        apply_brevo_event({'event': 'delivered', 'X-Mailin-custom': 'id-1'})
        log = db.session.get(RegistrationEmailLog, log_id)
        assert (log.status, log.error_message) == ('delivered', None)


@pytest.mark.parametrize('times, expected', [
    # Brevo's own example values: 'date' is CET, one hour ahead of UTC.
    ({'date': '2020-11-09 15:54:14', 'ts_event': 1604933654}, datetime(2020, 11, 9, 14, 54, 14)),
    ({'date': '2026-03-13T11:00:00+01:00'}, datetime(2026, 3, 13, 10)),
    ({'date': '2020-11-09 15:54:14'}, None),
    ({}, None),
])
def test_brevo_event_time_is_utc(test_app, paid_checkout, times, expected):
    with test_app.app_context():
        log_id = _add_log(paid_checkout, 'ann@example.com', 'sent', provider_message_id='id-1')
        apply_brevo_event({'event': 'delivered', 'X-Mailin-custom': 'id-1', **times})
        delivered_at = db.session.get(RegistrationEmailLog, log_id).delivered_at
    if expected:
        assert delivered_at == expected
    else:  # unknown time zone: the time of arrival
        assert abs(utc_now() - delivered_at) < timedelta(minutes=1)


def test_brevo_webhook_logs_why_events_were_skipped(test_client, test_app, paid_checkout, caplog):
    test_app.config['BREVO_WEBHOOK_SECRET'] = 'secret'
    with caplog.at_level(logging.INFO):
        response = test_client.post(
            '/api/race/registration/brevo/webhook/',
            json=[{'event': 'delivered', 'email': 'a@example.com', 'message-id': 'x'},
                  {'event': 'proxy_open', 'email': 'a@example.com'}],
            headers={'X-Brevo-Webhook-Secret': 'secret'},
        )
    assert response.json['skipped'] == 2
    assert "reasons={'log_not_found': 1, 'unsupported_event': 1}" in caplog.text


def test_failed_password_reset_is_not_logged_as_sent(test_client, paid_checkout, monkeypatch, caplog):
    def broken_send(message):
        raise ConnectionError('smtp down')

    monkeypatch.setattr('app.services.email_service.mail.send', broken_send)
    with caplog.at_level(logging.INFO):
        response = test_client.post('/auth/request-password-reset/', json={'email': 'ann@example.com'})
    assert response.status_code == 200
    assert 'could not be sent to user: ann@example.com' in caplog.text
    assert 'Password reset email sent' not in caplog.text


def test_silent_mail_server_times_out(test_app, paid_checkout):
    """A server that accepts the connection and never answers must not block us."""
    with socket.create_server(('127.0.0.1', 0)) as server, test_app.app_context():
        test_app.config['MAIL_TIMEOUT'] = 0.2
        state = test_app.extensions['mail']
        state.server, state.port, state.suppress = '127.0.0.1', server.getsockname()[1], False
        state.use_tls = state.use_ssl = False

        registration = db.session.get(Registration, paid_checkout['registration'])
        log = queue_registration_email(registration, None, 'ann@example.com', CONFIRMATION)
        db.session.commit()
        started = time.monotonic()
        sent = send_queued_email(log, lambda tracking_id: EmailService._send_email_result(
            'Subject', 'ann@example.com', 'Text', tracking_id=tracking_id))

        assert sent is False
        assert time.monotonic() - started < 5
        assert log.status == 'failed'
        assert 'timed out' in log.error_message


def test_mail_uses_the_timeout_connection():
    assert type(mail).__name__ == 'TimeoutMail'


def test_time_windows_are_saved_before_any_email_is_sent(test_client, test_app, paid_checkout, monkeypatch):
    """In registration_shift mode the payment starts the team's own windows."""
    with test_app.app_context():
        race = db.session.get(Race, paid_checkout['race'])
        race.time_constraint_mode = 'registration_shift'
        race.start_logging_offset_seconds = 3600
        db.session.commit()
    seen = []

    def fake_send(_message):
        db.session.rollback()  # only what is committed survives this
        registration = db.session.get(Registration, paid_checkout['registration'])
        seen.append(registration.start_logging_at - registration.payment_confirmed_at)

    monkeypatch.setattr('app.services.email_service.mail.send', fake_send)

    assert _confirm_payment(test_client).json['message'] == 'Payment confirmed.'
    assert seen == [timedelta(hours=1)] * 3

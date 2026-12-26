"""Render the registration emails in every language and check what they show."""
from datetime import datetime

import pytest

from app.constants import SUPPORTED_LANGUAGES
from app.services.email_service import EmailService, format_amount, format_datetime_utc


@pytest.fixture
def sent(test_app, monkeypatch):
    """Capture emails instead of sending them."""
    messages = []

    def fake_send(subject, recipient, body_text, body_html=None):
        messages.append({'subject': subject, 'recipient': recipient, 'html': body_html})
        return {'success': True, 'error': None, 'provider': 'smtp', 'provider_message_id': None}

    monkeypatch.setattr(EmailService, '_send_email_result', staticmethod(fake_send))
    with test_app.app_context():
        yield messages


def _send_confirmation(lang, **payment):
    return EmailService.send_registration_confirmation_email(
        user_email='runner@example.com',
        user_name='Alex',
        race_name='Forest Run',
        team_name='Night Owls',
        race_category='Mixed',
        reset_token='tok123',
        language=lang,
        race_greeting='Hi {user_name}!',
        **payment,
    )


@pytest.mark.parametrize('lang', SUPPORTED_LANGUAGES)
def test_confirmation_with_payment(sent, lang):
    assert _send_confirmation(
        lang,
        payment_amount_cents=125000,
        payment_currency='czk',
        payment_reference='cs_test_abc',
        payment_confirmed_at=datetime(2026, 12, 26, 9, 5, 7, 123456),
        payment_receipt_url='https://pay.stripe.com/receipts/r1',
    )
    html = sent[0]['html']
    assert 'Hi Alex!' in html
    assert 'runner@example.com' in html  # the address they sign in with
    assert 'Night Owls' in html and 'Mixed' in html
    assert '/reset-password?token=tok123' in html
    assert format_amount(125000, 'czk', lang) in html
    assert 'cs_test_abc' in html
    assert 'https://pay.stripe.com/receipts/r1' in html
    assert '09:05 UTC' in html
    assert '.123456' not in html  # no raw datetime
    assert '{{' not in html and '{%' not in html
    assert 'font-family: ;' not in html  # macros see their font variable


@pytest.mark.parametrize('lang', SUPPORTED_LANGUAGES)
def test_confirmation_without_payment_claims_no_payment(sent, lang):
    assert _send_confirmation(lang)
    html = sent[0]['html']
    for paid_badge in ('Payment confirmed', 'Platba potvrzena', 'Zahlung bestätigt'):
        assert paid_badge not in html
    assert '/reset-password?token=tok123' in html


@pytest.mark.parametrize('lang', SUPPORTED_LANGUAGES)
def test_admin_notification(sent, lang):
    assert EmailService.send_admin_registration_completed_email(
        admin_email='admin@example.com',
        race_name='Forest Run',
        team_name='Night Owls',
        registration_mode='team',
        registration_id=11,
        race_id=3,
        team_id=7,
        language=lang,
        payment_type='team',
        payment_amount_cents=5000,
        payment_currency='eur',
        payment_reference='cs_test_abc',
        payment_confirmed_at=datetime(2026, 12, 26, 9, 5),
        team_members=[
            {'name': 'Alex Runner', 'email': 'alex@example.com'},
            {'name': None, 'email': 'noname@example.com'},
        ],
    )
    html = sent[0]['html']
    assert 'Night Owls' in html and 'Forest Run' in html
    assert 'Alex Runner' in html and 'mailto:alex@example.com' in html
    assert html.count('noname@example.com') == 3  # shown as name, link text and href
    assert format_amount(5000, 'eur', lang) in html
    assert 'cs_test_abc' in html
    assert '09:05 UTC' in html


@pytest.mark.parametrize('lang', SUPPORTED_LANGUAGES)
def test_password_reset(sent, lang):
    assert EmailService.send_password_reset_email('user@example.com', 'tok456', language=lang)
    html = sent[0]['html']
    assert html.count('/reset-password?token=tok456') == 3  # button, fallback text, fallback href
    assert '#0f766e' in html  # app accent colour
    assert '{{' not in html and 'font-family: ;' not in html


def test_format_amount():
    assert format_amount(125050, 'czk', 'en') == '1,250.50 CZK'
    assert format_amount(125050, 'czk', 'cs') == '1 250,50 CZK'
    assert format_amount(125050, 'eur', 'de') == '1.250,50 EUR'
    assert format_amount(None, 'czk', 'en') is None


def test_format_datetime_utc():
    value = datetime(2026, 3, 4, 17, 30)
    assert format_datetime_utc(value, 'en') == '4 Mar 2026, 17:30 UTC'
    assert format_datetime_utc(value, 'cs') == '4. 3. 2026 17:30 UTC'
    assert format_datetime_utc(value, 'de') == '04.03.2026, 17:30 UTC'
    assert format_datetime_utc(None, 'en') is None

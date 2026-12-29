"""Render the registration emails in every language and check what they show."""
from datetime import datetime
from email import message_from_bytes, policy

import pytest

from app.constants import SUPPORTED_LANGUAGES
from app.services.email_service import EmailService, format_amount, format_datetime_utc
from app.services.email_text import html_to_text


@pytest.fixture
def sent(test_app, monkeypatch):
    """Capture emails instead of sending them."""
    messages = []

    def fake_send(subject, recipient, body_text, body_html=None, tracking_id=None, reply_to=None):
        messages.append({'subject': subject, 'recipient': recipient, 'html': body_html})
        return {'success': True, 'error': None, 'provider': 'smtp', 'provider_message_id': None}

    monkeypatch.setattr(EmailService, '_send_email_result', staticmethod(fake_send))
    # Independent of branding set in the developer's .env.
    test_app.config.update(APP_NAME='Race App', SUPPORT_EMAIL='', EMAIL_LOGO_URL='http://localhost:5173/logo192.png')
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
        contact_email='crew@example.com',
        contact_note='Ask in the team chat.',
    )
    html = sent[0]['html']
    assert 'mailto:crew@example.com' in html
    assert 'Ask in the team chat.' in html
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
    assert 'mailto:' not in html  # no contact email set, no contact line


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
    assert html.count('noname@example.com') == 2  # no name: only link text and href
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


@pytest.mark.parametrize('lang', SUPPORTED_LANGUAGES)
def test_plain_text_versions_are_readable(sent, lang):
    _send_confirmation(lang, payment_amount_cents=5000, payment_currency='czk', payment_reference='cs_test_abc')
    EmailService.send_password_reset_email('user@example.com', 'tok456', language=lang)
    for message in sent:
        text = html_to_text(message['html'])
        assert '<' not in text and '{{' not in text
        assert '\n\n\n' not in text
    confirmation, reset = (html_to_text(m['html']) for m in sent)
    # Each link once: the fallback copy under the button is left out.
    assert confirmation.count('/reset-password?token=tok123') == 1
    assert reset.count('/reset-password?token=tok456') == 1
    assert 'runner@example.com' in confirmation
    assert ': Night Owls\n' in confirmation  # table rows become "label: value"


def test_deployment_branding(sent, test_app):
    test_app.config.update(
        APP_NAME='Trail Club',
        SUPPORT_EMAIL='help@trail.example',
        EMAIL_LOGO_URL='https://trail.example/logo.png',
    )
    EmailService.send_password_reset_email('user@example.com', 'tok', language='en')
    _send_confirmation('en')  # race without its own contact
    _send_confirmation('en', contact_email='crew@example.com')
    reset, fallback_contact, own_contact = (m['html'] for m in sent)
    assert 'Trail Club Team' in reset and 'Race App' not in reset
    assert 'src="https://trail.example/logo.png"' in reset
    assert 'mailto:help@trail.example' in fallback_contact
    assert 'mailto:crew@example.com' in own_contact and 'help@trail.example' not in own_contact


def test_logo_left_out_when_not_configured(sent, test_app):
    test_app.config['EMAIL_LOGO_URL'] = ''
    EmailService.send_password_reset_email('user@example.com', 'tok', language='en')
    assert '<img' not in sent[0]['html']


def test_html_to_text():
    html = (
        '<html><head><title>T</title><style>p {}</style></head><body>'
        '<div data-plain-text="skip">preview line</div>'
        '<h1>Hello</h1><p>First\n   line<br>second</p>'
        '<table><tr><td>Team</td><td> <b>Owls</b> </td></tr><tr><td>Race</td><td>Run</td></tr></table>'
        '<p><a href="https://x.test/a">Open</a> or <a href="mailto:a@b.c">a@b.c</a>'
        ' or <a href="https://x.test/b">https://x.test/b</a></p>'
        '<p>1&nbsp;250,00&nbsp;CZK</p>'
        '</body></html>'
    )
    assert html_to_text(html) == (
        'Hello\n\n'
        'First line\nsecond\n\n'
        'Team: Owls\nRace: Run\n\n'
        'Open (https://x.test/a) or a@b.c or https://x.test/b\n\n'
        '1 250,00 CZK\n'
    )
    assert html_to_text(None) == ''


def test_send_includes_plain_text_part(test_app, monkeypatch):
    sent_messages = []
    monkeypatch.setattr('app.services.email_service.mail.send', sent_messages.append)
    with test_app.app_context():
        assert EmailService.send_password_reset_email('user@example.com', 'tok789', language='en')
    message = sent_messages[0]
    assert message.html and message.body
    assert '/reset-password?token=tok789' in message.body
    assert '<' not in message.body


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


@pytest.fixture
def headers(test_app, monkeypatch):
    """Headers of sent emails, as a mail client reads them."""
    parsed = []
    monkeypatch.setattr(
        'app.services.email_service.mail.send',
        lambda message: parsed.append(message_from_bytes(message.as_bytes(), policy=policy.default)),
    )
    test_app.config.update(APP_NAME='Race App', SUPPORT_EMAIL='', MAIL_DEFAULT_SENDER='noreply@example.com')
    with test_app.app_context():
        yield parsed


@pytest.mark.parametrize('app_name, sender, expected_name', [
    ('Trail Club', 'noreply@example.com', 'Trail Club'),
    ('Jarní jízda, z.s.', 'noreply@example.com', 'Jarní jízda, z.s.'),
    ('Žluťoučký kůň, závod Říčany', 'noreply@example.com', 'Žluťoučký kůň, závod Říčany'),
    ('Trail Club', 'Organisers <noreply@example.com>', 'Organisers'),
])
def test_sender_name(test_app, headers, app_name, sender, expected_name):
    test_app.config.update(APP_NAME=app_name, MAIL_DEFAULT_SENDER=sender)
    assert EmailService.send_password_reset_email('user@example.com', 'tok')
    address = headers[0]['From'].addresses[0]
    assert (address.display_name, address.addr_spec) == (expected_name, 'noreply@example.com')


@pytest.mark.parametrize('support, race_contact, expected', [
    ('help@example.com', 'crew@example.com', 'crew@example.com'),
    ('help@example.com', None, 'help@example.com'),
    ('', None, None),
])
def test_reply_to_of_registration_email(test_app, headers, support, race_contact, expected):
    test_app.config['SUPPORT_EMAIL'] = support
    assert _send_confirmation('en', contact_email=race_contact)
    assert headers[0]['Reply-To'] == expected


def test_reply_to_of_other_emails_is_the_support_address(test_app, headers):
    test_app.config['SUPPORT_EMAIL'] = 'help@example.com'
    EmailService.send_password_reset_email('user@example.com', 'tok')
    assert headers[0]['Reply-To'] == 'help@example.com'

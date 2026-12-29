"""
Email service for sending transactional emails.
"""
import secrets
import smtplib
import uuid
from datetime import datetime
from email.utils import parseaddr

from flask_mail import Message
from flask import current_app, render_template
from app import mail
from app.constants import SUPPORTED_LANGUAGES, DEFAULT_LANGUAGE
from app.services.email_text import html_to_text
from app.services.email_tracking_service import TRACKING_HEADER

_MONTHS_EN = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')


def format_amount(amount_cents, currency, lang):
    """Format a minor-unit amount for an email, e.g. 1,250.00 CZK or 1 250,00 CZK."""
    if amount_cents is None:
        return None
    value = f"{amount_cents / 100:,.2f}"
    if lang == 'cs':
        value = value.replace(',', ' ').replace('.', ',')
    elif lang == 'de':
        value = value.replace(',', '\x00').replace('.', ',').replace('\x00', '.')
    currency = (currency or '').upper()
    return f"{value} {currency}" if currency else value


def format_datetime_utc(value, lang):
    """Format a stored (naive UTC) datetime for an email; other values pass through."""
    if not isinstance(value, datetime):
        return value or None
    time = f"{value:%H:%M} UTC"
    if lang == 'cs':
        return f"{value.day}. {value.month}. {value.year} {time}"
    if lang == 'de':
        return f"{value:%d.%m.%Y}, {time}"
    return f"{value.day} {_MONTHS_EN[value.month - 1]} {value.year}, {time}"


class EmailService:
    """Service for handling all email operations."""

    @staticmethod
    def _get_template_language(language=None):
        """
        Resolve the language for email templates.

        Args:
            language: Requested language code

        Returns:
            str: Valid language code, defaults to DEFAULT_LANGUAGE
        """
        if language and language in SUPPORTED_LANGUAGES:
            return language
        return DEFAULT_LANGUAGE

    @staticmethod
    def _render(template, lang, **context):
        """Render emails/<lang>/<template> with the deployment's branding."""
        return render_template(
            f'emails/{lang}/{template}',
            lang=lang,
            app_name=current_app.config.get('APP_NAME') or 'Race App',
            logo_url=current_app.config.get('EMAIL_LOGO_URL'),
            **context,
        )

    @staticmethod
    def _sender():
        """(name, address) emails come from. MAIL_DEFAULT_SENDER may be a bare
        address, shown with APP_NAME, or carry its own name: Name <address>."""
        name, address = parseaddr(current_app.config['MAIL_DEFAULT_SENDER'])
        return name or current_app.config.get('APP_NAME') or 'Race App', address

    @staticmethod
    def _send_email_result(subject, recipient, body_text, body_html=None, tracking_id=None, reply_to=None):
        """
        Send an email using Flask-Mail and return a detailed result object.

        Args:
            subject: Email subject line
            recipient: Recipient email address
            body_text: Plain text email body
            body_html: Optional HTML email body
            tracking_id: Id of the email's log row, if it has one
            reply_to: Where replies go; defaults to SUPPORT_EMAIL

        Returns:
            dict: Structured result with success/error/provider fields
        """
        if body_text is None and body_html:
            # A text part next to the HTML one: spam filters score HTML-only
            # mail worse, and text-only readers need it.
            body_text = html_to_text(body_html)
        # Brevo returns this header in its webhook events, which is how an event
        # finds its log row: SMTP doesn't tell us Brevo's own message id.
        tracking_id = tracking_id or uuid.uuid4().hex
        try:
            msg = Message(
                subject=subject,
                recipients=[recipient],
                body=body_text,
                html=body_html,
                reply_to=reply_to or current_app.config.get('SUPPORT_EMAIL') or None,
                extra_headers={TRACKING_HEADER: tracking_id},
            )
            # Not through the constructor: it breaks names containing a comma.
            msg.sender = EmailService._sender()
            mail.send(msg)
            return {
                'success': True,
                'error': None,
                'provider': 'smtp',
                'provider_message_id': tracking_id,
            }
        except (smtplib.SMTPException, ConnectionError, OSError, KeyError, ValueError, RuntimeError) as err:
            current_app.logger.error("Failed to send email to %s: %s", recipient, err)
            return {
                'success': False,
                'error': str(err),
                'provider': 'smtp',
                'provider_message_id': None,
            }

    @staticmethod
    def _send_email(subject, recipient, body_text, body_html=None):
        """Backward-compatible boolean wrapper used by existing callers/tests."""
        return EmailService._send_email_result(subject, recipient, body_text, body_html).get('success', False)

    @staticmethod
    def send_password_reset_email(user_email, reset_token, language=None, return_result=False):
        """
        Send password reset email to user.

        Args:
            user_email: User's email address
            reset_token: Secure reset token
            language: User's preferred language (en/cs/de)

        Returns:
            bool: True if email sent successfully
        """
        lang = EmailService._get_template_language(language)
        frontend_url = current_app.config['FRONTEND_URL']
        reset_link = f"{frontend_url}/reset-password?token={reset_token}"

        # Translate subject based on language
        subjects = {
            'en': 'Password Reset Request',
            'cs': 'Žádost o obnovení hesla',
            'de': 'Anfrage zum Zurücksetzen des Passworts'
        }
        subject = subjects.get(lang, subjects['en'])

        body_html = EmailService._render('password_reset.html', lang, reset_link=reset_link)

        result = EmailService._send_email_result(subject, user_email, None, body_html)
        return result if return_result else result.get('success', False)

    @staticmethod
    def send_registration_confirmation_email(
        user_email,
        user_name,
        race_name,
        team_name,
        race_category,
        reset_token,
        language=None,
        payment_amount_cents=None,
        payment_currency=None,
        payment_reference=None,
        payment_confirmed_at=None,
        payment_receipt_url=None,
        race_greeting=None,
        contact_email=None,
        contact_note=None,
        tracking_id=None,
        return_result=False,
    ):
        """
        Send race registration confirmation email.

        Args:
            user_email: User's email address
            user_name: User's name
            race_name: Name of the race
            team_name: Name of the team
            race_category: Race category name
            reset_token: Password reset token for user
            language: User's preferred language (en/cs/de)

        Returns:
            bool: True if email sent successfully
        """
        lang = EmailService._get_template_language(language)
        frontend_url = current_app.config['FRONTEND_URL']
        reset_link = f"{frontend_url}/reset-password?token={reset_token}"

        # Translate subject based on language
        subjects = {
            'en': f'Call me {race_name}',
            'cs': f'Říkejte mi {race_name}',
            'de': f'Nennen Sie mich {race_name}'
        }
        subject = subjects.get(lang, subjects['en'])

        default_greetings = {
            'en': f'Hello {user_name},',
            'cs': f'Ahoj {user_name},',
            'de': f'Hallo {user_name},',
        }
        resolved_race_greeting = (race_greeting or default_greetings.get(lang, default_greetings['en'])).strip()
        resolved_race_greeting = resolved_race_greeting.replace('{user_name}', user_name)

        # Only the Stripe webhook passes payment details; emails sent by admins
        # (imported or free registrations) must not claim a payment.
        payment = None
        if payment_amount_cents or payment_reference:
            payment = {
                'amount': format_amount(payment_amount_cents, payment_currency, lang) if payment_amount_cents else None,
                'confirmed_at': format_datetime_utc(payment_confirmed_at, lang),
                'reference': payment_reference,
                'receipt_url': payment_receipt_url,
            }

        # A race without its own contact uses the deployment's.
        contact_email = contact_email or current_app.config.get('SUPPORT_EMAIL') or None
        body_html = EmailService._render(
            'registration_confirmation.html',
            lang,
            user_email=user_email,
            user_name=user_name,
            race_name=race_name,
            team_name=team_name,
            race_category=race_category,
            reset_link=reset_link,
            payment=payment,
            race_greeting=resolved_race_greeting,
            contact_email=contact_email,
            contact_note=(contact_note or '').strip() or None,
        )

        result = EmailService._send_email_result(
            subject, user_email, None, body_html, tracking_id=tracking_id, reply_to=contact_email,
        )
        return result if return_result else result.get('success', False)

    @staticmethod
    def send_admin_registration_completed_email(
        admin_email,
        race_name,
        team_name,
        registration_mode,
        registration_id,
        race_id,
        team_id,
        language=None,
        payment_type=None,
        payment_amount_cents=None,
        payment_currency=None,
        payment_reference=None,
        payment_confirmed_at=None,
        team_members=None,
        tracking_id=None,
        return_result=False,
    ):
        """Send an admin notification when registration payment is confirmed.

        team_members: list of {'name': ..., 'email': ...} dicts.
        """
        lang = EmailService._get_template_language(language)
        mode_display = registration_mode
        amount_display = format_amount(payment_amount_cents, payment_currency, lang)

        subjects = {
            'en': f'New registration: {team_name} / {race_name}',
            'cs': f'Nová registrace: {team_name} / {race_name}',
            'de': f'Neue Anmeldung: {team_name} / {race_name}',
        }
        subject = subjects.get(lang, subjects['en'])
        template_context = {
            "race_name": race_name,
            "team_name": team_name,
            "team_members": team_members or [],
            "mode_display": mode_display,
            "registration_id": registration_id,
            "race_id": race_id,
            "team_id": team_id,
            "payment_type": payment_type,
            "amount_display": amount_display,
            "payment_reference": payment_reference,
            "payment_confirmed_at": format_datetime_utc(payment_confirmed_at, lang),
        }
        body_html = EmailService._render("admin_registration_completed.html", lang, **template_context)

        result = EmailService._send_email_result(subject, admin_email, None, body_html, tracking_id=tracking_id)
        return result if return_result else result.get('success', False)


def generate_reset_token():
    """Generate a secure random token for password reset."""
    return secrets.token_urlsafe(32)

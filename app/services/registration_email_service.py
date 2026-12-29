"""Sending registration confirmation emails, for the Stripe webhook, the admin
bulk send and retries.

Sending has two steps. queue_confirmation() adds a 'pending' log row and the
password link; the caller commits them. Only then send_confirmation() talks to
the mail server. A link in a delivered email therefore always works, a Brevo
event always finds its log row, and a crash while sending loses nothing.
"""
from collections import namedtuple
from datetime import timedelta

from app.models import RegistrationEmailLog
from app.services.email_service import EmailService, generate_reset_token
from app.services.email_tracking_service import queue_registration_email, send_queued_email
from app.utils import (
    resolve_language,
    resolve_race_category_name,
    resolve_race_contact_note,
    resolve_race_greeting,
    resolve_race_name,
    utc_now,
)

CONFIRMATION = 'registration_confirmation'
ACCEPTED_STATUSES = ('sent', 'delivered', 'opened')

QueuedConfirmation = namedtuple('QueuedConfirmation', 'member reset_token log')


def queue_confirmation(registration, member):
    """Prepare one member's email. Commit before passing it to send_confirmation()."""
    reset_token = generate_reset_token()
    member.set_reset_token(reset_token, utc_now() + timedelta(days=7))
    log = queue_registration_email(registration, member.id, member.email, CONFIRMATION)
    return QueuedConfirmation(member, reset_token, log)


def send_confirmation(queued, registration, race, category, **payment):
    """Send a queued email and commit the result. Returns True when it was accepted."""
    member = queued.member

    def send(tracking_id):
        language = resolve_language(race, member)
        return EmailService.send_registration_confirmation_email(
            user_email=member.email,
            user_name=member.name or member.email,
            race_name=resolve_race_name(race, language),
            team_name=registration.team.name,
            race_category=resolve_race_category_name(category, race, language),
            reset_token=queued.reset_token,
            language=language,
            race_greeting=resolve_race_greeting(race, language),
            contact_email=race.contact_email,
            contact_note=resolve_race_contact_note(race, language),
            tracking_id=tracking_id,
            return_result=True,
            **payment,
        )

    return send_queued_email(queued.log, send)


def members_without_confirmation(registration):
    """Team members whose latest confirmation email didn't go out.

    Emails from before the current payment don't count (the registration may
    have been moved to another team), nor do those to a since changed address.
    """
    members = list(registration.team.members) if registration.team else []
    logs = (
        RegistrationEmailLog.query
        .filter_by(registration_id=registration.id, template_type=CONFIRMATION)
        .order_by(RegistrationEmailLog.id)
        .all()
    )
    latest = {log.user_id: log for log in logs}
    paid_at = registration.payment_confirmed_at

    def is_confirmed(member):
        log = latest.get(member.id)
        return (
            log is not None
            and log.status in ACCEPTED_STATUSES
            and log.email_address == (member.email or '').strip().lower()
            and not (paid_at and log.last_attempted_at and log.last_attempted_at < paid_at)
        )

    return [member for member in members if not is_confirmed(member)]


def all_members_confirmed(registration):
    has_members = bool(registration.team and registration.team.members)
    return has_members and not members_without_confirmation(registration)

import logging
import uuid
from datetime import datetime, timezone

from app import db
from app.models import RegistrationEmailLog
from app.utils import to_naive_utc, utc_now


logger = logging.getLogger(__name__)

# Custom header set on every email; Brevo repeats it in webhook events.
TRACKING_HEADER = 'X-Mailin-custom'

STATUS_PRECEDENCE = {
    'pending': 0,
    'sent': 1,
    'delivered': 2,
    'opened': 3,
    # Our own SMTP error. Any Brevo event proves the email got through anyway.
    'failed': 0,
    'bounced': 4,
    'blocked': 4,
}


# Mail servers retry after a soft bounce, so unlike a hard one it isn't final.
SOFT_BOUNCE = 'soft_bounce'
SOFT_BOUNCE_PRECEDENCE = 1.5


def normalize_email_send_result(result):
    if isinstance(result, dict):
        return {
            'success': bool(result.get('success')),
            'error': result.get('error'),
            'provider': result.get('provider') or 'smtp',
            'provider_message_id': result.get('provider_message_id'),
        }
    return {
        'success': bool(result),
        'error': None if bool(result) else 'email send failed',
        'provider': 'smtp',
        'provider_message_id': None,
    }


def queue_registration_email(registration, user_id, email_address, template_type):
    """Add a 'pending' log row. Commit it before calling send_queued_email()."""
    normalized_email = (email_address or '').strip().lower()
    previous_attempts = RegistrationEmailLog.query.filter_by(
        registration_id=registration.id,
        user_id=user_id,
        email_address=normalized_email,
        template_type=template_type,
    ).count()

    log = RegistrationEmailLog(
        registration_id=registration.id,
        user_id=user_id,
        email_address=normalized_email,
        template_type=template_type,
        provider='smtp',
        provider_message_id=uuid.uuid4().hex,
        status='pending',
        attempt_count=previous_attempts + 1,
        last_attempted_at=utc_now(),
    )
    db.session.add(log)
    return log


def send_queued_email(log, send):
    """Call send(tracking_id) for a committed log row and commit the result.

    Never raises for a failed send, so one bad email can't stop the others.
    Returns True when the mail server accepted the email.
    """
    log_id = log.id
    try:
        result = normalize_email_send_result(send(log.provider_message_id))
    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.exception('Sending email for log %s failed', log_id)
        db.session.rollback()
        result = normalize_email_send_result({'success': False, 'error': str(exc)})

    now = utc_now()
    # Only while still pending: a Brevo event may have been faster than us.
    RegistrationEmailLog.query.filter_by(id=log_id, status='pending').update(
        {
            'status': 'sent' if result['success'] else 'failed',
            'error_message': result['error'],
            'last_attempted_at': now,
            'delivered_at': now if result['success'] else None,
        },
        synchronize_session=False,
    )
    db.session.commit()
    return result['success']


def map_brevo_event_to_status(event_type):
    event_name = (event_type or '').strip().lower()
    if event_name in ('request', 'deferred', 'sent'):
        return 'sent'
    if event_name == 'delivered':
        return 'delivered'
    if event_name in ('opened', 'unique_opened', 'click', 'unique_click'):
        return 'opened'
    if event_name in ('blocked', 'spam', 'unsubscribed'):
        return 'blocked'
    if event_name in ('hard_bounce', 'soft_bounce', 'bounce', 'invalid_email', 'error'):
        return 'bounced'
    return None


def _event_time(event):
    """When a Brevo event happened, as naive UTC.

    ts_event and ts are Unix timestamps. Brevo's 'date' is Central European
    time without saying so, so it is only used when it carries an offset.
    """
    for key in ('ts_event', 'ts'):
        try:
            return datetime.fromtimestamp(float(event[key]), timezone.utc).replace(tzinfo=None)
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            continue

    try:
        value = datetime.fromisoformat(str(event.get('date')).replace('Z', '+00:00'))
    except ValueError:
        return utc_now()
    return to_naive_utc(value) if value.tzinfo else utc_now()


def _log_precedence(log):
    last_event = log.provider_event_payload or {}
    if log.status == 'bounced' and last_event.get('event') == SOFT_BOUNCE:
        return SOFT_BOUNCE_PRECEDENCE
    return STATUS_PRECEDENCE.get((log.status or 'pending').lower(), 0)


def apply_brevo_event(event):
    event_type = (event or {}).get('event') or (event or {}).get('event_type')
    mapped_status = map_brevo_event_to_status(event_type)
    if not mapped_status:
        return {'updated': 0, 'skipped': 1, 'reason': 'unsupported_event'}

    message_id = (
        (event or {}).get('message-id')
        or (event or {}).get('message_id')
        or (event or {}).get('messageId')
        or (event or {}).get('smtp-id')
        or (event or {}).get('smtp_id')
    )
    # Never match by recipient: other deployments on the same Brevo account and
    # untracked emails (password resets) go to the same addresses.
    ids = [value for value in ((event or {}).get(TRACKING_HEADER), message_id) if value]
    if not ids:
        return {'updated': 0, 'skipped': 1, 'reason': 'missing_identity'}

    logs = RegistrationEmailLog.query.filter(RegistrationEmailLog.provider_message_id.in_(ids)).all()
    if not logs:
        return {'updated': 0, 'skipped': 1, 'reason': 'log_not_found'}

    occurred_at = _event_time(event)
    is_soft_bounce = str(event_type).strip().lower() == SOFT_BOUNCE
    precedence = SOFT_BOUNCE_PRECEDENCE if is_soft_bounce else STATUS_PRECEDENCE[mapped_status]
    updated = 0
    for log in logs:
        if precedence < _log_precedence(log):
            continue

        log.status = mapped_status
        log.provider = 'brevo'
        log.provider_event_payload = event
        if mapped_status in ('sent', 'delivered', 'opened'):
            log.error_message = None
        if mapped_status == 'delivered':
            log.delivered_at = occurred_at
        elif mapped_status == 'opened':
            log.opened_at = occurred_at
        elif mapped_status == 'bounced':
            log.bounced_at = occurred_at
            log.error_message = (event or {}).get('reason') or (event or {}).get('description') or log.error_message
        elif mapped_status == 'blocked':
            log.blocked_at = occurred_at
            log.error_message = (event or {}).get('reason') or (event or {}).get('description') or log.error_message
        updated += 1

    if not updated:
        return {'updated': 0, 'skipped': 1, 'reason': 'older_than_current_status'}
    return {'updated': updated, 'skipped': 0, 'reason': None}

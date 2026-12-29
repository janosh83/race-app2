"""Flask-Mail with a network timeout, which Flask-Mail itself can't set."""
import smtplib

from flask import current_app
from flask_mail import Connection, Mail


class TimeoutConnection(Connection):
    def configure_host(self):
        smtp_class = smtplib.SMTP_SSL if self.mail.use_ssl else smtplib.SMTP
        host = smtp_class(
            self.mail.server, self.mail.port, timeout=current_app.config['MAIL_TIMEOUT'],
        )
        host.set_debuglevel(int(self.mail.debug))
        if self.mail.use_tls:
            host.starttls()
        if self.mail.username and self.mail.password:
            host.login(self.mail.username, self.mail.password)
        return host

    def __exit__(self, exc_type, exc_value, tb):
        try:
            super().__exit__(exc_type, exc_value, tb)
        except OSError:  # includes smtplib.SMTPException
            # Only saying goodbye failed: the message was already accepted, or
            # the original error is on its way up.
            pass


class TimeoutMail(Mail):
    def connect(self):
        return TimeoutConnection(current_app.extensions['mail'])

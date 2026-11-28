import logging
import smtplib
from email.message import EmailMessage

from app.core.config import get_settings

log = logging.getLogger("lms.email")


class EmailNotConfigured(RuntimeError):
    pass


class EmailDeliveryFailed(RuntimeError):
    pass


def send_email(to: str, subject: str, text: str) -> None:
    settings = get_settings()
    if not settings.email_configured:
        raise EmailNotConfigured()
    msg = EmailMessage()
    msg["From"] = settings.smtp_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(text)
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:  # type: ignore[arg-type]
            if settings.smtp_starttls:
                smtp.starttls()
            if settings.smtp_username and settings.smtp_password:
                smtp.login(settings.smtp_username, settings.smtp_password)
            smtp.send_message(msg)
    except (smtplib.SMTPException, OSError) as exc:
        log.exception("Failed to send email to %s", to)
        raise EmailDeliveryFailed() from exc


def password_reset_email(full_name: str, link: str, minutes: int) -> tuple[str, str]:
    settings = get_settings()
    subject = f"Reset your {settings.app_name} password"
    body = (
        f"Hi {full_name},\n\n"
        f"We received a request to reset the password for your {settings.app_name} account.\n"
        f"Use the link below to choose a new password. It expires in {minutes} minutes and can only be used once.\n\n"
        f"{link}\n\n"
        "If you didn't request this, you can ignore this email. Your password won't change.\n"
    )
    return subject, body

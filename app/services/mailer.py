"""Send e-mail through Resend when configured, with SMTP as a fallback."""

import smtplib
from email.message import EmailMessage

import resend
from flask import current_app


def send_mail(to: str, subject: str, body: str) -> bool:
    """Return True if the message was successfully handed to an email provider."""
    cfg = current_app.config
    resend_api_key = cfg.get("RESEND_API_KEY", "").strip()

    # Preferred production path: Resend HTTP API.
    if resend_api_key:
        try:
            resend.api_key = resend_api_key
            resend.Emails.send({
                "from": cfg["MAIL_FROM"],
                "to": [to],
                "subject": subject,
                "text": body,
            })
            return True
        except Exception:
            current_app.logger.exception("Could not send e-mail through Resend to %s", to)
            return False

    # Local/legacy SMTP fallback.
    server = cfg.get("MAIL_SERVER")
    if not server:
        current_app.logger.warning(
            "MAIL NOT CONFIGURED - would send to %s\nSubject: %s\n%s",
            to,
            subject,
            body,
        )
        return False

    message = EmailMessage()
    message["From"] = cfg["MAIL_FROM"]
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)

    try:
        with smtplib.SMTP(server, cfg["MAIL_PORT"], timeout=15) as smtp:
            if cfg["MAIL_USE_TLS"]:
                smtp.starttls()
            if cfg.get("MAIL_USERNAME"):
                smtp.login(cfg["MAIL_USERNAME"], cfg.get("MAIL_PASSWORD", ""))
            smtp.send_message(message)
        return True
    except (OSError, smtplib.SMTPException):
        current_app.logger.exception("Could not send e-mail to %s", to)
        return False

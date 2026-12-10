"""Outgoing e-mail. Credentials come from environment variables only.

Backends (MAIL_BACKEND):
  smtp     - real delivery through SMTP_HOST (default)
  file     - writes .eml files to data/dev_outbox (LOCAL DEVELOPMENT / TESTS ONLY)
  disabled - never sends (parental-consent registration is refused)

Message bodies (which contain one-time codes) are never written to the application log.
"""
import logging
import os
import smtplib
import ssl
import uuid
from email.message import EmailMessage

from . import config
from .security import mask_email

log = logging.getLogger("questionme.mail")


def is_configured():
    if config.MAIL_BACKEND == "file":
        return not config.IS_PRODUCTION
    if config.MAIL_BACKEND == "smtp":
        return bool(config.SMTP_HOST and config.MAIL_FROM)
    return False


def send_mail(to_addr, subject, text_body, html_body=None):
    """Return (ok, error_message). Never raises and never logs the body."""
    if not is_configured():
        return False, "E-mail delivery is not configured on this server."
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = config.MAIL_FROM or "no-reply@questionme.local"
    msg["To"] = to_addr
    msg["Message-ID"] = "<%s@questionme.local>" % uuid.uuid4().hex
    msg.set_content(text_body)
    if html_body:
        msg.add_alternative(html_body, subtype="html")
    try:
        if config.MAIL_BACKEND == "file":
            outbox = os.path.join(config.DATA_DIR, "dev_outbox")
            os.makedirs(outbox, exist_ok=True)
            with open(os.path.join(outbox, uuid.uuid4().hex + ".eml"), "wb") as fh:
                fh.write(bytes(msg))
        else:
            if config.SMTP_USE_SSL:
                server = smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, timeout=15,
                                          context=ssl.create_default_context())
            else:
                server = smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=15)
            with server:
                if config.SMTP_USE_TLS and not config.SMTP_USE_SSL:
                    server.starttls(context=ssl.create_default_context())
                if config.SMTP_USER:
                    server.login(config.SMTP_USER, config.SMTP_PASSWORD)
                server.send_message(msg)
        log.info("Mail sent to %s (subject: %s)", mask_email(to_addr), subject)
        return True, ""
    except Exception as exc:  # noqa: BLE001 - report a safe message, log the type only
        log.error("Mail delivery to %s failed: %s", mask_email(to_addr), type(exc).__name__)
        return False, "The e-mail could not be sent. Please try again later."

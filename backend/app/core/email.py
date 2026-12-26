"""Transactional email over SMTP. In development everything lands in the local Mailpit inbox."""

import logging
import smtplib
from email.message import EmailMessage
from html import escape

from app.core.config import get_settings

log = logging.getLogger("careconnect.email")
outbox: list[EmailMessage] = []  # filled only when APP_ENV=test


def _page(heading: str, intro: str, block: str, footer: str) -> str:
    return f"""<!doctype html><html lang="en"><body style="margin:0;background:#eef3f2;padding:32px 12px;
font-family:Figtree,Segoe UI,Helvetica,Arial,sans-serif;color:#12343b">
<table role="presentation" width="100%"><tr><td align="center">
<table role="presentation" width="520" style="max-width:520px;background:#fff;border-radius:20px;overflow:hidden">
<tr><td style="background:#0e3b43;padding:22px 32px;color:#fff;font-size:18px;font-weight:700">CareConnect AI</td></tr>
<tr><td style="padding:32px"><h1 style="margin:0 0 12px;font-size:24px;line-height:1.25">{escape(heading)}</h1>
<p style="margin:0 0 24px;line-height:1.6;color:#45626a">{escape(intro)}</p>{block}
<p style="margin:24px 0 0;font-size:13px;line-height:1.6;color:#5d777e">{escape(footer)}</p></td></tr></table>
<p style="font-size:12px;color:#5d777e">University research prototype. Synthetic data only. Not for medical use.</p>
</td></tr></table></body></html>"""


def _send(to: str, subject: str, text: str, html: str) -> None:
    settings = get_settings()
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = settings.mail_from, to, subject
    message.set_content(text)
    message.add_alternative(html, subtype="html")
    if settings.app_env == "test":
        outbox.append(message)
        return
    if not settings.smtp_host:
        log.warning("SMTP_HOST is not set, so an email was not sent")
        return
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
            if settings.smtp_tls:
                smtp.starttls()
            if settings.smtp_user:
                smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException) as error:
        # Never log the recipient or the body: both identify a person.
        log.error("Email delivery failed: %s", type(error).__name__)


def send_code(to: str, code: str, purpose: str) -> None:
    minutes = get_settings().email_code_minutes
    if purpose == "reset_password":
        subject, heading = "Reset your CareConnect password", "Reset your password"
        intro = "Enter this code in CareConnect to choose a new password."
    else:
        subject, heading = "Your CareConnect verification code", "Confirm your email address"
        intro = "Enter this code in CareConnect to finish setting up your account."
    footer = f"The code works once and expires in {minutes} minutes. If you did not ask for it, ignore this email."
    block = (
        '<div style="background:#eef3f2;border-radius:14px;padding:20px;text-align:center;font-size:34px;'
        f'font-weight:700;letter-spacing:10px">{code}</div>'
    )
    _send(to, subject, f"{heading}\n\n{intro}\n\n{code}\n\n{footer}", _page(heading, intro, block, footer))


def send_invitation(to: str, name: str, token: str) -> None:
    settings = get_settings()
    # The token sits after '#', so browsers never send it to servers or in referrer headers.
    link = f"{settings.public_url}/activate#token={token}"
    heading = f"Welcome, {name}"
    intro = "Your care organisation has created a CareConnect account for you. Choose a password to activate it."
    footer = f"This link works once and expires in {settings.invitation_hours} hours."
    block = (
        f'<a href="{escape(link)}" style="display:inline-block;background:#0f7c7a;color:#fff;padding:14px 26px;'
        'border-radius:12px;text-decoration:none;font-weight:700">Activate my account</a>'
    )
    _send(
        to,
        "Activate your CareConnect account",
        f"{heading}\n\n{intro}\n\n{link}\n\n{footer}",
        _page(heading, intro, block, footer),
    )

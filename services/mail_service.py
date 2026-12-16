"""Transactional email notifications via Flask-Mail."""

import html
from typing import Optional

from flask import current_app, url_for
from flask_mail import Mail, Message

mail = Mail()


def _send_email(to_email: str, subject: str, body_text: str, body_html: Optional[str] = None) -> bool:
    """Dispatches an email cleanly via Flask-Mail; logs and ignores SMTP errors cleanly."""
    if not to_email:
        return False
    msg = Message(
        subject=subject,
        recipients=[to_email],
        body=body_text,
        html=body_html,
    )
    try:
        mail.send(msg)
        return True
    except Exception as exc:  # pragma: no cover - SMTP server unavailable in offline envs
        current_app.logger.warning(
            "Email dispatch skipped/failed",
            extra={'extra_fields': {'recipient': to_email, 'subject': subject, 'error': str(exc)}},
        )
        return False


def send_verification_email(user_email: str, username: str, token: str) -> bool:
    verify_url = url_for('auth.verify_email', token=token, _external=True)
    safe_user = html.escape(username or '')
    subject = "Verify your Expense Tracker email address"
    text = (
        f"Hi {username},\n\n"
        f"Please verify your email address by visiting:\n{verify_url}\n\n"
        "This link expires in 24 hours."
    )
    body_html = (
        f"<p>Hi <strong>{safe_user}</strong>,</p>"
        f"<p>Please verify your email address by clicking the link below:</p>"
        f"<p><a href=\"{html.escape(verify_url)}\">Verify Email</a></p>"
        f"<p>This link expires in 24 hours.</p>"
    )
    return _send_email(user_email, subject, text, body_html)


def send_password_reset_email(user_email: str, username: str, token: str) -> bool:
    reset_url = url_for('auth.reset_password', token=token, _external=True)
    safe_user = html.escape(username or '')
    subject = "Reset your Expense Tracker password"
    text = (
        f"Hi {username},\n\n"
        f"Reset your password using the link below (valid for 1 hour):\n{reset_url}\n\n"
        "If you did not request a reset, ignore this email."
    )
    body_html = (
        f"<p>Hi <strong>{safe_user}</strong>,</p>"
        f"<p>Click below to reset your password (valid for 1 hour):</p>"
        f"<p><a href=\"{html.escape(reset_url)}\">Reset Password</a></p>"
    )
    return _send_email(user_email, subject, text, body_html)


def send_budget_overrun_email(
    user_email: str,
    username: str,
    category: str,
    spend_display: float,
    limit_display: float,
    currency_symbol: str,
    currency_code: str,
) -> bool:
    subject = f"Budget Alert: '{category}' limit exceeded"
    excess = max(spend_display - limit_display, 0.0)
    text = (
        f"Hi {username},\n\n"
        f"Your '{category}' spending has reached {currency_symbol}{spend_display:,.2f} {currency_code}, "
        f"exceeding your monthly budget of {currency_symbol}{limit_display:,.2f} {currency_code} "
        f"by {currency_symbol}{excess:,.2f}."
    )
    return _send_email(user_email, subject, text)

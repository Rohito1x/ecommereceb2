"""Email OTP verification delivery providers: dev stub (default) or live Brevo API."""

import html
import logging
from typing import Protocol

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

BREVO_EMAIL_URL = "https://api.brevo.com/v3/smtp/email"


class EmailOtpProvider(Protocol):
    def send_email_otp(self, email: str, code: str, purpose: str) -> None: ...


class DevEmailOtpProvider:
    """Dev/test stub: no outbound network traffic."""

    def send_email_otp(self, email: str, code: str, purpose: str) -> None:
        return None


class BrevoEmailOtpProvider:
    """Brevo v3 transactional email API (300/day free tier, REST over HTTPS)."""

    timeout = httpx.Timeout(10.0, connect=5.0)

    def __init__(self, api_key: str, sender_email: str, sender_name: str = "Himagiri B2B") -> None:
        self._api_key = api_key
        self._sender_email = sender_email
        self._sender_name = sender_name

    def send_email_otp(self, email: str, code: str, purpose: str) -> None:
        safe_code = html.escape(code)
        label = "Account Registration" if purpose == "signup" else "Email Verification"
        payload = {
            "sender": {"name": self._sender_name, "email": self._sender_email},
            "to": [{"email": email}],
            "subject": f"Himagiri {label} Code: {code}",
            "textContent": (
                f"Namaste from Himagiri!\n\n"
                f"Your email verification code ({purpose}) is: {code}\n"
                f"This code expires in {settings.otp_expire_minutes} minutes. Never share it.\n"
            ),
            "htmlContent": (
                "<div style='font-family:sans-serif;max-width:480px;margin:0 auto;padding:24px;"
                "border:1px solid #e5e7eb;border-radius:12px;'>"
                "<p style='font-size:12px;text-transform:uppercase;letter-spacing:1px;color:#d9480f;"
                "font-weight:700;margin:0 0 8px;'>Himagiri B2B Marketplace</p>"
                f"<h2 style='margin:0 0 12px;color:#111827;'>{label}</h2>"
                "<p style='color:#374151;font-size:14px;line-height:1.5;'>"
                "Use the 6-digit verification code below to confirm your business email address:"
                "</p>"
                f"<p style='font-size:28px;font-weight:800;letter-spacing:6px;color:#111827;"
                f"background:#f4f5f7;padding:12px 16px;border-radius:8px;text-align:center;'>{safe_code}</p>"
                f"<p style='color:#6b7280;font-size:12px;'>Valid for {settings.otp_expire_minutes} minutes. "
                "If you did not request this code, ignore this email.</p>"
                "</div>"
            ),
        }
        response = httpx.post(
            BREVO_EMAIL_URL,
            headers={
                "api-key": self._api_key,
                "accept": "application/json",
                "content-type": "application/json",
            },
            json=payload,
            timeout=self.timeout,
        )
        response.raise_for_status()


def get_email_otp_provider() -> EmailOtpProvider:
    if settings.email_otp_provider == "brevo":
        return BrevoEmailOtpProvider(
            settings.brevo_api_key,
            settings.brevo_sender_email,
            settings.brevo_sender_name,
        )
    return DevEmailOtpProvider()

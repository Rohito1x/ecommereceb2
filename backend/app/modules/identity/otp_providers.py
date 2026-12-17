"""OTP delivery providers: dev stub (default), live Sparrow SMS, WhatsApp.

The code is generated and HMAC-hashed in `auth.py`; a provider only *sends*
it. Dev console logging is separate (`log_dev_otp`, double-gated). Live
providers use short, strict timeouts so a dead gateway cannot hang a login.
"""

import logging
from typing import Protocol

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

SPARROW_SMS_URL = "https://api.sparrowsms.com/v2/sms/"


class OtpProvider(Protocol):
    def send_otp(self, phone: str, code: str, purpose: str) -> None: ...


class DevOtpProvider:
    """Dev/test stub: nothing leaves the process. The code is available through
    the double-gated console/file logger instead (auth.log_dev_otp)."""

    def send_otp(self, phone: str, code: str, purpose: str) -> None:
        return None


class SparrowSmsOtpProvider:
    """Sparrow SMS v2 gateway (Nepal). ASCII text on purpose: Devanagari would
    force UCS-2 encoding and double the per-SMS cost."""

    timeout = httpx.Timeout(10.0, connect=5.0)

    def __init__(self, token: str, sender: str) -> None:
        self._token = token
        self._from = sender

    def send_otp(self, phone: str, code: str, purpose: str) -> None:
        response = httpx.post(
            SPARROW_SMS_URL,
            data={
                "token": self._token,
                "from": self._from,
                "to": phone,
                "text": f"Himagiri {purpose} code {code}. Valid 5 minutes. Never share it.",
            },
            timeout=self.timeout,
        )
        response.raise_for_status()
        if str(response.json().get("status", "")).lower() != "success":
            raise RuntimeError("sparrow sms gateway rejected the message")


class WhatsappOtpProvider:
    """Delivery through the Meta WhatsApp Cloud API sender."""

    def __init__(self, sender) -> None:  # sender: WhatsAppSender
        self._sender = sender

    def send_otp(self, phone: str, code: str, purpose: str) -> None:
        self._sender.send_text(
            phone, f"Himagiri {purpose} code: {code}. Valid 5 minutes. Never share it."
        )


def get_otp_provider() -> OtpProvider:
    if settings.otp_provider == "sparrow":
        return SparrowSmsOtpProvider(settings.sparrow_sms_token, settings.sparrow_sms_from)
    if settings.otp_provider == "whatsapp":
        from app.modules.whatsapp.sender import get_sender

        return WhatsappOtpProvider(get_sender())
    return DevOtpProvider()

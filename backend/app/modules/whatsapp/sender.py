"""WhatsAppSender: outbound message interface.

Dev/test stub logs to stdout (default when no access token is configured);
the Cloud sender posts to the Meta Graph API. Outbound contractor messages
are read-only facts — quotations and site balances, no contractor login.
"""

from typing import Protocol

import httpx

from app.core.config import settings


class WhatsAppSender(Protocol):
    def send_text(self, to: str, body: str) -> None: ...


class DevWhatsAppSender:
    """Dev/test stub — zero network, logs what would be sent."""

    def send_text(self, to: str, body: str) -> None:
        print(f"[whatsapp→{to}] {body}", flush=True)


class CloudWhatsAppSender:
    """Meta WhatsApp Business Cloud API sender (Graph v21.0).

    Strict short timeouts: a stuck Graph call must never hold a request or the
    outbox worker open. Credentials come from settings only."""

    timeout = httpx.Timeout(10.0, connect=5.0)

    def __init__(self, phone_number_id: str, access_token: str) -> None:
        self._phone_number_id = phone_number_id
        self._token = access_token

    def send_text(self, to: str, body: str) -> None:
        response = httpx.post(
            f"https://graph.facebook.com/v21.0/{self._phone_number_id}/messages",
            json={
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": to,
                "type": "text",
                "text": {"preview_url": False, "body": body},
            },
            headers={"Authorization": f"Bearer {self._token}"},
            timeout=self.timeout,
        )
        response.raise_for_status()


def get_sender() -> WhatsAppSender:
    if settings.whatsapp_access_token and settings.whatsapp_phone_number_id:
        return CloudWhatsAppSender(settings.whatsapp_phone_number_id, settings.whatsapp_access_token)
    return DevWhatsAppSender()

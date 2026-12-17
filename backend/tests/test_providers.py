"""Live adapters (Sparrow SMS, Meta WhatsApp Cloud API) exercised against a
mocked httpx transport — no credentials, no network, exact payload/timeouts."""

import httpx
import pytest

from app.modules.identity.otp_providers import SparrowSmsOtpProvider
from app.modules.whatsapp.sender import CloudWhatsAppSender


class FakeResponse:
    def __init__(self, payload: dict, status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("boom", request=None, response=None)

    def json(self) -> dict:
        return self._payload


def test_sparrow_sms_posts_the_otp_with_strict_timeouts(monkeypatch):
    calls = []

    def fake_post(url, data, timeout):
        calls.append((url, data, timeout))
        return FakeResponse({"status": "success"})

    monkeypatch.setattr(httpx, "post", fake_post)
    SparrowSmsOtpProvider("secret-token", "HIMAGIRI").send_otp(
        "9801000001", "123456", "login"
    )

    url, data, timeout = calls[0]
    assert url == "https://api.sparrowsms.com/v2/sms/"
    assert data["token"] == "secret-token"
    assert data["from"] == "HIMAGIRI"
    assert data["to"] == "9801000001"
    assert "123456" in data["text"]
    assert isinstance(timeout, httpx.Timeout)
    assert timeout.connect == 5.0 and timeout.read == 10.0


def test_sparrow_sms_rejects_a_non_success_gateway_status(monkeypatch):
    monkeypatch.setattr(
        httpx, "post", lambda *a, **k: FakeResponse({"status": "error"})
    )
    with pytest.raises(RuntimeError, match="rejected"):
        SparrowSmsOtpProvider("t", "HIMAGIRI").send_otp("9801000001", "123456", "login")


def test_whatsapp_cloud_sender_uses_graph_api_and_bearer_token(monkeypatch):
    calls = []

    def fake_post(url, json, headers, timeout):
        calls.append((url, json, headers, timeout))
        return FakeResponse({"messages": [{"id": "wamid.1"}]})

    monkeypatch.setattr(httpx, "post", fake_post)
    CloudWhatsAppSender("123456789", "access-token").send_text("9804000001", "Bilty ready")

    url, payload, headers, timeout = calls[0]
    assert url == "https://graph.facebook.com/v21.0/123456789/messages"
    assert payload["messaging_product"] == "whatsapp"
    assert payload["to"] == "9804000001"
    assert payload["type"] == "text"
    assert payload["text"]["body"] == "Bilty ready"
    assert headers["Authorization"] == "Bearer access-token"
    assert isinstance(timeout, httpx.Timeout) and timeout.connect == 5.0


def test_whatsapp_sender_falls_back_to_dev_without_credentials(monkeypatch):
    from app.core.config import settings
    from app.modules.whatsapp.sender import DevWhatsAppSender, get_sender

    monkeypatch.setattr(settings, "whatsapp_access_token", "")
    monkeypatch.setattr(settings, "whatsapp_phone_number_id", "")
    assert isinstance(get_sender(), DevWhatsAppSender)

    monkeypatch.setattr(settings, "whatsapp_access_token", "tok")
    monkeypatch.setattr(settings, "whatsapp_phone_number_id", "999")
    assert isinstance(get_sender(), CloudWhatsAppSender)

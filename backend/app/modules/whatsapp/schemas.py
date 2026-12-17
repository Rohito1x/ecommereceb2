"""WhatsApp module request bodies. Webhook payloads stay raw dicts — Meta's
shape is fixed and signature-verified; only our own inputs are typed here."""

from pydantic import BaseModel, Field


class ContractorQuoteIn(BaseModel):
    order_id: int = Field(ge=1)
    site_ledger_id: int = Field(ge=1)


class ContractorLedgerIn(BaseModel):
    site_ledger_id: int = Field(ge=1)

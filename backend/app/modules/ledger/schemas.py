import re
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, field_validator, model_validator

from app.core.nepali import translate_devanagari_digits

_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO_DT = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}")


class InvoiceLinkIn(BaseModel):
    order_id: int
    external_invoice_no: str
    invoice_date: str | None = None  # ISO date; defaults to today. Backdating
    # to the real Tally invoice date is allowed (never the future).

    @field_validator("external_invoice_no")
    @classmethod
    def _inv(cls, v: str) -> str:
        v = translate_devanagari_digits(v).strip()
        if not v:
            raise ValueError("external_invoice_no is required")
        return v

    @field_validator("invoice_date")
    @classmethod
    def _date(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if not _ISO_DATE.match(v):
            raise ValueError("invoice_date must be YYYY-MM-DD")
        if datetime.fromisoformat(v).date() > datetime.now(UTC).date():
            raise ValueError("invoice_date cannot be in the future")
        return v


class ReceiptAllocationIn(BaseModel):
    order_id: int
    amount_paisa: int

    @field_validator("amount_paisa")
    @classmethod
    def _amt(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("allocation amount must be positive")
        return v


class ReceiptIn(BaseModel):
    buyer_tenant_id: int
    amount_paisa: int
    method: Literal["cash", "bank_transfer", "connectips", "fonepay", "cheque"]
    reference: str
    allocations: list[ReceiptAllocationIn]

    @field_validator("reference")
    @classmethod
    def _ref(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("reference is required")
        return v.strip()

    @model_validator(mode="after")
    def _sum_matches(self) -> "ReceiptIn":
        if self.amount_paisa <= 0:
            raise ValueError("receipt amount must be positive")
        if sum(a.amount_paisa for a in self.allocations) != self.amount_paisa:
            raise ValueError("allocations must sum to the receipt amount")
        return self


class SettlementConfirmIn(BaseModel):
    bank_ref: str
    rail: Literal["principal", "bank_tripartite_escrow", "nrb_psp"] | None = None

    @field_validator("bank_ref")
    @classmethod
    def _ref(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("bank_ref is required (bank confirmation)")
        return v.strip()


class SiteIn(BaseModel):
    name: str
    contractor_name: str
    contractor_phone: str
    address: str = ""

    @field_validator("name", "contractor_name", "contractor_phone")
    @classmethod
    def _nonempty(cls, v: str) -> str:
        v = translate_devanagari_digits(v).strip()
        if not v:
            raise ValueError("required field")
        return v


class SiteEntryIn(BaseModel):
    memo: str
    amount_paisa: int  # signed: goods on udharo positive, payment negative

    @field_validator("memo")
    @classmethod
    def _memo(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("memo is required")
        return v.strip()

    @field_validator("amount_paisa")
    @classmethod
    def _amt(cls, v: int) -> int:
        if v == 0:
            raise ValueError("amount must be non-zero (due positive, payment negative)")
        return v


class ConsentIn(BaseModel):
    bank_name: str
    expires_at: str  # ISO datetime

    @field_validator("bank_name")
    @classmethod
    def _bank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("bank_name is required (consent names the bank)")
        return v

    @field_validator("expires_at")
    @classmethod
    def _exp(cls, v: str) -> str:
        if not _ISO_DT.match(v):
            raise ValueError("expires_at must be an ISO datetime")
        return v

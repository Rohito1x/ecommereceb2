from typing import Literal

from pydantic import BaseModel, field_validator

from app.core.nepali import translate_devanagari_digits


class CheckpostCreate(BaseModel):
    name: str
    note: str = ""

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = translate_devanagari_digits(v).strip()
        if not v:
            raise ValueError("check-post name is required")
        return v


class CheckpostOut(BaseModel):
    id: int
    name: str
    note: str
    pinged_at: str
    pinged_at_bs: str


class DocumentOut(BaseModel):
    id: int
    doc_type: str
    tenant_id: int
    buyer_tenant_id: int | None
    consignment_id: int | None
    sha256: str
    size_bytes: int
    mime_type: str
    seq: int
    prev_hash: str
    doc_hash: str
    created_at: str


class BiltyOut(DocumentOut):
    bilty_no: str


class PodVerifyIn(BaseModel):
    code: str

    @field_validator("code")
    @classmethod
    def _code(cls, v: str) -> str:
        v = translate_devanagari_digits(v).strip()
        if not (v.isdigit() and len(v) == 6):
            raise ValueError("code must be 6 digits")
        return v


class PodVerifyOut(BaseModel):
    consignment_id: int
    pod_verified: bool
    load_id: int
    load_state: str


VctsFormat = Literal["json", "csv"]

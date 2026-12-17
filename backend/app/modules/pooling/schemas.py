import re
from fractions import Fraction
from typing import Literal

from pydantic import BaseModel, field_validator

from app.core.nepali import translate_devanagari_digits

_WEIGHT_RE = re.compile(r"^\d+(\.\d+)?$")


class ConsignmentCreate(BaseModel):
    order_id: int
    zone_id: int
    delivery_address: str
    declared_weight_kg: str  # exact: "12" or "12.5" — grams under the hood
    freight_paisa: int  # BIGINT paisa, human-entered

    @field_validator("delivery_address")
    @classmethod
    def _address(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("delivery_address is required")
        return v.strip()

    @field_validator("declared_weight_kg")
    @classmethod
    def _weight(cls, v: str) -> str:
        v = translate_devanagari_digits(v).strip()
        if not _WEIGHT_RE.match(v):
            raise ValueError("declared_weight_kg must be like '12' or '12.5'")
        grams = Fraction(v) * 1000
        if grams <= 0 or grams.denominator != 1:
            raise ValueError("declared_weight_kg must be positive with gram precision")
        return v

    @field_validator("freight_paisa")
    @classmethod
    def _freight(cls, v: int) -> int:
        if v < 0:
            raise ValueError("freight_paisa must be >= 0")
        return v


class FreightPaymentCreate(BaseModel):
    method: Literal["connectips", "fonepay", "bank_transfer", "cheque"]
    reference: str

    @field_validator("reference")
    @classmethod
    def _ref(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("reference is required (bank/PSP confirmation)")
        return v.strip()


class VctsAckCreate(BaseModel):
    acknowledgement_number: str

    @field_validator("acknowledgement_number")
    @classmethod
    def _ack(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("acknowledgement_number is required")
        return v.strip()


class LoadCreate(BaseModel):
    consignment_ids: list[int]
    carrier_name: str
    carrier_phone: str
    vehicle_no: str = ""  # vehicle registration for the VCTS manifest
    carrier_cost_paisa: int  # BIGINT paisa, human-entered carrier rate
    capacity_kg: int = 10_000

    @field_validator("consignment_ids")
    @classmethod
    def _ids(cls, v: list[int]) -> list[int]:
        if not v:
            raise ValueError("at least one consignment is required")
        return v

    @field_validator("carrier_cost_paisa", "capacity_kg")
    @classmethod
    def _positive(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("must be positive")
        return v


class InsuranceCreate(BaseModel):
    certificate_number: str
    declared_value_paisa: int  # BIGINT paisa (Civil Code 2074 s606)

    @field_validator("certificate_number")
    @classmethod
    def _cert(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("certificate_number is required")
        return v.strip()

    @field_validator("declared_value_paisa")
    @classmethod
    def _value(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("declared_value_paisa must be positive")
        return v


class PodCreate(BaseModel):
    received_by: str
    photo_count: int
    notes: str = ""

    @field_validator("received_by")
    @classmethod
    def _by(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("received_by is required")
        return v.strip()

    @field_validator("photo_count")
    @classmethod
    def _photos(cls, v: int) -> int:
        if v < 1:
            raise ValueError("photo_count must be at least 1")
        return v


class ConsignmentOut(BaseModel):
    id: int
    order_id: int
    tenant_id: int
    buyer_tenant_id: int
    zone_id: int
    zone_name: str
    delivery_address: str
    declared_weight_g: int
    freight_paisa: int
    freight_status: str
    payment_method: str | None
    payment_ref: str | None
    vcts_ack_number: str | None
    load_id: int | None
    created_at: str


class LoadConsignmentOut(BaseModel):
    id: int
    order_id: int
    zone_name: str
    freight_status: str
    vcts_acked: bool


class LoadOut(BaseModel):
    id: int
    state: str
    carrier_name: str
    carrier_phone: str
    vehicle_no: str | None
    carrier_cost_paisa: int
    capacity_kg: int
    mini_truck_split: bool
    insurance_number: str | None
    insurance_declared_value_paisa: int | None
    cutoff_at: str | None
    cutoff_bs: str | None
    sealed_at: str | None
    departed_at: str | None
    pod_submitted_at: str | None
    created_at: str
    consignments: list[LoadConsignmentOut]


class CutoffOut(BaseModel):
    zone_id: int
    zone_name: str
    adjacency_group: str
    next_cutoff_utc: str
    next_cutoff_bs: str

import re
from typing import Literal

from pydantic import BaseModel, field_validator, model_validator

from app.core.money import SAAS_PRICES_PAISA
from app.core.nepali import normalize_digits

PHONE_RE = r"^\d{9,10}$"
PAN_RE = r"^\d{9}$"
EMAIL_RE = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


def _normalize_email(v: str) -> str:
    s = v.strip().lower()
    if len(s) > 254 or not re.match(EMAIL_RE, s):
        raise ValueError("invalid email address")
    return s


def _clean_phone_or_email(v: str | None) -> str | None:
    if v is None or not v.strip():
        return None
    if "@" in v:
        return _normalize_email(v)
    norm = normalize_digits(v)
    if not re.match(PHONE_RE, norm):
        raise ValueError("phone must be 9-10 digits")
    return norm


class EmailOtpRequestIn(BaseModel):
    email: str
    purpose: Literal["login", "signup", "verify_email", "password_reset"] = "signup"

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return _normalize_email(v)


class EmailOtpVerifyIn(BaseModel):
    email: str
    code: str

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return _normalize_email(v)

    @field_validator("code")
    @classmethod
    def _code(cls, v: str) -> str:
        v = normalize_digits(v)
        if not re.match(r"^\d{6}$", v):
            raise ValueError("code must be 6 digits")
        return v


class EmailOtpVerifyTokenIn(EmailOtpVerifyIn):
    purpose: Literal["signup", "verify_email", "password_reset"] = "signup"


class EmailVerificationTokenOut(BaseModel):
    email_verification_token: str
    expires_in_seconds: int = 900


class OtpRequest(BaseModel):
    phone: str
    purpose: Literal["login", "signup", "password_reset"] = "login"

    @field_validator("phone")
    @classmethod
    def _normalize(cls, v: str) -> str:
        # Devanagari digits ०–९ normalize to ASCII at ingress (AGENTS.md §3.5)
        v = normalize_digits(v)
        if not re.match(PHONE_RE, v):
            raise ValueError("phone must be 9-10 digits")
        return v


class OtpVerify(OtpRequest):
    code: str

    @field_validator("code")
    @classmethod
    def _code(cls, v: str) -> str:
        v = normalize_digits(v)
        if not re.match(r"^\d{6}$", v):
            raise ValueError("code must be 6 digits")
        return v


class OtpPurposeVerify(OtpVerify):
    purpose: Literal["signup", "password_reset"]


class OtpPurposeTokenOut(BaseModel):
    otp_verification_token: str
    expires_in_seconds: int = 900


class SignupIn(BaseModel):
    phone: str
    otp_verification_token: str | None = None
    otp_code: str | None = None
    email: str | None = None
    email_verification_token: str | None = None
    email_otp_code: str | None = None
    password: str
    business_name: str
    full_name: str = ""
    role: Literal["buyer", "seller", "both"] = "buyer"
    trade_hub_id: int | None = None
    trade_hub_slug: str | None = None
    pan: str | None = None
    vat_registered: bool = False

    @field_validator("email")
    @classmethod
    def _email(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        return _normalize_email(v)

    @field_validator("email_otp_code")
    @classmethod
    def _email_code(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = normalize_digits(v)
        if not re.match(r"^\d{6}$", v):
            raise ValueError("email_otp_code must be 6 digits")
        return v

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        v = normalize_digits(v)
        if not re.match(PHONE_RE, v):
            raise ValueError("phone must be 9-10 digits")
        return v

    @field_validator("otp_code")
    @classmethod
    def _otp_code(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = normalize_digits(v)
        if not re.match(r"^\d{6}$", v):
            raise ValueError("otp_code must be 6 digits")
        return v

    @field_validator("pan")
    @classmethod
    def _pan(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        v = normalize_digits(v)
        if not re.match(PAN_RE, v):
            raise ValueError("PAN must be 9 digits")
        return v

    @field_validator("password")
    @classmethod
    def _pw(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("password must be at least 8 characters")
        if len(v) > 128:
            raise ValueError("password must be at most 128 characters")
        return v

    @field_validator("business_name")
    @classmethod
    def _bname(cls, v: str) -> str:
        s = v.strip()
        if len(s) < 2:
            raise ValueError("business_name must be at least 2 characters")
        return s

    @model_validator(mode="after")
    def _require_verification(self) -> "SignupIn":
        has_phone_proof = bool(self.otp_verification_token or self.otp_code)
        has_email_proof = bool(self.email_verification_token or self.email_otp_code)
        if self.email is not None and not has_email_proof:
            raise ValueError("email must be verified with email_verification_token or email_otp_code")
        if self.email is None and has_email_proof:
            raise ValueError("email is required with email verification proof")
        if not has_phone_proof and not (self.email is not None and has_email_proof):
            raise ValueError("verify either business email or phone before signup")
        return self


class _IdentifierMixin(BaseModel):
    phone: str | None = None
    email: str | None = None

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        return _clean_phone_or_email(v)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        return _normalize_email(v)

    @model_validator(mode="after")
    def _require_identifier(self) -> "_IdentifierMixin":
        if self.phone and "@" in self.phone and self.email is None:
            self.email = self.phone
            self.phone = None
        if not self.phone and not self.email:
            raise ValueError("email or phone is required")
        return self


class PasswordLoginIn(_IdentifierMixin):
    password: str


class ForgotPasswordIn(_IdentifierMixin):
    pass


class PasswordResetIn(_IdentifierMixin):
    otp_verification_token: str | None = None
    email_verification_token: str | None = None
    code: str | None = None
    new_password: str

    @field_validator("code")
    @classmethod
    def _code(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = normalize_digits(v)
        if not re.match(r"^\d{6}$", v):
            raise ValueError("code must be 6 digits")
        return v

    @field_validator("new_password")
    @classmethod
    def _pw(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("new_password must be at least 8 characters")
        if len(v) > 128:
            raise ValueError("new_password must be at most 128 characters")
        return v

    @model_validator(mode="after")
    def _require_proof(self) -> "PasswordResetIn":
        if self.email and not self.email_verification_token and not self.otp_verification_token and not self.code:
            raise ValueError("email_verification_token or code is required")
        if self.phone and not self.otp_verification_token and not self.code:
            raise ValueError("otp_verification_token or code is required")
        return self


class TenantCreate(BaseModel):
    kind: Literal["supplier", "wholesaler"]
    name: str
    pan: str | None = None
    vat_registered: bool = False
    saas_tier: Literal["starter", "growth", "multi_branch"] | None = None
    owner_phone: str
    owner_name: str = ""

    @field_validator("pan")
    @classmethod
    def _pan(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = normalize_digits(v)
        if not re.match(PAN_RE, v):
            raise ValueError("PAN must be 9 digits")
        return v

    @field_validator("owner_phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        v = normalize_digits(v)
        if not re.match(PHONE_RE, v):
            raise ValueError("owner_phone must be 9-10 digits")
        return v

    @model_validator(mode="after")
    def _require_tier_for_supplier(self) -> "TenantCreate":
        if self.kind == "supplier" and self.saas_tier is None:
            raise ValueError("supplier tenants require a saas_tier")
        return self

    @property
    def price_paisa(self) -> int:
        return SAAS_PRICES_PAISA[self.saas_tier] if self.kind == "supplier" else 0


class KycVerify(BaseModel):
    pan: str | None = None
    vat_registered: bool | None = None

    @field_validator("pan")
    @classmethod
    def _pan(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = normalize_digits(v)
        if not re.match(PAN_RE, v):
            raise ValueError("PAN must be 9 digits")
        return v


class DealerTierCreate(BaseModel):
    name: str


class StaffCreate(BaseModel):
    phone: str
    full_name: str = ""

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        v = normalize_digits(v)
        if not re.match(PHONE_RE, v):
            raise ValueError("phone must be 9-10 digits")
        return v


class DealerTierAssignmentCreate(BaseModel):
    dealer_phone: str
    tier_id: int

    @field_validator("dealer_phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        v = normalize_digits(v)
        if not re.match(PHONE_RE, v):
            raise ValueError("dealer_phone must be 9-10 digits")
        return v


class TenantOut(BaseModel):
    id: int
    kind: str
    name: str
    pan: str | None
    vat_registered: bool
    kyc_status: str
    kyc_verified_at: str | None
    monthly_price_paisa: int
    can_buy: bool = False
    can_sell: bool = False
    trade_hub_id: int | None = None
    contract_accepted: bool = False
    contract_accepted_at: str | None = None

    @classmethod
    def of(cls, t, contract_accepted: bool = False, contract_accepted_at=None) -> "TenantOut":
        return cls(
            id=t.id,
            kind=t.kind,
            name=t.name,
            pan=t.pan,
            vat_registered=t.vat_registered,
            kyc_status=t.kyc_status,
            kyc_verified_at=t.kyc_verified_at.isoformat() if t.kyc_verified_at else None,
            monthly_price_paisa=t.monthly_price_paisa,
            can_buy=bool(getattr(t, "can_buy", t.kind == "wholesaler")),
            can_sell=bool(getattr(t, "can_sell", t.kind == "supplier")),
            trade_hub_id=getattr(t, "trade_hub_id", None),
            contract_accepted=contract_accepted,
            contract_accepted_at=contract_accepted_at.isoformat() if contract_accepted_at else None,
        )


class UserOut(BaseModel):
    id: int
    tenant_id: int | None
    phone: str
    full_name: str
    role: str
    email: str | None = None
    email_verified_at: str | None = None


class LoginOut(BaseModel):
    token: str
    user: UserOut
    tenant: TenantOut | None


class DealerTierOut(BaseModel):
    id: int
    name: str


class DealerTierAssignmentOut(BaseModel):
    id: int
    dealer_phone: str
    tier_id: int

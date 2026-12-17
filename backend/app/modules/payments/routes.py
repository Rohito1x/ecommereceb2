"""Gateway-backed SaaS subscription & prepaid LTL freight verification routes.

NRB Policy 2079 boundary: Himagiri NEVER holds self-custodied funds or buyer wallets.
This module only initiates signed external gateway redirects (Fonepay / eSewa v2)
and verifies HMAC callbacks to activate SaaS subscriptions or record prepaid freight.
"""

import secrets
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db
from app.core.idempotency import require_idempotency
from app.core.timeutil import utcnow
from app.modules.identity.auth import UserContext, ensure_supplier, get_current_user
from app.modules.marketplace.models import AuditLog, PaymentEvent
from app.modules.payments.esewa import (
    decode_esewa_data_b64,
    format_esewa_amount,
    get_esewa_credentials,
    sign_esewa_v2,
    verify_esewa_v2_callback,
)
from app.modules.payments.fonepay import (
    format_paisa_npr,
    get_fonepay_credentials,
    sign_fonepay_request,
    verify_fonepay_callback,
)
from app.modules.pooling.models import Consignment
from app.modules.subscriptions.service import PLANS

router = APIRouter()


class PaymentInitiateIn(BaseModel):
    purpose: Literal["subscription", "freight"]
    plan: Literal["starter", "growth", "multi_branch"] | None = None
    consignment_id: int | None = None
    return_url: str = "http://localhost:3000/seller/subscription"


class PaymentVerifyIn(BaseModel):
    transaction_uuid: str
    gateway_ref: str | None = None
    status: str = "COMPLETE"
    amount_paisa: int | None = None
    signature: str | None = None
    # Optional eSewa v2 raw/base64 fields
    data_b64: str | None = None
    signed_field_names: str | None = None
    total_amount: str | None = None
    product_code: str | None = None
    transaction_code: str | None = None


@router.post("/payments/{gateway}/initiate")
def initiate_payment(
    gateway: Literal["fonepay", "esewa"],
    payload: PaymentInitiateIn,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(get_current_user),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict:
    if ctx.tenant_id is None:
        raise HTTPException(status_code=403, detail="tenant account required")
    require_idempotency(db, idempotency_key, f"POST /payments/{gateway}/initiate", ctx.tenant_id)

    raw_meta: dict = {"return_url": payload.return_url[:300]}
    if payload.purpose == "subscription":
        ensure_supplier(db, ctx)
        if payload.plan is None:
            raise HTTPException(status_code=422, detail="plan is required for subscription payment")
        plan = PLANS[payload.plan]
        amount_paisa = plan.price_paisa
        target_id = ctx.tenant_id
        raw_meta["plan"] = payload.plan
    else:
        if payload.consignment_id is None:
            raise HTTPException(status_code=422, detail="consignment_id is required for freight payment")
        c = db.get(Consignment, payload.consignment_id)
        if c is None:
            raise HTTPException(status_code=404, detail="consignment not found")
        if c.freight_paisa <= 0:
            raise HTTPException(status_code=422, detail="consignment freight_paisa must be positive")
        amount_paisa = c.freight_paisa
        target_id = c.id
        raw_meta["consignment_id"] = c.id

    tx_uuid = f"HG-{gateway.upper()}-{ctx.tenant_id}-{secrets.token_hex(6).upper()}"

    if gateway == "fonepay":
        creds = get_fonepay_credentials()
        sig = sign_fonepay_request(
            merchant_code=creds.merchant_code,
            prn=tx_uuid,
            amount_paisa=amount_paisa,
            remarks=payload.purpose,
            return_url=payload.return_url,
            secret_key=creds.secret_key,
        )
        form_fields = {
            "PID": creds.merchant_code,
            "MD": "P",
            "PRN": tx_uuid,
            "AMT": format_paisa_npr(amount_paisa),
            "CRN": "NPR",
            "R1": payload.purpose,
            "RU": payload.return_url,
            "DV": sig,
        }
        action_url = creds.gateway_url
        is_sandbox = creds.is_sandbox
    else:
        creds = get_esewa_credentials()
        amt_str = format_esewa_amount(amount_paisa)
        signed_names = "total_amount,transaction_uuid,product_code"
        base_fields = {
            "amount": amt_str,
            "tax_amount": "0",
            "total_amount": amt_str,
            "transaction_uuid": tx_uuid,
            "product_code": creds.product_code,
            "product_service_charge": "0",
            "product_delivery_charge": "0",
            "success_url": payload.return_url,
            "failure_url": payload.return_url,
            "signed_field_names": signed_names,
        }
        base_fields["signature"] = sign_esewa_v2(
            fields=base_fields,
            signed_field_names=signed_names,
            secret_key=creds.secret_key,
        )
        form_fields = base_fields
        action_url = creds.form_url
        is_sandbox = creds.is_sandbox

    ev = PaymentEvent(
        tenant_id=ctx.tenant_id,
        gateway=gateway,
        transaction_uuid=tx_uuid,
        purpose=payload.purpose,
        target_id=target_id,
        amount_paisa=amount_paisa,
        status="initiated",
        raw_payload=raw_meta,
        created_at=utcnow(),
    )
    db.add(ev)
    db.add(
        AuditLog(
            actor_user_id=ctx.user_id,
            actor_tenant_id=ctx.tenant_id,
            action=f"payment.initiated.{gateway}",
            target_type=payload.purpose,
            target_id=target_id,
            detail_json={"transaction_uuid": tx_uuid, "amount_paisa": amount_paisa, "sandbox": is_sandbox},
            created_at=utcnow(),
        )
    )
    db.commit()

    return {
        "gateway": gateway,
        "transaction_uuid": tx_uuid,
        "purpose": payload.purpose,
        "amount_paisa": amount_paisa,
        "action_url": action_url,
        "fields": form_fields,
        "sandbox_mode": is_sandbox and settings.env != "prod",
    }


@router.post("/payments/{gateway}/verify")
def verify_payment(
    gateway: Literal["fonepay", "esewa"],
    payload: PaymentVerifyIn,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(get_current_user),
) -> dict:
    if ctx.tenant_id is None:
        raise HTTPException(status_code=403, detail="tenant account required")

    ev = db.scalar(
        select(PaymentEvent)
        .where(
            PaymentEvent.transaction_uuid == payload.transaction_uuid,
            PaymentEvent.gateway == gateway,
            PaymentEvent.tenant_id == ctx.tenant_id,
        )
        .with_for_update()
    )
    if ev is None:
        raise HTTPException(status_code=404, detail="payment event not found")

    if gateway == "fonepay":
        if payload.amount_paisa is not None and payload.amount_paisa != ev.amount_paisa:
            raise HTTPException(status_code=422, detail="amount mismatch")
        gw_ref = payload.gateway_ref or ""
        verify_fonepay_callback(
            prn=ev.transaction_uuid,
            amount_paisa=ev.amount_paisa,
            status=payload.status,
            gateway_ref=gw_ref,
            signature=payload.signature or "",
        )
    else:
        esewa_payload: dict
        if payload.data_b64:
            esewa_payload = decode_esewa_data_b64(payload.data_b64)
        else:
            esewa_payload = {
                "transaction_uuid": payload.transaction_uuid,
                "transaction_code": payload.transaction_code or payload.gateway_ref or "",
                "status": payload.status,
                "total_amount": payload.total_amount or format_esewa_amount(ev.amount_paisa),
                "product_code": payload.product_code or get_esewa_credentials().product_code,
                "signed_field_names": payload.signed_field_names or "",
                "signature": payload.signature or "",
            }
        gw_ref = verify_esewa_v2_callback(
            payload=esewa_payload,
            expected_transaction_uuid=ev.transaction_uuid,
            expected_amount_paisa=ev.amount_paisa,
        )

    # Idempotent replay handling AFTER HMAC signature verification succeeded
    if ev.status == "verified":
        return {
            "status": "verified",
            "idempotent_replay": True,
            "gateway": gateway,
            "transaction_uuid": ev.transaction_uuid,
            "purpose": ev.purpose,
            "target_id": ev.target_id,
            "amount_paisa": ev.amount_paisa,
            "gateway_ref": ev.gateway_ref,
        }

    now = utcnow()
    if ev.purpose == "subscription":
        plan = str((ev.raw_payload or {}).get("plan") or "starter")
        db.execute(
            text("SELECT payment_id, expires_at FROM apply_verified_subscription_payment(:t, :p, :a, :m, :r, :u)"),
            {
                "t": ctx.tenant_id,
                "p": plan,
                "a": ev.amount_paisa,
                "m": gateway,
                "r": gw_ref or ev.transaction_uuid,
                "u": ctx.user_id,
            },
        ).fetchone()
    else:
        c = db.get(Consignment, ev.target_id)
        if c is None:
            raise HTTPException(status_code=404, detail="consignment not found")
        c.freight_status = "funds_cleared"
        c.payment_method = gateway
        c.payment_ref = gw_ref or ev.transaction_uuid
        c.freight_cleared_at = now

    ev.status = "verified"
    ev.gateway_ref = gw_ref or ev.transaction_uuid
    ev.verified_at = now
    db.add(
        AuditLog(
            actor_user_id=ctx.user_id,
            actor_tenant_id=ctx.tenant_id,
            action=f"payment.verified.{gateway}",
            target_type=ev.purpose,
            target_id=ev.target_id,
            detail_json={"transaction_uuid": ev.transaction_uuid, "gateway_ref": ev.gateway_ref},
            created_at=now,
        )
    )
    db.commit()
    return {
        "status": "verified",
        "idempotent_replay": False,
        "gateway": gateway,
        "transaction_uuid": ev.transaction_uuid,
        "purpose": ev.purpose,
        "target_id": ev.target_id,
        "amount_paisa": ev.amount_paisa,
        "gateway_ref": ev.gateway_ref,
    }

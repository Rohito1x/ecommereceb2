from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.idempotency import require_idempotency
from app.core.timeutil import utcnow
from app.modules.identity import terms
from app.modules.identity.auth import (
    UserContext,
    authenticate_password,
    ensure_seller_active,
    ensure_supplier,
    get_current_user,
    issue_email_otp,
    issue_otp,
    require_platform_admin,
    require_tenant_owner,
    reset_user_password,
    signup_business,
    verify_email_otp,
    verify_email_otp_for_purpose,
    verify_otp,
    verify_otp_for_purpose,
    verify_user_email_code,
)
from app.modules.identity.models import (
    DealerTier,
    DealerTierAssignment,
    SellerContract,
    Tenant,
    User,
)
from app.modules.identity.schemas import (
    DealerTierAssignmentCreate,
    DealerTierAssignmentOut,
    DealerTierCreate,
    DealerTierOut,
    EmailOtpRequestIn,
    EmailOtpVerifyIn,
    EmailOtpVerifyTokenIn,
    EmailVerificationTokenOut,
    ForgotPasswordIn,
    KycVerify,
    LoginOut,
    OtpPurposeTokenOut,
    OtpPurposeVerify,
    OtpRequest,
    OtpVerify,
    PasswordLoginIn,
    PasswordResetIn,
    SignupIn,
    StaffCreate,
    TenantCreate,
    TenantOut,
    UserOut,
)
from app.modules.subscriptions import service as subscriptions

router = APIRouter()


def _ctx_to_user_out(ctx: UserContext) -> UserOut:
    return UserOut(
        id=ctx.user_id,
        tenant_id=ctx.tenant_id,
        phone=ctx.phone,
        full_name=ctx.full_name,
        role=ctx.role,
        email=ctx.email,
        email_verified_at=ctx.email_verified_at.isoformat() if ctx.email_verified_at else None,
    )


def _model_to_user_out(u: User) -> UserOut:
    return UserOut(
        id=u.id,
        tenant_id=u.tenant_id,
        phone=u.phone,
        full_name=u.full_name,
        role=u.role,
        email=u.email,
        email_verified_at=u.email_verified_at.isoformat() if u.email_verified_at else None,
    )


def _build_login_out(db: Session, token: str, ctx: UserContext) -> LoginOut:
    user = _ctx_to_user_out(ctx)
    tenant_out = None
    if ctx.tenant_id is not None:
        from app.core.db import set_tenant_guc

        set_tenant_guc(db, ctx.tenant_id)
        t = db.get(Tenant, ctx.tenant_id)
        if t is not None:
            contract = db.scalar(select(SellerContract).where(SellerContract.tenant_id == t.id))
            tenant_out = TenantOut.of(
                t,
                contract_accepted=contract is not None,
                contract_accepted_at=contract.accepted_at if contract else None,
            )
    return LoginOut(token=token, user=user, tenant=tenant_out)


@router.post("/auth/otp/request", status_code=202)
def otp_request(payload: OtpRequest, db: Session = Depends(get_db)) -> dict:
    issue_otp(db, payload.phone, purpose=payload.purpose)
    return {"detail": "otp sent if the phone is registered"}


@router.post("/auth/otp/verify", response_model=LoginOut)
def otp_verify(payload: OtpVerify, db: Session = Depends(get_db)) -> LoginOut:
    token, ctx = verify_otp(db, payload.phone, payload.code)
    return _build_login_out(db, token, ctx)


@router.post("/auth/otp/verify-token", response_model=OtpPurposeTokenOut)
def otp_verify_purpose(payload: OtpPurposeVerify, db: Session = Depends(get_db)) -> OtpPurposeTokenOut:
    tok = verify_otp_for_purpose(db, payload.phone, payload.code, payload.purpose)
    return OtpPurposeTokenOut(otp_verification_token=tok)


@router.post("/auth/email/request", status_code=202)
def email_otp_request(payload: EmailOtpRequestIn, db: Session = Depends(get_db)) -> dict:
    issue_email_otp(db, payload.email, purpose=payload.purpose)
    return {"detail": "verification code sent"}


@router.post("/auth/email/verify-token", response_model=EmailVerificationTokenOut)
def email_otp_verify_token(
    payload: EmailOtpVerifyTokenIn,
    db: Session = Depends(get_db),
) -> EmailVerificationTokenOut:
    tok = verify_email_otp_for_purpose(db, payload.email, payload.code, payload.purpose)
    return EmailVerificationTokenOut(email_verification_token=tok)


@router.post("/auth/email/login", response_model=LoginOut)
def email_otp_login(payload: EmailOtpVerifyIn, db: Session = Depends(get_db)) -> LoginOut:
    token, ctx = verify_email_otp(db, payload.email, payload.code)
    return _build_login_out(db, token, ctx)


@router.post("/auth/email/verify", response_model=UserOut)
def email_verify_account(
    payload: EmailOtpVerifyIn,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(get_current_user),
) -> UserOut:
    updated = verify_user_email_code(db, ctx=ctx, email=payload.email, code=payload.code)
    return _ctx_to_user_out(updated)


@router.post("/auth/signup", response_model=LoginOut, status_code=201)
def auth_signup(
    payload: SignupIn,
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> LoginOut:
    if idempotency_key:
        require_idempotency(db, idempotency_key, "POST /auth/signup", None)
    token, ctx = signup_business(
        db,
        phone=payload.phone,
        password=payload.password,
        business_name=payload.business_name,
        full_name=payload.full_name,
        role=payload.role,
        trade_hub_id=payload.trade_hub_id,
        trade_hub_slug=payload.trade_hub_slug,
        pan=payload.pan,
        vat_registered=payload.vat_registered,
        otp_verification_token=payload.otp_verification_token,
        otp_code=payload.otp_code,
        email=payload.email,
        email_verification_token=payload.email_verification_token,
        email_otp_code=payload.email_otp_code,
    )
    return _build_login_out(db, token, ctx)


@router.post("/auth/login/password", response_model=LoginOut)
def login_password(payload: PasswordLoginIn, db: Session = Depends(get_db)) -> LoginOut:
    token, ctx = authenticate_password(db, payload.phone, payload.password, email=payload.email)
    return _build_login_out(db, token, ctx)


@router.post("/auth/password/forgot", status_code=202)
def forgot_password(payload: ForgotPasswordIn, db: Session = Depends(get_db)) -> dict:
    if payload.email:
        issue_email_otp(db, payload.email, purpose="password_reset")
        return {"detail": "otp sent if the email is registered"}
    if not payload.phone:
        raise HTTPException(status_code=422, detail="email or phone is required")
    issue_otp(db, payload.phone, purpose="password_reset")
    return {"detail": "otp sent if the phone is registered"}


@router.post("/auth/password/reset")
def password_reset(payload: PasswordResetIn, db: Session = Depends(get_db)) -> dict:
    reset_user_password(
        db,
        phone=payload.phone,
        email=payload.email,
        new_password=payload.new_password,
        otp_verification_token=payload.otp_verification_token,
        email_verification_token=payload.email_verification_token,
        code=payload.code,
    )
    return {"detail": "password reset successful; please sign in again"}


@router.get("/account/privacy/export")
def privacy_export(
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(get_current_user),
) -> dict:
    """GDPR / Nepal Individual Privacy Act (2075) subject access export (RLS-scoped)."""
    from app.modules.catalog_orders.models import Order
    from app.modules.ledger.models import BankConsent, SiteLedger
    from app.modules.marketplace.models import BuyerAddress, CartItem, Rfq

    u = db.execute(
        text(
            "SELECT id, tenant_id, phone, full_name, role, email, email_verified_at, created_at "
            "FROM users WHERE id = :id"
        ),
        {"id": ctx.user_id},
    ).fetchone()
    user_data = (
        {
            "id": u[0],
            "tenant_id": u[1],
            "phone": u[2],
            "full_name": u[3],
            "role": u[4],
            "email": u[5],
            "email_verified_at": u[6].isoformat() if u[6] else None,
            "created_at": u[7].isoformat() if u[7] else None,
        }
        if u
        else {
            "id": ctx.user_id,
            "phone": ctx.phone,
            "full_name": ctx.full_name,
            "role": ctx.role,
            "email": ctx.email,
            "email_verified_at": ctx.email_verified_at.isoformat() if ctx.email_verified_at else None,
        }
    )
    tenant_data = None
    addresses = []
    orders = []
    cart = []
    rfqs = []
    consents = []
    site_ledgers = []
    if ctx.tenant_id is not None:
        t = db.get(Tenant, ctx.tenant_id)
        if t is not None:
            tenant_data = TenantOut.of(t).model_dump()
        addresses = [
            {
                "id": a.id,
                "label": a.label,
                "district": a.district,
                "address_line": a.address_line,
                "contact_phone": a.contact_phone,
                "is_default": a.is_default,
            }
            for a in db.scalars(
                select(BuyerAddress).where(BuyerAddress.tenant_id == ctx.tenant_id).order_by(BuyerAddress.id)
            )
        ]
        orders = [
            {
                "id": o.id,
                "state": o.state,
                "channel": o.channel,
                "total_paisa": o.total_paisa,
                "suraksha_status": o.suraksha_status,
                "created_at": o.created_at.isoformat(),
            }
            for o in db.scalars(select(Order).order_by(Order.id.desc()).limit(200))
        ]
        cart = [
            {
                "id": c.id,
                "product_id": c.product_id,
                "unit": c.unit,
                "qty_num": c.qty_num,
                "qty_den": c.qty_den,
            }
            for c in db.scalars(select(CartItem).where(CartItem.tenant_id == ctx.tenant_id).order_by(CartItem.id))
        ]
        rfqs = [
            {
                "id": r.id,
                "title": r.title,
                "category": r.category,
                "state": r.state,
                "created_at": r.created_at.isoformat(),
            }
            for r in db.scalars(select(Rfq).where(Rfq.tenant_id == ctx.tenant_id).order_by(Rfq.id))
        ]
        consents = [
            {
                "id": bc.id,
                "bank_name": bc.bank_name,
                "scope": bc.scope,
                "expires_at": bc.expires_at.isoformat(),
                "revoked_at": bc.revoked_at.isoformat() if bc.revoked_at else None,
            }
            for bc in db.scalars(
                select(BankConsent).where(BankConsent.tenant_id == ctx.tenant_id).order_by(BankConsent.id)
            )
        ]
        site_ledgers = [
            {
                "id": sl.id,
                "contractor_name": sl.contractor_name,
                "site_name": sl.site_name,
            }
            for sl in db.scalars(
                select(SiteLedger).where(SiteLedger.tenant_id == ctx.tenant_id).order_by(SiteLedger.id)
            )
        ]
    return {
        "exported_at": utcnow().isoformat(),
        "user": user_data,
        "tenant": tenant_data,
        "addresses": addresses,
        "orders": orders,
        "cart_items": cart,
        "rfqs": rfqs,
        "bank_consents": consents,
        "site_ledgers": site_ledgers,
        "retention_boundary_note": (
            "Immutable double-entry accounting journals (journal_entries), VCTS/POD compliance "
            "records (documents), and Electronic Commerce Act 2081 signed seller agreements "
            "(seller_contracts) are retained per statutory tax and audit law and cannot be erased."
        ),
    }


@router.post("/auth/logout")
def logout(
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(get_current_user),
    authorization: str | None = Header(default=None),
) -> dict:
    """Revoke the presented bearer token immediately: any later reuse is 401."""
    token = (authorization or "").removeprefix("Bearer ").strip()
    db.execute(
        text(
            "UPDATE session_tokens SET revoked_at = now() "
            "WHERE token = :t AND revoked_at IS NULL"
        ),
        {"t": token},
    )
    db.commit()
    return {"detail": "logged out"}


@router.get("/tenants/me", response_model=TenantOut)
def tenants_me(
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(get_current_user),
) -> TenantOut:
    if ctx.tenant_id is None:
        raise HTTPException(status_code=403, detail="platform admin has no tenant profile")
    t = db.get(Tenant, ctx.tenant_id)
    if t is None:
        raise HTTPException(status_code=404, detail="tenant not found")
    contract = db.scalar(select(SellerContract).where(SellerContract.tenant_id == t.id))
    return TenantOut.of(
        t,
        contract_accepted=contract is not None,
        contract_accepted_at=contract.accepted_at if contract else None,
    )


@router.post("/tenants/me/contract/accept", response_model=TenantOut)
def accept_contract(
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> TenantOut:
    require_idempotency(db, idempotency_key, "POST /tenants/me/contract/accept", ctx.tenant_id)
    tenant = db.get(Tenant, ctx.tenant_id)
    if not (tenant.kind == "supplier" or tenant.can_sell):
        raise HTTPException(status_code=403, detail="only supplier tenants sign the seller agreement")
    existing = db.scalar(select(SellerContract).where(SellerContract.tenant_id == tenant.id))
    if existing is not None:
        raise HTTPException(status_code=409, detail="contract already accepted")
    contract = SellerContract(
        tenant_id=tenant.id,
        contract_version=terms.SELLER_CONTRACT_VERSION,
        terms_sha256=terms.TERMS_SHA256,
        accepted_by_user_id=ctx.user_id,
        accepted_at=utcnow(),
    )
    db.add(contract)
    db.commit()
    # Never query after commit: the transaction-local tenant GUC is gone, RLS
    # would hide the row. The ORM object already carries the response.
    return TenantOut.of(tenant, contract_accepted=True, contract_accepted_at=contract.accepted_at)


@router.get("/tenants/me/dealer-tiers", response_model=list[DealerTierOut])
def list_dealer_tiers(
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> list[DealerTier]:
    ensure_supplier(db, ctx)
    return list(db.scalars(select(DealerTier).where(DealerTier.tenant_id == ctx.tenant_id)))


@router.post("/tenants/me/dealer-tiers", response_model=DealerTierOut, status_code=201)
def create_dealer_tier(
    payload: DealerTierCreate,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> DealerTier:
    ensure_seller_active(db, ctx)
    require_idempotency(db, idempotency_key, "POST /tenants/me/dealer-tiers", ctx.tenant_id)
    tier = DealerTier(tenant_id=ctx.tenant_id, name=payload.name.strip(), created_at=utcnow())
    db.add(tier)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="tier name already exists") from None
    return tier


@router.get("/tenants/me/dealer-tier-assignments", response_model=list[DealerTierAssignmentOut])
def list_dealer_tier_assignments(
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> list[DealerTierAssignmentOut]:
    ensure_supplier(db, ctx)
    rows = db.scalars(
        select(DealerTierAssignment)
        .where(DealerTierAssignment.tenant_id == ctx.tenant_id)
        .order_by(DealerTierAssignment.id)
    )
    return [
        DealerTierAssignmentOut(id=a.id, dealer_phone=a.dealer_phone, tier_id=a.tier_id)
        for a in rows
    ]


@router.post("/tenants/me/dealer-tier-assignments", response_model=DealerTierAssignmentOut, status_code=201)
def create_dealer_tier_assignment(
    payload: DealerTierAssignmentCreate,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> DealerTierAssignmentOut:
    ensure_seller_active(db, ctx)
    require_idempotency(db, idempotency_key, "POST /tenants/me/dealer-tier-assignments", ctx.tenant_id)
    # RLS scopes the tier lookup to this supplier's own tiers; another
    # supplier's tier id is simply not visible here.
    tier = db.get(DealerTier, payload.tier_id)
    if tier is None or tier.tenant_id != ctx.tenant_id:
        raise HTTPException(status_code=404, detail="tier not found")
    assignment = DealerTierAssignment(
        tenant_id=ctx.tenant_id, dealer_phone=payload.dealer_phone, tier_id=tier.id, created_at=utcnow()
    )
    db.add(assignment)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="dealer already assigned a tier") from None
    return DealerTierAssignmentOut(
        id=assignment.id, dealer_phone=assignment.dealer_phone, tier_id=tier.id
    )


@router.get("/tenants/me/users", response_model=list[UserOut])
def list_tenant_users(
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> list[UserOut]:
    rows = db.scalars(select(User).where(User.tenant_id == ctx.tenant_id).order_by(User.id))
    return [_model_to_user_out(u) for u in rows]


@router.post("/tenants/me/users", response_model=UserOut, status_code=201)
def create_staff_user(
    payload: StaffCreate,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> UserOut:
    """Add a staff login under the owner's tenant, capped by the SaaS plan
    (suppliers only — wholesalers are free forever)."""
    require_idempotency(db, idempotency_key, "POST /tenants/me/users", ctx.tenant_id)
    subscriptions.enforce_user_cap(db, ctx)
    user = User(
        tenant_id=ctx.tenant_id,
        phone=payload.phone,
        full_name=payload.full_name.strip(),
        role="staff",
        created_at=utcnow(),
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="phone already registered") from None
    return _model_to_user_out(user)


@router.get("/suppliers")
def list_suppliers(
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> list[dict]:
    """Public supplier directory (id + name only) for the buyer catalogue
    picker — catalog browsing is the point; nothing private is exposed."""
    return [
        {"id": r[0], "name": r[1]}
        for r in db.execute(text("SELECT id, name FROM supplier_directory()")).fetchall()
    ]


@router.get("/platform/tenants")
def list_tenants(
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_platform_admin),
) -> list[dict]:
    """Admin directory: id + name + status so the admin console can pick a
    tenant without guessing ids. Subscription state stays on its own endpoint."""
    tenants = db.scalars(select(Tenant).order_by(Tenant.id)).all()
    return [
        {"id": t.id, "kind": t.kind, "name": t.name,
         "kyc_status": t.kyc_status, "pan": t.pan}
        for t in tenants
    ]


@router.post("/platform/tenants", response_model=TenantOut, status_code=201)
def create_tenant(
    payload: TenantCreate,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_platform_admin),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> TenantOut:
    require_idempotency(db, idempotency_key, "POST /platform/tenants", ctx.tenant_id)
    tenant = Tenant(
        kind=payload.kind,
        name=payload.name.strip(),
        pan=payload.pan,
        vat_registered=payload.vat_registered,
        kyc_status="pending",
        monthly_price_paisa=payload.price_paisa,  # BIGINT paisa
        can_buy=(payload.kind == "wholesaler"),
        can_sell=(payload.kind == "supplier"),
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(tenant)
    try:
        db.flush()  # tenant INSERT: PAN uniqueness is enforced here too
        owner = User(
            tenant_id=tenant.id,
            phone=payload.owner_phone,
            full_name=payload.owner_name.strip(),
            role="owner",
            created_at=utcnow(),
        )
        db.add(owner)
        # Suppliers start on the 90-day pilot (free); admins upgrade later.
        subscriptions.ensure_pilot_row(db, tenant)
        db.commit()
    except IntegrityError as e:
        db.rollback()
        diag = getattr(getattr(e, "orig", None), "diag", None)
        if diag is not None and getattr(diag, "constraint_name", None) == "uq_tenants_pan":
            raise HTTPException(status_code=409, detail="PAN already registered") from None
        raise HTTPException(status_code=409, detail="owner phone already registered") from None
    return TenantOut.of(tenant)


@router.post("/platform/tenants/{tenant_id}/kyc/verify", response_model=TenantOut)
def kyc_verify(
    tenant_id: int,
    payload: KycVerify,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_platform_admin),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> TenantOut:
    require_idempotency(
        db, idempotency_key, f"POST /platform/tenants/{tenant_id}/kyc/verify", ctx.tenant_id
    )
    tenant = db.get(Tenant, tenant_id)  # admin GUC sees all tenants
    if tenant is None:
        raise HTTPException(status_code=404, detail="tenant not found")
    # Read the contract BEFORE mutating the tenant — the pending PAN update
    # autoflushes on the next query, and after commit the transaction-local
    # admin GUC is cleared and RLS would hide tenant rows.
    contract = db.scalar(select(SellerContract).where(SellerContract.tenant_id == tenant.id))
    if payload.pan is not None:
        tenant.pan = payload.pan
    if payload.vat_registered is not None:
        tenant.vat_registered = payload.vat_registered
    tenant.kyc_status = "verified"
    tenant.kyc_verified_at = utcnow()
    tenant.kyc_verified_by_user_id = ctx.user_id
    tenant.updated_at = utcnow()
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        # the only unique a KYC update can hit is the partial pan index
        raise HTTPException(status_code=409, detail="PAN already registered") from None
    return TenantOut.of(
        tenant,
        contract_accepted=contract is not None,
        contract_accepted_at=contract.accepted_at if contract else None,
    )

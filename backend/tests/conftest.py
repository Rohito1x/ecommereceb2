"""Test bootstrap.

The suite runs against a real PostgreSQL 16 (docker container `nepal_b2b_db`)
and the app connects as the NON-SUPERUSER role `himagiri_app`, so every API
test exercises RLS end-to-end (AGENTS.md §3.4). Migrations run as the owner
role (`b2b_user`); the app never does.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

BACKEND = Path(__file__).resolve().parents[1]
TEST_DB = "himagiri_test"
APP_ROLE = "himagiri_app"
APP_PASSWORD = "himagiri_app"
PLATFORM_ADMIN_PHONE = "9800000001"
# Write-once object store root for this session; cleared per test by `reset`
# so content-addressed keys never leak between tests (tenant ids restart).
STORAGE_ROOT = tempfile.mkdtemp(prefix="himagiri_objstore_test_")
os.environ["HIMAGIRI_STORAGE_BACKEND"] = "local"
os.environ["HIMAGIRI_STORAGE_LOCAL_ROOT"] = STORAGE_ROOT
# Reference data / migration bookkeeping that must survive a reset
RESET_EXEMPT = ("bs_ad_months", "alembic_version", "zones", "category_compat", "trade_hubs", "market_categories")

OWNER_BASE = os.environ.get(
    "HIMAGIRI_TEST_OWNER", "postgresql+psycopg://b2b_user:user@127.0.0.1:5432"
)

# Must be set before any `app` import: the engine binds at import time.
os.environ["HIMAGIRI_DB_OWNER_URL"] = f"{OWNER_BASE}/{TEST_DB}"
os.environ["HIMAGIRI_DATABASE_URL"] = f"postgresql+psycopg://{APP_ROLE}:{APP_PASSWORD}@127.0.0.1:5432/{TEST_DB}"


def _owner_engine(dbname: str = "postgres"):
    return create_engine(f"{OWNER_BASE}/{dbname}", isolation_level="AUTOCOMMIT")


@pytest.fixture(scope="session", autouse=True)
def _database():
    eng = _owner_engine()
    with eng.connect() as c:
        c.execute(
            text(
                f"""DO $$ BEGIN
                  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
                    CREATE ROLE {APP_ROLE} LOGIN PASSWORD '{APP_PASSWORD}';
                  ELSE
                    ALTER ROLE {APP_ROLE} LOGIN PASSWORD '{APP_PASSWORD}';
                  END IF;
                END $$;"""
            )
        )
        c.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = :d AND pid <> pg_backend_pid()"
            ),
            {"d": TEST_DB},
        )
        c.execute(text(f"DROP DATABASE IF EXISTS {TEST_DB}"))
        c.execute(text(f"CREATE DATABASE {TEST_DB}"))
        c.execute(text(f"GRANT CONNECT ON DATABASE {TEST_DB} TO {APP_ROLE}"))
    eng.dispose()
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND,
        check=True,
        env=os.environ.copy(),
    )
    yield


@pytest.fixture(autouse=True)
def reset():
    """Fresh world per test: truncate every public table that exists at
    runtime (new migrations add tables without touching this list), keep the
    seeded BS calendar + zone/compat reference data + alembic bookkeeping,
    re-seed the one platform admin, and empty the write-once object store.
    Owner = superuser (bypasses RLS)."""
    shutil.rmtree(STORAGE_ROOT, ignore_errors=True)
    os.makedirs(STORAGE_ROOT, exist_ok=True)
    eng = _owner_engine(TEST_DB)
    with eng.connect() as c:
        tables = [
            r[0]
            for r in c.execute(
                text(
                    "SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
                    "AND tablename <> ALL(:exempt) ORDER BY tablename"
                ),
                {"exempt": list(RESET_EXEMPT)},
            )
        ]
        c.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))
        c.execute(
            text(
                "INSERT INTO users (tenant_id, phone, full_name, role, created_at) "
                "VALUES (NULL, :p, 'Himagiri Ops', 'platform_admin', now())"
            ),
            {"p": PLATFORM_ADMIN_PHONE},
        )
    eng.dispose()


@pytest.fixture()
def client(reset):
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as c:
        yield c


@pytest.fixture()
def fixed_otp(monkeypatch):
    monkeypatch.setattr("app.modules.identity.auth.generate_otp", lambda: "123456")


@pytest.fixture()
def login(client, fixed_otp):
    def _login(phone: str) -> str:
        assert client.post("/auth/otp/request", json={"phone": phone}).status_code == 202
        r = client.post("/auth/otp/verify", json={"phone": phone, "code": "123456"})
        assert r.status_code == 200, r.text
        return r.json()["token"]

    return _login


@pytest.fixture()
def admin_headers(login):
    return {"Authorization": f"Bearer {login(PLATFORM_ADMIN_PHONE)}"}


@pytest.fixture()
def db_session(reset):
    from app.core.db import SessionLocal

    s = SessionLocal()
    yield s
    s.rollback()
    s.close()


@pytest.fixture()
def select_counter():
    """Counts SELECT statements on the shared engine — regression guard
    against N+1 query patterns."""
    from sqlalchemy import event

    from app.core.db import engine

    counter = {"n": 0}

    def _cb(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            counter["n"] += 1

    event.listen(engine, "before_cursor_execute", _cb)
    yield counter
    event.remove(engine, "before_cursor_execute", _cb)


@pytest.fixture()
def owner_conn(reset):
    eng = _owner_engine(TEST_DB)
    with eng.connect() as c:
        yield c
    eng.dispose()


@pytest.fixture()
def app_conn_factory(reset):
    """Raw psycopg connections as the non-superuser app role — for RLS
    harness tests that must bypass the application entirely."""

    import psycopg

    def factory():
        return psycopg.connect(
            f"host=127.0.0.1 port=5432 dbname={TEST_DB} user={APP_ROLE} password={APP_PASSWORD}"
        )

    return factory


@pytest.fixture()
def supplier_factory(client, admin_headers, login):
    """Activated supplier (KYC verified + ECA contract signed) with tiers.
    _make(idx) → {id, owner, phone, tenant}."""

    def _make(idx: int, tiers=("gold",)) -> dict:
        phone = f"98410000{idx:02d}"
        r = client.post(
            "/platform/tenants",
            json={
                "kind": "supplier",
                "name": f"Supplier {idx}",
                "saas_tier": "starter",
                "owner_phone": phone,
                "owner_name": f"S{idx} Owner",
            },
            headers={**admin_headers, "Idempotency-Key": f"k-sup-{idx}"},
        )
        assert r.status_code == 201, r.text
        tenant = r.json()
        client.post(
            f"/platform/tenants/{tenant['id']}/kyc/verify",
            json={},
            headers={**admin_headers, "Idempotency-Key": f"k-kyc-{idx}"},
        )
        owner = {"Authorization": f"Bearer {login(phone)}"}
        assert client.post(
            "/tenants/me/contract/accept",
            headers={**owner, "Idempotency-Key": f"k-ctr-{idx}"},
        ).status_code == 200
        for t in tiers:
            assert client.post(
                "/tenants/me/dealer-tiers",
                json={"name": t},
                headers={**owner, "Idempotency-Key": f"k-tier-{idx}-{t}"},
            ).status_code == 201
        return {"id": tenant["id"], "owner": owner, "phone": phone, "tenant": tenant}

    return _make


@pytest.fixture()
def wholesaler_factory(client, admin_headers, login):
    def _make(idx: int) -> dict:
        phone = f"98420000{idx:02d}"
        r = client.post(
            "/platform/tenants",
            json={"kind": "wholesaler", "name": f"Wholesaler {idx}", "owner_phone": phone},
            headers={**admin_headers, "Idempotency-Key": f"k-wh-{idx}"},
        )
        assert r.status_code == 201, r.text
        return {"id": r.json()["id"], "owner": {"Authorization": f"Bearer {login(phone)}"}, "phone": phone}

    return _make


@pytest.fixture()
def ledger_world(client, admin_headers, supplier_factory, wholesaler_factory, fixed_otp):
    """Supplier + buyer with PANs and a delivered, POD-verified load — the
    base for ledger, settlement and credit-packager tests."""
    sup = supplier_factory(1, tiers=("gold",))
    buyer = wholesaler_factory(1)
    for tid, pan, key in (
        (sup["id"], "987654321", "k-pan-s"),
        (buyer["id"], "111222333", "k-pan-b"),
    ):
        client.post(f"/platform/tenants/{tid}/kyc/verify", json={"pan": pan},
                    headers={**admin_headers, "Idempotency-Key": key})
    csv = ("sku,name,category,unit,units_per_base,tier,price_npr\n"
           "ROD-TMT,Jaggo TMT 12mm,steel,bundle,500,gold,145000\n")
    assert client.post(
        "/catalog/import?mode=commit", content=csv.encode(),
        headers={**sup["owner"], "Content-Type": "text/csv", "Idempotency-Key": "k-cat"},
    ).status_code == 200
    tiers = client.get("/tenants/me/dealer-tiers", headers=sup["owner"]).json()
    gold = next(t for t in tiers if t["name"] == "gold")
    assert client.post(
        "/tenants/me/dealer-tier-assignments",
        json={"dealer_phone": buyer["phone"], "tier_id": gold["id"]},
        headers={**sup["owner"], "Idempotency-Key": "k-asg"},
    ).status_code == 201

    def confirmed_order(key):
        r = client.post(
            "/orders",
            json={"supplier_tenant_id": sup["id"],
                  "lines": [{"product_id": 1, "unit": "bundle", "qty": "2"}]},
            headers={**buyer["owner"], "Idempotency-Key": key},
        )
        assert r.status_code == 201, r.text
        o = r.json()
        assert client.post(f"/orders/{o['id']}/confirm",
                          headers={**sup["owner"], "Idempotency-Key": key + "-c"}).status_code == 200
        return o

    def delivered_load(tag, n=1):
        """n confirmed orders → consignments → one delivered load (POD verified)."""
        pairs = []
        for i in range(n):
            o = confirmed_order(f"k-{tag}-o{i}")
            r = client.post(
                "/consignments",
                json={"order_id": o["id"], "zone_id": 2,
                      "delivery_address": "Shop 12, Teku",
                      "declared_weight_kg": "500", "freight_paisa": 50_000},
                headers={**sup["owner"], "Idempotency-Key": f"k-{tag}-c{i}"},
            )
            assert r.status_code == 201, r.text
            pairs.append((o, r.json()))
        ids = [c["id"] for _, c in pairs]
        r = client.post(
            "/loads",
            json={"consignment_ids": ids, "carrier_name": "Gopal Yatayat",
                  "carrier_phone": "9851000010", "carrier_cost_paisa": 2_830_000,
                  "vehicle_no": "BA 2 KHA 1234"},
            headers={**sup["owner"], "Idempotency-Key": f"k-{tag}-l"},
        )
        assert r.status_code == 201, r.text
        lid = r.json()["id"]
        assert client.post(
            f"/loads/{lid}/insurance",
            json={"certificate_number": "INS-2074-221", "declared_value_paisa": 5_000_000},
            headers={**sup["owner"], "Idempotency-Key": f"k-{tag}-i"},
        ).status_code == 200
        for cid in ids:
            assert client.post(f"/consignments/{cid}/vcts-ack",
                               json={"acknowledgement_number": f"VCTS-{cid}"},
                               headers={**sup["owner"], "Idempotency-Key": f"k-{tag}-v{cid}"}).status_code == 200
            assert client.post(f"/consignments/{cid}/freight/payment",
                               json={"method": "fonepay", "reference": f"FP-{cid}"},
                               headers={**sup["owner"], "Idempotency-Key": f"k-{tag}-p{cid}"}).status_code == 200
        assert client.post(f"/loads/{lid}/seal",
                           headers={**sup["owner"], "Idempotency-Key": f"k-{tag}-s"}).status_code == 200
        assert client.post(f"/loads/{lid}/depart",
                           headers={**sup["owner"], "Idempotency-Key": f"k-{tag}-d"}).status_code == 200
        assert client.post(f"/loads/{lid}/pod",
                           json={"received_by": "Ramesh", "photo_count": 1},
                           headers={**sup["owner"], "Idempotency-Key": f"k-{tag}-pod"}).status_code == 200
        png = b"\x89PNG\r\n\x1a\n" + b"0" * 64
        for cid in ids:
            assert client.post(f"/loads/{lid}/pod-photos", content=png,
                               headers={**sup["owner"], "Content-Type": "image/png",
                                        "X-Consignment-Id": str(cid),
                                        "Idempotency-Key": f"k-{tag}-ph{cid}"}).status_code == 200
            assert client.post(f"/consignments/{cid}/pod/request-otp",
                               headers={**sup["owner"], "Idempotency-Key": f"k-{tag}-otp{cid}"}).status_code == 200
            assert client.post(f"/consignments/{cid}/pod/verify", json={"code": "123456"},
                               headers={**sup["owner"], "Idempotency-Key": f"k-{tag}-vf{cid}"}).status_code == 200
        return lid, pairs

    return {"sup": sup, "buyer": buyer, "admin_headers": admin_headers,
            "confirmed_order": confirmed_order, "delivered_load": delivered_load}

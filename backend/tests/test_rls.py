"""RLS harness: raw connections as the NON-SUPERUSER role `himagiri_app`,
bypassing the application entirely (AGENTS.md §3.4)."""

import psycopg
import pytest
from sqlalchemy import text


def _seed_two_suppliers(owner_conn):
    owner_conn.execute(
        text(
            "INSERT INTO tenants (kind, name, monthly_price_paisa, kyc_status, created_at, updated_at) "
            "VALUES ('supplier','A',250000,'verified',now(),now()), "
            "       ('supplier','B',250000,'verified',now(),now())"
        )
    )
    owner_conn.execute(
        text(
            "INSERT INTO users (tenant_id, phone, full_name, role, created_at) "
            "VALUES (1,'9841000001','A owner','owner',now()), "
            "       (2,'9841000002','B owner','owner',now())"
        )
    )
    owner_conn.execute(
        text("INSERT INTO dealer_tiers (tenant_id, name, created_at) VALUES (1,'A-tier',now())")
    )
    owner_conn.execute(
        text(
            "INSERT INTO dealer_tier_assignments (tenant_id, dealer_phone, tier_id, created_at) "
            "VALUES (1,'9841000009',1,now())"
        )
    )


def _count(cur, table):
    cur.execute(f"SELECT count(*) FROM {table}")
    return cur.fetchone()[0]


def test_tenant_isolation_as_non_superuser(app_conn_factory, owner_conn):
    _seed_two_suppliers(owner_conn)

    with app_conn_factory() as a, a.cursor() as ca:
        ca.execute("SET app.current_tenant_id = '1'")
        assert _count(ca, "users") == 1  # tenant 1's owner only; admin row (NULL) hidden
        assert _count(ca, "dealer_tiers") == 1
        assert _count(ca, "dealer_tier_assignments") == 1

    with app_conn_factory() as b, b.cursor() as cb:
        cb.execute("SET app.current_tenant_id = '2'")
        assert _count(cb, "users") == 1
        assert _count(cb, "dealer_tiers") == 0  # A's tiers invisible to B
        assert _count(cb, "dealer_tier_assignments") == 0


def test_no_guc_means_no_rows(app_conn_factory, owner_conn):
    _seed_two_suppliers(owner_conn)
    with app_conn_factory() as c, c.cursor() as cur:
        assert _count(cur, "users") == 0
        assert _count(cur, "tenants") == 0


def test_cross_tenant_insert_blocked_by_rls(app_conn_factory, owner_conn):
    _seed_two_suppliers(owner_conn)
    with app_conn_factory() as a, a.cursor() as ca:
        ca.execute("SET app.current_tenant_id = '1'")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            ca.execute("INSERT INTO dealer_tiers (tenant_id, name) VALUES (2, 'sneaky')")


def test_admin_guc_sees_all_rows(app_conn_factory, owner_conn):
    _seed_two_suppliers(owner_conn)
    with app_conn_factory() as c, c.cursor() as cur:
        cur.execute("SET app.is_admin = 'on'")
        assert _count(cur, "users") == 3  # 2 owners + platform admin
        assert _count(cur, "tenants") == 2


def test_outbox_skip_locked_claim(app_conn_factory):
    with app_conn_factory() as c, c.cursor() as cur:
        cur.execute("INSERT INTO outbox_events (topic, payload) VALUES ('t1','{}'), ('t2','{}')")
        c.commit()

    c1 = app_conn_factory()
    c2 = app_conn_factory()
    try:
        cur1 = c1.cursor()
        cur1.execute(
            "SELECT id FROM outbox_events WHERE processed_at IS NULL "
            "ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED"
        )
        first = cur1.fetchone()[0]

        cur2 = c2.cursor()
        cur2.execute(
            "SELECT id FROM outbox_events WHERE processed_at IS NULL "
            "ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED"
        )
        second = cur2.fetchone()[0]

        # c1 holds row `first` in its open transaction; c2 must skip it, never block
        assert first != second
        assert {first, second} == {1, 2}
    finally:
        c1.rollback()
        c2.rollback()
        c1.close()
        c2.close()


def test_consignments_two_sided_rls(app_conn_factory, owner_conn):
    """Consignments: supplier tenant OR buyer tenant, nobody else."""
    owner_conn.execute(
        text(
            "INSERT INTO tenants (kind, name, monthly_price_paisa, kyc_status, created_at, updated_at) "
            "VALUES ('supplier','Sup',250000,'verified',now(),now()), "
            "       ('wholesaler','Buy',0,'pending',now(),now()), "
            "       ('wholesaler','Other',0,'pending',now(),now())"
        )
    )
    owner_conn.execute(
        text(
            "INSERT INTO orders (tenant_id, buyer_tenant_id, state, total_paisa, created_at, updated_at) "
            "VALUES (1, 2, 'confirmed', 100000, now(), now()), "
            "       (1, 2, 'confirmed', 50000, now(), now())"
        )
    )
    owner_conn.execute(
        text(
            "INSERT INTO consignments (tenant_id, buyer_tenant_id, order_id, zone_id, "
            "delivery_address, declared_weight_g, freight_paisa, freight_status, created_at) "
            "VALUES (1, 2, 1, 1, 'Shop 1', 1000, 50000, 'awaiting_payment', now())"
        )
    )
    with app_conn_factory() as sup, sup.cursor() as cur:
        cur.execute("SET app.current_tenant_id = '1'")
        cur.execute("SELECT count(*) FROM consignments")
        assert cur.fetchone()[0] == 1
    with app_conn_factory() as buyer, buyer.cursor() as cur:
        cur.execute("SET app.current_tenant_id = '2'")
        cur.execute("SELECT count(*) FROM consignments")
        assert cur.fetchone()[0] == 1
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            # a buyer may insert only rows naming ITSELF as buyer — a
            # consignment for a different buyer (3) violates the policy
            cur.execute(
                "INSERT INTO consignments (tenant_id, buyer_tenant_id, order_id, zone_id, "
                "delivery_address, declared_weight_g, freight_paisa, freight_status, created_at) "
                "VALUES (1, 3, 2, 1, 'x', 1, 1, 'awaiting_payment', now())"
            )
    with app_conn_factory() as other, other.cursor() as cur:
        cur.execute("SET app.current_tenant_id = '3'")
        cur.execute("SELECT count(*) FROM consignments")
        assert cur.fetchone()[0] == 0


def test_loads_supplier_only_rls(app_conn_factory, owner_conn):
    """Loads carry carrier cost and declared value — supplier tenant only."""
    owner_conn.execute(
        text(
            "INSERT INTO tenants (kind, name, monthly_price_paisa, kyc_status, created_at, updated_at) "
            "VALUES ('supplier','Sup',250000,'verified',now(),now()), "
            "       ('wholesaler','Buy',0,'pending',now(),now())"
        )
    )
    owner_conn.execute(
        text(
            "INSERT INTO loads (tenant_id, state, carrier_name, carrier_phone, "
            "carrier_cost_paisa, capacity_kg, mini_truck_split, created_at) "
            "VALUES (1, 'assembled', 'Gopal Yatayat', '9851000001', 2830000, 10000, false, now())"
        )
    )
    with app_conn_factory() as sup, sup.cursor() as cur:
        cur.execute("SET app.current_tenant_id = '1'")
        cur.execute("SELECT count(*) FROM loads")
        assert cur.fetchone()[0] == 1
    with app_conn_factory() as buyer, buyer.cursor() as cur:
        cur.execute("SET app.current_tenant_id = '2'")
        cur.execute("SELECT count(*) FROM loads")
        assert cur.fetchone()[0] == 0
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            cur.execute(
                "INSERT INTO loads (tenant_id, state, carrier_name, carrier_phone, "
                "carrier_cost_paisa, capacity_kg, mini_truck_split, created_at) "
                "VALUES (1, 'assembled', 'x', 'y', 1, 10000, false, now())"
            )


def test_orders_two_sided_rls(app_conn_factory, owner_conn):
    """Orders are visible to the supplier's tenant AND the buyer's tenant,
    to nobody else (AGENTS.md §3.4 + business model: supplier sees the order
    book, buyer sees their own orders, third parties see neither)."""
    owner_conn.execute(
        text(
            "INSERT INTO tenants (kind, name, monthly_price_paisa, kyc_status, created_at, updated_at) "
            "VALUES ('supplier','Sup',250000,'verified',now(),now()), "
            "       ('wholesaler','Buy',0,'pending',now(),now()), "
            "       ('wholesaler','Other',0,'pending',now(),now())"
        )
    )
    owner_conn.execute(
        text(
            "INSERT INTO products (tenant_id, sku, name, category, created_at) "
            "VALUES (1,'ROD-TMT','Rod','steel',now())"
        )
    )
    owner_conn.execute(
        text(
            "INSERT INTO orders (tenant_id, buyer_tenant_id, state, total_paisa, created_at, updated_at) "
            "VALUES (1, 2, 'draft', 100000, now(), now())"
        )
    )
    owner_conn.execute(
        text(
            "INSERT INTO order_lines (order_id, tenant_id, buyer_tenant_id, product_id, unit, "
            "qty_num, qty_den, price_paisa, line_total_paisa, created_at) "
            "VALUES (1, 1, 2, 1, 'bundle', 2, 1, 50000, 100000, now())"
        )
    )

    with app_conn_factory() as sup, sup.cursor() as cur:
        cur.execute("SET app.current_tenant_id = '1'")  # supplier
        cur.execute("SELECT count(*) FROM orders")
        assert cur.fetchone()[0] == 1
        cur.execute("SELECT count(*) FROM order_lines")
        assert cur.fetchone()[0] == 1

    with app_conn_factory() as buyer, buyer.cursor() as cur:
        cur.execute("SET app.current_tenant_id = '2'")  # buyer
        cur.execute("SELECT count(*) FROM orders")
        assert cur.fetchone()[0] == 1

    with app_conn_factory() as other, other.cursor() as cur:
        cur.execute("SET app.current_tenant_id = '3'")  # third tenant
        cur.execute("SELECT count(*) FROM orders")
        assert cur.fetchone()[0] == 0
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            cur.execute(
                "INSERT INTO orders (tenant_id, buyer_tenant_id, state, total_paisa, "
                "created_at, updated_at) VALUES (1, 2, 'draft', 1, now(), now())"
            )


def test_documents_two_sided_rls(app_conn_factory, owner_conn):
    """Documents (bilties, POD photos, contracts) follow consignment scope:
    supplier tenant OR buyer tenant; a third party sees nothing. Contract
    rows (buyer NULL) stay supplier-only."""
    owner_conn.execute(
        text(
            "INSERT INTO tenants (kind, name, monthly_price_paisa, kyc_status, created_at, updated_at) "
            "VALUES ('supplier','Sup',250000,'verified',now(),now()), "
            "       ('wholesaler','Buy',0,'pending',now(),now()), "
            "       ('wholesaler','Other',0,'pending',now(),now())"
        )
    )
    owner_conn.execute(
        text(
            "INSERT INTO documents (tenant_id, buyer_tenant_id, consignment_id, doc_type, "
            "storage_key, sha256, size_bytes, mime_type, seq, prev_hash, doc_hash, created_at) "
            "VALUES (1, 2, NULL, 'bilty', 'k1', 'a', 10, 'application/pdf', 1, "
            "'0000000000000000000000000000000000000000000000000000000000000000', 'h1', now()), "
            "       (1, NULL, NULL, 'seller_contract', 'k2', 'b', 20, 'application/pdf', 1, "
            "'0000000000000000000000000000000000000000000000000000000000000000', 'h2', now())"
        )
    )
    with app_conn_factory() as sup, sup.cursor() as cur:
        cur.execute("SET app.current_tenant_id = '1'")  # supplier sees both rows
        cur.execute("SELECT count(*) FROM documents")
        assert cur.fetchone()[0] == 2
    with app_conn_factory() as buyer, buyer.cursor() as cur:
        cur.execute("SET app.current_tenant_id = '2'")  # buyer sees the bilty only
        cur.execute("SELECT count(*), max(doc_type) FROM documents")
        n, doc_type = cur.fetchone()
        assert n == 1 and doc_type == "bilty"
    with app_conn_factory() as other, other.cursor() as cur:
        cur.execute("SET app.current_tenant_id = '3'")
        cur.execute("SELECT count(*) FROM documents")
        assert cur.fetchone()[0] == 0


def test_order_drafts_are_buyer_owned(app_conn_factory, owner_conn):
    """WhatsApp order-book drafts belong to the sender's buyer tenant only —
    a supplier and any other buyer see nothing."""
    owner_conn.execute(
        text(
            "INSERT INTO tenants (kind, name, monthly_price_paisa, kyc_status, created_at, updated_at) "
            "VALUES ('wholesaler','Buy1',0,'pending',now(),now()), "
            "       ('wholesaler','Buy2',0,'pending',now(),now()), "
            "       ('supplier','Sup',250000,'verified',now(),now())"
        )
    )
    owner_conn.execute(
        text(
            "INSERT INTO order_drafts (tenant_id, source_message_id, caption, photo_key, "
            "photo_sha256, created_at) "
            "VALUES (1, 'wamid.1', 'c', 'k1', 'h1', now())"
        )
    )
    with app_conn_factory() as buyer, buyer.cursor() as cur:
        cur.execute("SET app.current_tenant_id = '1'")
        cur.execute("SELECT count(*) FROM order_drafts")
        assert cur.fetchone()[0] == 1
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            cur.execute(
                "INSERT INTO order_drafts (tenant_id, source_message_id, photo_key, "
                "photo_sha256, created_at) VALUES (2, 'x', 'k2', 'h2', now())"
            )
    with app_conn_factory() as other, other.cursor() as cur:
        cur.execute("SET app.current_tenant_id = '2'")
        cur.execute("SELECT count(*) FROM order_drafts")
        assert cur.fetchone()[0] == 0
        cur.execute("SET app.current_tenant_id = '3'")  # supplier
        cur.execute("SELECT count(*) FROM order_drafts")
        assert cur.fetchone()[0] == 0


def test_site_ledgers_are_supplier_blind(app_conn_factory, owner_conn):
    """THE wholesaler-privacy invariant (AGENTS.md §3.4): a wholesaler's
    contractor site ledger is invisible to anchor suppliers, always."""
    owner_conn.execute(
        text(
            "INSERT INTO tenants (kind, name, monthly_price_paisa, kyc_status, created_at, updated_at) "
            "VALUES ('wholesaler','Buy',0,'pending',now(),now()), "
            "       ('supplier','Sup',250000,'verified',now(),now())"
        )
    )
    owner_conn.execute(
        text(
            "INSERT INTO site_ledgers (tenant_id, name, contractor_name, contractor_phone, "
            "address, created_at) VALUES (1, 'Site A', 'Ram Bahadur', '9801000011', 'Bhaisepati', now())"
        )
    )
    with app_conn_factory() as buyer, buyer.cursor() as cur:
        cur.execute("SET app.current_tenant_id = '1'")  # the wholesaler
        cur.execute("SELECT count(*) FROM site_ledgers")
        assert cur.fetchone()[0] == 1
    with app_conn_factory() as sup, sup.cursor() as cur:
        cur.execute("SET app.current_tenant_id = '2'")  # the anchor supplier
        cur.execute("SELECT count(*) FROM site_ledgers")
        assert cur.fetchone()[0] == 0
        cur.execute("SELECT count(*) FROM site_ledger_lines")
        assert cur.fetchone()[0] == 0
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            cur.execute(
                "INSERT INTO site_ledgers (tenant_id, name, contractor_name, "
                "contractor_phone, address, created_at) "
                "VALUES (1, 'sneaky', 'x', 'y', 'z', now())"
            )


def test_journal_lines_two_sided_and_consents_private(app_conn_factory, owner_conn):
    owner_conn.execute(
        text(
            "INSERT INTO tenants (kind, name, monthly_price_paisa, kyc_status, created_at, updated_at) "
            "VALUES ('supplier','Sup',250000,'verified',now(),now()), "
            "       ('wholesaler','Buy',0,'pending',now(),now()), "
            "       ('wholesaler','Other',0,'pending',now(),now())"
        )
    )
    owner_conn.execute(
        text(
            "INSERT INTO journal_entries (tenant_id, entry_type, memo, entry_date, created_at) "
            "VALUES (1, 'udharo_sale', 'm', now(), now()) RETURNING id"
        )
    )
    owner_conn.execute(
        text(
            "INSERT INTO journal_lines (entry_id, tenant_id, buyer_tenant_id, account_code, "
            "amount, memo, entry_date, created_at) "
            "SELECT e.id, 1, v.buyer, v.account, v.amount, 'm', now(), now() "
            "FROM journal_entries e CROSS JOIN (VALUES (2, 1200, 1000), "
            "(NULL, 4000, -1000)) AS v(buyer, account, amount)"
        )
    )
    owner_conn.execute(
        text(
            "INSERT INTO bank_consents (tenant_id, bank_name, expires_at, created_at) "
            "VALUES (2, 'Some Bank', now() + interval '30 days', now())"
        )
    )
    with app_conn_factory() as buyer, buyer.cursor() as cur:
        cur.execute("SET app.current_tenant_id = '2'")
        cur.execute("SELECT count(*) FROM journal_lines")
        assert cur.fetchone()[0] == 1  # sees the line about them
        cur.execute("SELECT count(*) FROM journal_entries")
        assert cur.fetchone()[0] == 0  # never the supplier's books
        cur.execute("SELECT count(*) FROM bank_consents")
        assert cur.fetchone()[0] == 1  # own consent visible
    with app_conn_factory() as other, other.cursor() as cur:
        cur.execute("SET app.current_tenant_id = '3'")
        cur.execute("SELECT count(*) FROM journal_lines")
        assert cur.fetchone()[0] == 0
        cur.execute("SELECT count(*) FROM bank_consents")
        assert cur.fetchone()[0] == 0
    with app_conn_factory() as sup, sup.cursor() as cur:
        cur.execute("SET app.current_tenant_id = '1'")  # supplier
        cur.execute("SELECT count(*) FROM bank_consents")
        assert cur.fetchone()[0] == 0  # suppliers never see buyer consents


def test_subscriptions_are_own_row_and_admin_only_writes(app_conn_factory, owner_conn):
    """A supplier reads its own subscription only; only the platform admin can
    insert/update plans or payments (SaaS billing stays in admin hands)."""
    owner_conn.execute(
        text(
            "INSERT INTO tenants (kind, name, monthly_price_paisa, kyc_status, created_at, updated_at) "
            "VALUES ('supplier','A',250000,'verified',now(),now()), "
            "       ('supplier','B',250000,'verified',now(),now())"
        )
    )
    owner_conn.execute(
        text(
            "INSERT INTO tenant_subscriptions (tenant_id, plan, started_at, expires_at, "
            "created_at, updated_at) VALUES "
            "(1,'pilot',now(),now() + interval '90 days',now(),now()), "
            "(2,'growth',now(),now() + interval '30 days',now(),now())"
        )
    )
    with app_conn_factory() as a, a.cursor() as ca:
        ca.execute("SET app.current_tenant_id = '1'")
        ca.execute("SELECT plan FROM tenant_subscriptions")
        assert ca.fetchall() == [("pilot",)]  # B's growth plan is invisible
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            ca.execute(
                "INSERT INTO tenant_subscriptions (tenant_id, plan, started_at, expires_at) "
                "VALUES (1, 'multi_branch', now(), now())"
            )
        a.rollback()  # clear the failed transaction (and the SET GUC)
        ca.execute("SET app.current_tenant_id = '1'")
        ca.execute("UPDATE tenant_subscriptions SET plan = 'growth'")
        assert ca.rowcount == 0  # update policy only exposes rows to the admin
        a.rollback()
        ca.execute("SET app.current_tenant_id = '1'")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            ca.execute(
                "INSERT INTO subscription_payments (tenant_id, plan, amount_paisa, method, "
                "bank_ref, period_start, period_end, recorded_by_user_id, created_at) "
                "VALUES (1,'growth',500000,'fonepay','X',now(),now(),1,now())"
            )

    with app_conn_factory() as admin, admin.cursor() as cur:
        cur.execute("SET app.is_admin = 'on'")
        cur.execute("SELECT count(*) FROM tenant_subscriptions")
        assert cur.fetchone()[0] == 2
        cur.execute(
            "UPDATE tenant_subscriptions SET plan = 'multi_branch' WHERE tenant_id = 2"
        )
        assert cur.rowcount == 1

    with app_conn_factory() as anon, anon.cursor() as cur:
        cur.execute("SELECT count(*) FROM tenant_subscriptions")
        assert cur.fetchone()[0] == 0  # no GUC, no rows


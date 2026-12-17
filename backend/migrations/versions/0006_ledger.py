"""Udharo Ledger & Exports: double-entry journals (zero-sum by trigger),
carrier settlements, wholesaler-only contractor site ledgers, bank consents.

Revision ID: 0006_ledger
Revises: 0005_compliance
Create Date: 2026-12-14

- agency (2300 Freight clearing) and principal (5000 Carrier cost) accounts
  live in one chart but never mix in a journal's purpose.
- SUM(amount)=0 per journal entry enforced by a DEFERRABLE constraint trigger
  — checked at commit, impossible to bypass even with raw SQL.
- Immutability at the privilege level: the app role gets SELECT+INSERT only
  on journal_entries/journal_lines (no UPDATE/DELETE). Corrections go through
  reversing entries.
- site_ledgers/site_ledger_lines/bank_consents are wholesaler-owned: anchor
  suppliers have no path to them (RLS).
"""

import sqlalchemy as sa
from alembic import op

revision = "0006_ledger"
down_revision = "0005_compliance"
branch_labels = None
depends_on = None

ENTRY_TYPES = "('udharo_sale','receipt','freight_accrual','carrier_cost','carrier_payout','reversal')"
ACCOUNTS = "(1100,1200,2100,2300,4000,5000)"
RAILS = "('principal','bank_tripartite_escrow','nrb_psp')"


def _cond(col: str) -> str:
    return f"{col} = NULLIF(current_setting('app.current_tenant_id', true), '')::bigint"


def _admin() -> str:
    return "current_setting('app.is_admin', true) = 'on'"


def _rls(table: str, cond: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON {table} USING ({cond}) WITH CHECK ({cond})")


def upgrade() -> None:
    op.create_table(
        "journal_entries",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),  # supplier books
        sa.Column("entry_type", sa.String(20), nullable=False),
        sa.Column("memo", sa.String(200), nullable=False, server_default=sa.text("''")),
        sa.Column("external_invoice_no", sa.String(30), nullable=True),  # Tally/BUSY invoice link
        sa.Column("ref_type", sa.String(20), nullable=True),
        sa.Column("ref_id", sa.BigInteger(), nullable=True),
        sa.Column("entry_date", sa.DateTime(timezone=True), nullable=False),  # business date, UTC
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(f"entry_type IN {ENTRY_TYPES}", name="ck_journal_entries_type"),
    )
    op.create_index("ix_journal_entries_tenant", "journal_entries", ["tenant_id"])

    op.create_table(
        "journal_lines",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("entry_id", sa.BigInteger(), sa.ForeignKey("journal_entries.id"), nullable=False),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("buyer_tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=True),
        sa.Column("account_code", sa.Integer(), nullable=False),
        # Money: BIGINT paisa, signed (debit positive, credit negative)
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("memo", sa.String(200), nullable=False, server_default=sa.text("''")),
        sa.Column("external_invoice_no", sa.String(30), nullable=True),
        sa.Column("ref_type", sa.String(20), nullable=True),
        sa.Column("ref_id", sa.BigInteger(), nullable=True),
        sa.Column("entry_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(f"account_code IN {ACCOUNTS}", name="ck_journal_lines_account"),
        sa.CheckConstraint("amount <> 0", name="ck_journal_lines_nonzero"),
    )
    op.create_index("ix_journal_lines_tenant", "journal_lines", ["tenant_id"])
    op.create_index("ix_journal_lines_buyer", "journal_lines", ["buyer_tenant_id"])
    op.create_index("ix_journal_lines_ref", "journal_lines", ["ref_type", "ref_id"])

    # SUM(amount)=0 per entry, checked at COMMIT: no unbalanced journal can
    # ever be committed, from any code path.
    op.execute(
        """
        CREATE FUNCTION assert_entry_balanced() RETURNS trigger AS $$
        DECLARE s bigint;
        BEGIN
          SELECT coalesce(sum(amount), 0) INTO s FROM journal_lines
           WHERE entry_id = NEW.entry_id;
          IF s <> 0 THEN
            RAISE EXCEPTION 'journal entry % is not balanced (sum=%), AGENTS.md 3.3',
              NEW.entry_id, s;
          END IF;
          RETURN NULL;
        END $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        "CREATE CONSTRAINT TRIGGER trg_entry_balanced "
        "AFTER INSERT ON journal_lines "
        "DEFERRABLE INITIALLY DEFERRED "
        "FOR EACH ROW EXECUTE FUNCTION assert_entry_balanced()"
    )

    op.create_table(
        "carrier_settlements",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("load_id", sa.BigInteger(), sa.ForeignKey("loads.id"), nullable=False, unique=True),
        # Money: BIGINT paisa — the carrier's negotiated cost, never a payout we execute
        sa.Column("amount_paisa", sa.BigInteger(), nullable=False),
        sa.Column("rail", sa.String(24), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default=sa.text("'pending_bank_payout'")),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),  # delivered_at + 48h
        sa.Column("bank_ref", sa.String(100), nullable=True),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(f"rail IN {RAILS}", name="ck_settlements_rail"),
        sa.CheckConstraint(
            "status IN ('pending_bank_payout','settled')", name="ck_settlements_status"
        ),
        sa.CheckConstraint("amount_paisa >= 0", name="ck_settlements_nonneg"),
    )
    op.create_index("ix_settlements_tenant", "carrier_settlements", ["tenant_id"])

    op.create_table(
        "site_ledgers",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),  # wholesaler
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("contractor_name", sa.String(100), nullable=False),
        sa.Column("contractor_phone", sa.String(15), nullable=False),
        sa.Column("address", sa.String(300), nullable=False, server_default=sa.text("''")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("length(name) > 0", name="ck_site_ledgers_name"),
    )
    op.create_table(
        "site_ledger_lines",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("site_ledger_id", sa.BigInteger(), sa.ForeignKey("site_ledgers.id"), nullable=False),
        sa.Column("memo", sa.String(200), nullable=False),
        # signed: goods given on udharo positive, payments negative
        sa.Column("amount_paisa", sa.BigInteger(), nullable=False),
        sa.Column("entry_date", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("amount_paisa <> 0", name="ck_site_lines_nonzero"),
    )
    op.create_index("ix_site_lines_site", "site_ledger_lines", ["site_ledger_id"])

    op.create_table(
        "bank_consents",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),  # borrower
        sa.Column("bank_name", sa.String(100), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("length(bank_name) > 0", name="ck_consents_bank"),
    )
    op.create_index("ix_consents_tenant", "bank_consents", ["tenant_id"])

    # ---- RLS ----
    _rls("journal_entries", f"{_cond('tenant_id')} OR {_admin()}")
    _rls("journal_lines", f"{_cond('tenant_id')} OR {_cond('buyer_tenant_id')} OR {_admin()}")
    _rls("carrier_settlements", f"{_cond('tenant_id')} OR {_admin()}")
    _rls("site_ledgers", f"{_cond('tenant_id')} OR {_admin()}")
    _rls("site_ledger_lines", f"{_cond('tenant_id')} OR {_admin()}")
    _rls("bank_consents", f"{_cond('tenant_id')} OR {_admin()}")

    # ---- privileges: journals are INSERT-only (immutable once posted) ----
    op.execute(
        "GRANT SELECT, INSERT ON TABLE journal_entries, journal_lines TO himagiri_app"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE carrier_settlements, "
        "site_ledgers, site_ledger_lines, bank_consents TO himagiri_app"
    )
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO himagiri_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS assert_entry_balanced()")
    for table in (
        "journal_lines", "journal_entries", "carrier_settlements",
        "site_ledger_lines", "site_ledgers", "bank_consents",
    ):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")

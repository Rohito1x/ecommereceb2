"""Alembic environment. Migrations run as the DB owner (superuser) via
HIMAGIRI_DB_OWNER_URL; the application itself always connects as the
non-superuser role so RLS is in effect."""

import os

from alembic import context
from sqlalchemy import create_engine

from app.models import Base
from app.modules.catalog_orders import models as catalog_models  # noqa: F401 — registers tables
from app.modules.compliance import models as compliance_models  # noqa: F401 — registers tables
from app.modules.identity import models as identity_models  # noqa: F401 — registers tables
from app.modules.ledger import models as ledger_models  # noqa: F401 — registers tables
from app.modules.marketplace import models as marketplace_models  # noqa: F401 — registers tables
from app.modules.pooling import models as pooling_models  # noqa: F401 — registers tables
from app.modules.subscriptions import models as subscription_models  # noqa: F401 — registers tables
from app.modules.whatsapp import models as whatsapp_models  # noqa: F401 — registers tables

config = context.config
target_metadata = Base.metadata


def _url() -> str:
    if os.environ.get("HIMAGIRI_DB_OWNER_URL"):
        return os.environ["HIMAGIRI_DB_OWNER_URL"]
    return config.get_main_option("sqlalchemy.url")


def run_migrations_offline() -> None:
    context.configure(url=_url(), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(_url())
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

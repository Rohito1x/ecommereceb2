from collections.abc import Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.rollback()  # also clears transaction-local tenant GUCs
        db.close()


def set_tenant_guc(db: Session, tenant_id: int) -> None:
    # Transaction-local: cleared at commit/rollback, never leaks across pooled conns.
    db.execute(
        text("SELECT set_config('app.current_tenant_id', :v, true)"),
        {"v": str(tenant_id)},
    )


def set_admin_guc(db: Session) -> None:
    db.execute(text("SELECT set_config('app.is_admin', 'on', true)"))

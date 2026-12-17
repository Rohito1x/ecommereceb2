from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.core.config import settings, validate_startup_settings
from app.core.db import engine
from app.modules.catalog_orders.routes import router as catalog_orders_router
from app.modules.compliance.routes import router as compliance_router
from app.modules.identity.routes import router as identity_router
from app.modules.ledger.routes import router as ledger_router
from app.modules.marketplace.routes import router as marketplace_router
from app.modules.payments.routes import router as payments_router
from app.modules.pooling.routes import router as pooling_router
from app.modules.subscriptions.routes import router as subscriptions_router
from app.modules.whatsapp.routes import router as whatsapp_router


def create_app() -> FastAPI:
    validate_startup_settings()
    app = FastAPI(title="Himagiri", version="0.1.0")
    # CORS for the local PWA origin (no cookies — bearer tokens)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key",
                       "X-Consignment-Id", "X-Hub-Signature-256"],
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return resp

    app.include_router(identity_router)
    app.include_router(catalog_orders_router)
    app.include_router(pooling_router)
    app.include_router(compliance_router)
    app.include_router(ledger_router)
    app.include_router(subscriptions_router)
    app.include_router(whatsapp_router)
    app.include_router(marketplace_router)
    app.include_router(payments_router)

    @app.get("/")
    def root() -> dict[str, str]:
        """Service home metadata for platform probes and root browser hits."""
        return {
            "service": "Himagiri API",
            "status": "ok",
            "health": "/health",
            "home": "/market/home",
        }

    @app.get("/health")
    def health() -> dict:
        """Liveness + DB reachability (Caddy/Docker composability later)."""
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception:  # noqa: BLE001 — any DB failure is "not healthy"
            return JSONResponse(status_code=503, content={"status": "error", "db": "error"})
        return {"status": "ok", "db": "ok"}

    return app


app = create_app()

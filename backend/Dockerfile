# syntax=docker/dockerfile:1
#
# Himagiri backend image: FastAPI + the Postgres-only outbox worker share it.
# Multi-stage: dependencies are resolved by uv from the lock file in `builder`,
# and the runtime image carries only the venv + source as a non-root user.
# The Noto Sans / Noto Sans Devanagari TTFs used by fpdf2 bilty rendering live
# in app/modules/compliance/fonts, so they ship inside the image.

# ---------- build: locked dependency install ----------
FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim AS builder
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app

# Layer 1: dependencies only (invalidated by pyproject/uv.lock, not by source)
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# Layer 2: the application itself
COPY . .
RUN uv sync --frozen --no-dev

# ---------- runtime: slim, non-root ----------
FROM python:3.13-slim-bookworm AS runtime
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app \
    PATH="/app/.venv/bin:$PATH"

RUN groupadd --system himagiri \
 && useradd --system --gid himagiri --home-dir /app --shell /usr/sbin/nologin himagiri

WORKDIR /app
COPY --from=builder --chown=himagiri:himagiri /app /app

USER himagiri
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

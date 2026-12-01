# syntax=docker/dockerfile:1
# Ana CRM imajı: crm-api, crm-outbox-relay, crm-scheduler, crm-consumer ve crm-migrate
# aynı imajı farklı komutlarla kullanır. Build bağlamı repo köküdür (uv workspace).

FROM python:3.12-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app

# Önce yalnızca bağımlılıklar: kaynak kod değişince bu katman önbellekte kalır.
COPY pyproject.toml uv.lock ./
COPY libs/crm_common/pyproject.toml libs/crm_common/pyproject.toml
COPY libs/crm_messaging/pyproject.toml libs/crm_messaging/pyproject.toml
COPY backend/pyproject.toml backend/pyproject.toml
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package crm --no-install-workspace

COPY libs libs
COPY backend backend
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package crm --no-editable

FROM python:3.12-slim
RUN useradd --create-home --uid 10001 app
COPY --from=builder --chown=app:app /app/.venv /app/.venv
COPY --chown=app:app backend/alembic.ini /app/backend/alembic.ini
COPY --chown=app:app backend/migrations /app/backend/migrations
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1
WORKDIR /app/backend
USER app
EXPOSE 8000
CMD ["uvicorn", "crm.entrypoints.api:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]

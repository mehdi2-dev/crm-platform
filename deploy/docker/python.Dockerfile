# syntax=docker/dockerfile:1
# Workspace'teki tüm Python servisleri için ortak imaj. Build bağlamı repo köküdür.
#   PACKAGE: uv workspace paket adı (crm, notification-service, ...)
#   APP_DIR: servisin klasörü (alembic.ini ve migrations buradan kopyalanır)
#   SYSTEM_PACKAGES: çalışma imajına kurulacak apt paketleri (yalnızca PDF Service)

FROM python:3.12-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
ARG PACKAGE
WORKDIR /app

# Önce yalnızca bağımlılıklar: kaynak kod değişince bu katman önbellekte kalır.
# uv workspace'in tüm üyelerinin pyproject.toml'u gerekir.
COPY pyproject.toml uv.lock ./
COPY libs/crm_common/pyproject.toml libs/crm_common/pyproject.toml
COPY libs/crm_messaging/pyproject.toml libs/crm_messaging/pyproject.toml
COPY backend/pyproject.toml backend/pyproject.toml
COPY services/notification-service/pyproject.toml services/notification-service/pyproject.toml
COPY services/pdf-service/pyproject.toml services/pdf-service/pyproject.toml
COPY services/reporting-service/pyproject.toml services/reporting-service/pyproject.toml
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package ${PACKAGE} --no-install-workspace

COPY libs libs
COPY backend backend
COPY services services
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package ${PACKAGE} --no-editable

FROM python:3.12-slim
ARG APP_DIR
# Yalnızca istenen servise sistem paketi kurulur (ör. PDF Service: Pango + DejaVu fontları).
ARG SYSTEM_PACKAGES=""
RUN if [ -n "$SYSTEM_PACKAGES" ]; then \
      apt-get update && apt-get install -y --no-install-recommends $SYSTEM_PACKAGES \
      && rm -rf /var/lib/apt/lists/*; \
    fi
RUN useradd --create-home --uid 10001 app
COPY --from=builder --chown=app:app /app/.venv /app/.venv
COPY --chown=app:app ${APP_DIR}/alembic.ini /app/service/alembic.ini
COPY --chown=app:app ${APP_DIR}/migrations /app/service/migrations
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1
WORKDIR /app/service
USER app
EXPOSE 8000

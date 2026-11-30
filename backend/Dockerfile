# Multi-stage production Dockerfile for FinPilot AI FastAPI backend
FROM python:3.14-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.prod.txt .
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip \
    && /opt/venv/bin/pip install -r requirements.prod.txt


FROM python:3.14-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    ML_ARTIFACT_DIR="/app/.ml_cache"

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --gid 10001 appgroup \
    && useradd --uid 10001 --gid appgroup --shell /usr/sbin/nologin --create-home appuser

COPY --from=builder /opt/venv /opt/venv

COPY --chown=root:appgroup alembic.ini ./alembic.ini
COPY --chown=root:appgroup alembic ./alembic
COPY --chown=root:appgroup app ./app
COPY --chown=root:appgroup start.sh ./start.sh

RUN sed -i 's/\r$//' ./start.sh \
    && chmod 0755 ./start.sh \
    && mkdir -p /app/.ml_cache \
    && chown -R appuser:appgroup /app/.ml_cache \
    && chmod 0750 /app/.ml_cache

USER appuser

EXPOSE 8000

STOPSIGNAL SIGTERM

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os, urllib.request; port = os.environ.get('PORT', '8000'); urllib.request.urlopen(f'http://127.0.0.1:{port}/api/v1/health/ready', timeout=3)" || exit 1

CMD ["./start.sh"]

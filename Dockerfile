# syntax=docker/dockerfile:1
# BillScan API — imagen de producción.
#
# Decisiones (Fase 1):
# - Multi-stage: el toolchain de compilación NO llega a la imagen final.
# - Base fijada: python:3.13.18-slim-bookworm (3.13 = versión del proyecto;
#   3.13.18 es el último parche 3.13 publicado en Docker Hub a 2026-12-01).
# - Usuario no root SIN sudo (el Dockerfile anterior daba NOPASSWD:ALL).
# - Arranque directo con uvicorn, 1 worker. NO se usa run.py/entrypoint.sh
#   en producción: run.py traga la excepción fatal (sale con código 0 y
#   Docker no reinicia) y activa debugpy con DEBUG_MODE. Las migraciones las
#   corre el servicio `migrate` de deploy/docker-compose.yml.
# - Sin secretos: no hay ARG/ENV con claves, ni COPY de .env (ver .dockerignore).
# - HEALTHCHECK de liveness contra GET / (único endpoint sin auth que existe
#   hoy). NO es readiness de BD: el endpoint /health real es un cambio de
#   código propuesto, no aplicado (ver deploy/PROPOSED-CHANGES.md).
# - pip NO se actualiza a una versión sin fijar: se usa el pip incluido en
#   la imagen base, que es determinista para ese tag.
# - WeasyPrint está en requirements.txt pero ningún módulo de src/ ni api/
#   lo importa (verificado 2026-12-01); por eso no se instala libpango/cairo
#   en runtime. Si se usa en el futuro, habrá que añadir esas librerías.

FROM python:3.13.18-slim-bookworm AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /build

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        gcc \
        libpq-dev \
    && rm -rf /var/lib/apt/lists/*

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# ---------------------------------------------------------------------------
# Runtime: solo lo necesario para ejecutar.
# poppler-utils = binario `pdftotext`, requerido por csf-scraper-python
#   para leer CSF en PDF (src/infrastructure/adapters/billing_customer_info_extractor.py).
# libpq5 = cliente PostgreSQL en runtime (psycopg2-binary lo necesita).
# curl = depuración manual; el HEALTHCHECK de abajo usa solo la stdlib.
# ---------------------------------------------------------------------------
FROM python:3.13.18-slim-bookworm AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /code

RUN apt-get update && apt-get install -y --no-install-recommends \
        poppler-utils \
        libpq5 \
        curl \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && addgroup --system --gid 10001 app \
    && adduser --system --uid 10001 --ingroup app --disabled-password --gecos '' app \
    && mkdir -p /code /tmp \
    && chown app:app /code

COPY --from=builder /opt/venv /opt/venv
COPY --chown=app:app . .

USER app

EXPOSE 8000

# Liveness únicamente: GET / responde 200 aunque Postgres esté caído.
# Por eso el compose usa además `depends_on: postgres healthy` y el
# servicio `migrate`, y el deploy con --wait exige este healthcheck.
# start-period 60s: en 1 vCPU los imports (llama-index, etc.) son lentos.
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/', timeout=4)"

# Uvicorn es el PID 1 y recibe SIGTERM directamente: apagado ordenado
# (uvicorn cierra el servidor y el lifespan corre su shutdown).
# 1 worker: la cola es en memoria (BackgroundTasks / asyncio.create_task);
# con 2+ workers cada proceso tendría su propia cola invisible (Fase 1 §3).
# --proxy-headers: detrás de Caddy; solo se confía en IPs privadas (red Docker).
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", \
     "--workers", "1", \
     "--proxy-headers", "--forwarded-allow-ips", "10.0.0.0/8,172.16.0.0/12,192.168.0.0/16", \
     "--timeout-graceful-shutdown", "30", \
     "--log-level", "info"]

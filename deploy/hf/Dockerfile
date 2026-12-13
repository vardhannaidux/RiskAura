# Risk Aura, all in one container for a free Hugging Face Docker Space (2 vCPU, 16 GB, one public port).
# Kafka (KRaft), Redis, Postgres, the five services, a traffic generator and nginx on :7860.
# Data lives in /tmp and resets when the Space restarts; the simulator refills it within a minute.

# ---- dashboard (served from this container too; the Vercel copy points here) ----
FROM node:20-slim AS dashboard
WORKDIR /dash
COPY dashboard/package.json dashboard/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY dashboard/ ./
ARG VITE_MAPBOX_TOKEN=""
ENV VITE_API_URL=/api/gateway VITE_CASE_API_URL=/api/case VITE_MODEL_API_URL=/api/scoring \
    VITE_ATTACK_API_URL=/api/attack VITE_WS_URL=/ws VITE_MAPBOX_TOKEN=${VITE_MAPBOX_TOKEN}
RUN npx vite build --outDir /dash/dist

# ---- runtime ----
FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    KAFKA_VERSION=3.8.0 KAFKA_HOME=/opt/kafka
RUN apt-get update && apt-get install -y --no-install-recommends \
        openjdk-17-jre-headless redis-server postgresql nginx supervisor curl libgomp1 ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && curl -fsSL "https://archive.apache.org/dist/kafka/${KAFKA_VERSION}/kafka_2.13-${KAFKA_VERSION}.tgz" \
       | tar -xz -C /opt && mv /opt/kafka_2.13-${KAFKA_VERSION} ${KAFKA_HOME}

# Hugging Face runs the container as uid 1000
RUN useradd -m -u 1000 user
WORKDIR /app
COPY pyproject.toml ./
RUN mkdir -p services simulator ml && touch services/__init__.py simulator/__init__.py ml/__init__.py \
    && pip install --no-cache-dir --retries 10 --timeout 60 ".[services,serving]" && pip uninstall -y riskaura
COPY services ./services
COPY simulator ./simulator
COPY ml ./ml
COPY db/init ./db/init
COPY models ./models
COPY reports ./reports
COPY deploy/hf/traffic.py deploy/hf/entrypoint.sh deploy/hf/supervisord.conf deploy/hf/nginx.conf ./deploy/
COPY --from=dashboard /dash/dist ./dashboard-dist
RUN chmod +x deploy/entrypoint.sh && chown -R user:user /app

USER user
ENV HOME=/home/user PATH=/usr/lib/postgresql/15/bin:$PATH \
    KAFKA_BOOTSTRAP=localhost:9092 REDIS_URL=redis://localhost:6379/0 \
    POSTGRES_HOST=localhost POSTGRES_PORT=5432 POSTGRES_USER=riskaura POSTGRES_DB=riskaura \
    SCORING_URL=http://localhost:9002 MODEL_DIR=/app/models \
    EVAL_RESULTS_PATH=/app/reports/eval/results.json DRIFT_REPORT_PATH=/app/reports/drift/drift.json \
    SCORING_CONSUMER=1 CASE_CONSUMER=1 CASE_BACKEND=db USERS_BACKEND=dev WEB_CONCURRENCY=1 \
    TRAFFIC_TPS=3
EXPOSE 7860
CMD ["/app/deploy/entrypoint.sh"]

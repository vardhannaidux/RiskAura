# One image recipe for all FastAPI services: docker build --build-arg SERVICE=gateway
# SERVICE is declared after the dependency install so services with the same EXTRAS share that layer.
# Scoring builds with EXTRAS=services,serving to load the models in ./models (ml/export_models.py).
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
ARG EXTRAS=services
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml ./
RUN mkdir -p services simulator ml && touch services/__init__.py simulator/__init__.py ml/__init__.py \
    && pip install --no-cache-dir --retries 10 --timeout 60 ".[${EXTRAS}]" && pip uninstall -y riskaura
COPY services ./services
COPY simulator ./simulator
COPY ml ./ml
COPY alembic.ini ./
COPY db/migrations ./db/migrations
ARG SERVICE
ENV SERVICE=${SERVICE} PYTHONPATH=/app
EXPOSE 8000
CMD ["sh", "-c", "uvicorn services.${SERVICE}.main:app --host 0.0.0.0 --port 8000"]

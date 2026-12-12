# One image recipe for all five FastAPI services: docker build --build-arg SERVICE=gateway
# SERVICE is declared after the dependency install so all five images share that layer.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY pyproject.toml ./
RUN mkdir -p services simulator && touch services/__init__.py simulator/__init__.py \
    && pip install --no-cache-dir --retries 10 --timeout 60 ".[services]" && pip uninstall -y riskaura
COPY services ./services
COPY simulator ./simulator
ARG SERVICE
ENV SERVICE=${SERVICE}
EXPOSE 8000
CMD ["sh", "-c", "uvicorn services.${SERVICE}.main:app --host 0.0.0.0 --port 8000"]

# One image recipe for all five FastAPI services: docker build --build-arg SERVICE=gateway
FROM python:3.12-slim
ARG SERVICE
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SERVICE=${SERVICE}
WORKDIR /app
COPY pyproject.toml ./
COPY services ./services
COPY simulator ./simulator
RUN pip install --no-cache-dir ".[services]"
EXPOSE 8000
CMD ["sh", "-c", "uvicorn services.${SERVICE}.main:app --host 0.0.0.0 --port 8000"]

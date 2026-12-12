"""OpenTelemetry tracing (T45): gateway -> Kafka -> feature -> scoring -> PostgreSQL.

Off by default. Tracing turns on only when ``OTEL_EXPORTER_OTLP_ENDPOINT`` is set (or a tracer
provider is passed in by a test). Until then ``span()`` and the propagation helpers are no-ops, so the
hot path pays nothing.

Context crosses Kafka in message headers using the W3C ``traceparent`` / ``tracestate`` fields.
"""
from __future__ import annotations

import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any

from opentelemetry import trace
from opentelemetry.context import Context
from opentelemetry.propagate import extract, inject
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor, SpanExporter
from opentelemetry.trace import Span

ENDPOINT_ENV = "OTEL_EXPORTER_OTLP_ENDPOINT"
_provider: TracerProvider | None = None


def enabled() -> bool:
    return _provider is not None


def setup_tracing(service_name: str, *, exporter: SpanExporter | None = None,
                  endpoint: str | None = None) -> TracerProvider | None:
    """Install the global tracer provider. Returns None (and stays disabled) without an endpoint or exporter."""
    global _provider
    endpoint = endpoint if endpoint is not None else os.environ.get(ENDPOINT_ENV, "")
    if exporter is None and not endpoint:
        return None
    processor: Any
    if exporter is None:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        exporter = OTLPSpanExporter(endpoint=endpoint.rstrip("/") + "/v1/traces")
        processor = BatchSpanProcessor(exporter)       # production: batched, off the request path
    else:
        processor = SimpleSpanProcessor(exporter)      # an explicit exporter (tests): synchronous
    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    provider.add_span_processor(processor)
    trace.set_tracer_provider(provider)
    _provider = provider
    return provider


def shutdown_tracing() -> None:
    global _provider
    if _provider is not None:
        _provider.shutdown()
        _provider = None


def _tracer(name: str):
    return trace.get_tracer(name)


@contextmanager
def span(name: str, *, tracer: str = "riskaura", context: Context | None = None,
         attributes: Mapping[str, Any] | None = None) -> Iterator[Span]:
    """Start a span (child of ``context`` when given). A no-op span when tracing is disabled."""
    with _tracer(tracer).start_as_current_span(name, context=context, attributes=dict(attributes or {})) as s:
        yield s


def inject_headers(headers: dict[str, str] | None = None) -> dict[str, str]:
    """Current span context as string headers (for Kafka). Empty when no span is active."""
    carrier: dict[str, str] = dict(headers or {})
    inject(carrier)
    return carrier


def extract_context(headers: Mapping[str, Any] | None) -> Context | None:
    """Parent context from Kafka headers (bytes or str values). None when there is nothing to extract."""
    if not headers:
        return None
    carrier = {k: (v.decode() if isinstance(v, bytes | bytearray) else str(v)) for k, v in headers.items()}
    return extract(carrier)


def kafka_headers(headers: dict[str, str]) -> list[tuple[str, bytes]]:
    return [(k, v.encode()) for k, v in headers.items()]


def headers_from_kafka(raw: Any) -> dict[str, Any]:
    """confluent-kafka returns a list of (key, bytes) tuples, or None."""
    if not raw:
        return {}
    return {k: v for k, v in raw}

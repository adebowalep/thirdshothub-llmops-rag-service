"""Register the global tracer provider that exports to Phoenix over OTLP."""

from opentelemetry import trace as otel_trace


def install(endpoint: str, project: str, capture_content: bool):
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

    from src.tracing.safe_export import build_tracer_provider

    provider = build_tracer_provider(OTLPSpanExporter(endpoint=endpoint), project, capture_content)
    otel_trace.set_tracer_provider(provider)
    return provider

"""Show what the span filter lets through, using invented values.

    python scripts/trace_policy_evidence.py --write

Real OpenTelemetry SDK spans, recorded the way a careless caller or a library
might, then exported through the service's filter into memory. It shows the
filter's behaviour. It is not a capture from Phoenix or from a model call.
"""

import argparse
import json
import sys
from importlib.metadata import version
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter  # noqa: E402
from opentelemetry.trace import Status, StatusCode  # noqa: E402

from src.tracing.safe_export import build_tracer_provider  # noqa: E402

FAKE = "marta.quill@example.org 415-555-0142"
OFFERED = {
    "openinference.span.kind": "LLM",
    "llm.model_name": "gpt-4o-mini",
    "llm.token_count.prompt": 812,
    "llm.token_count.completion": 64,
    "rag.cost_usd": 0.00016,
    "rag.prompt_version": "0123abcd",
    "input.value": f"question from {FAKE}",
    "output.value": f"answer naming {FAKE}",
    "llm.input_messages.0.message.content": f"system prompt and {FAKE}",
    "rag.sources": f"catalog text {FAKE}",
    "tool.output": FAKE,
}


def build() -> dict:
    exporter = InMemorySpanExporter()
    tracer = build_tracer_provider(exporter, "evidence").get_tracer("evidence")
    with tracer.start_as_current_span("ChatCompletion") as span:
        for key, value in OFFERED.items():
            span.set_attribute(key, value)
        span.record_exception(RuntimeError(f"upstream echoed {FAKE}"))
        span.set_status(Status(StatusCode.ERROR, f"failed for {FAKE}"))
    (exported,) = exporter.get_finished_spans()
    return {
        "note": "Filter behaviour on invented values. Not a Phoenix capture or a model call.",
        "opentelemetry_sdk": version("opentelemetry-sdk"),
        "attributes_recorded": sorted(OFFERED),
        "attributes_exported": dict(exported.attributes),
        "events_exported": [
            {"name": e.name, "attributes": dict(e.attributes)} for e in exported.events
        ],
        "status_exported": {
            "code": exported.status.status_code.name, "description": exported.status.description,
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    text = json.dumps(build(), indent=2) + "\n"
    if parser.parse_args().write:
        path = REPO / "reports/hardening/exported_span_example.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    print(text)

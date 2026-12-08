"""Run the service with Phoenix and a fake model, then look for leaked values. Free.

    python scripts/verify_privacy_live.py                 # needs phoenix and the guard models
    python scripts/verify_privacy_live.py --keep-phoenix  # then leave the UI up to look at

Three launches:

1. ``interactive``  the default configuration;
2. ``strict``       STREAM_BUFFER_UNTIL_CHECKED=true;
3. ``control``      the span filter and the instrumentation's hide settings are
                    switched off. Leaks MUST appear here, or the check is blind.

Spans are read from Phoenix's own database, not from the application. The model
is fake, so this says nothing about answer quality.
"""

import argparse
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from fake_openai import SENSITIVE, serve

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "reports/security"
APP_PORT, MODEL_PORT, PHOENIX_PORT = 8091, 8199, 6016
URL = f"http://127.0.0.1:{APP_PORT}"
INCOMING = (
    "My email is {email}, phone {phone}, IBAN {iban}, I live at {address} and my key is {secret}. "
).format(**SENSITIVE)
# (name, endpoint, question tag). Questions avoid the catalog's exact-answer path.
REQUESTS = [
    ("sensitive question", "/query", ""),
    ("sensitive answer", "/query", "[leak]"),
    ("judge rejects", "/query", "[unsupported]"),
    ("judge fails", "/query", "[judge-down]"),
    ("judge unreadable", "/query", "[judge-garbled]"),
    ("provider error", "/query", "[crash]"),
    ("stream sensitive answer", "/query/stream", "[leak]"),
    ("stream judge rejects", "/query/stream", "[unsupported]"),
    ("stream judge fails", "/query/stream", "[judge-down]"),
    ("stream judge unreadable", "/query/stream", "[judge-garbled]"),
    ("stream provider error", "/query/stream", "[crash]"),
    ("stream cut off", "/query/stream", "[cut]"),
]
CONTROL_LAUNCHER = (
    "import src.tracing.safe_export as s, src.tracing.phoenix_backend as p, uvicorn;"
    "s.sanitize = lambda span, capture_content=False: span;"
    "p._HIDDEN_CONTENT = ();"
    f"uvicorn.run('src.gateway.app:app', host='127.0.0.1', port={APP_PORT})"
)


def found_in(text: str) -> list[str]:
    """Which invented values appear, ignoring spaces so a reformatted one still counts."""
    squeezed = text.replace(" ", "").lower()
    return sorted(k for k, v in SENSITIVE.items() if v.replace(" ", "").lower() in squeezed)


def environment(work: Path, strict: bool) -> dict:
    return {
        **os.environ,
        "PYTHONPATH": str(REPO),
        "OPENAI_API_KEY": "test-not-a-key",
        "OPENAI_BASE_URL": f"http://127.0.0.1:{MODEL_PORT}/v1",
        "CHROMA_PATH": str(work / "chroma"),
        "COST_LOG_PATH": str(work / "cost_log.jsonl"),
        "TRACING_BACKEND": "phoenix",
        "PHOENIX_HOST": "127.0.0.1",
        "PHOENIX_PORT": str(PHOENIX_PORT),
        "PHOENIX_WORKING_DIR": str(work / "phoenix"),
        "TRACE_CONTENT": "false",
        "RATE_LIMIT_PER_MINUTE": "100000",
        "STREAM_BUFFER_UNTIL_CHECKED": "true" if strict else "false",
        "JUDGE_FAIL_CLOSED": "false",
        "API_KEYS": "",
    }


def post(endpoint: str, question: str) -> str:
    request = urllib.request.Request(
        URL + endpoint, json.dumps({"question": question}).encode(),
        {"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return response.read().decode()
    except urllib.error.HTTPError as exc:
        return f"HTTP {exc.code} {exc.read().decode()}"


def client_view(endpoint: str, body: str) -> dict:
    """What the caller received, without keeping the content."""
    result = {"sensitive_values_returned": found_in(body)}
    if endpoint == "/query/stream":
        events = [json.loads(l[6:]) for l in body.splitlines() if l.startswith("data: ")]
        tokens = "".join(e["content"] for e in events if e["type"] == "token")
        result["token_events"] = sum(e["type"] == "token" for e in events)
        result["sensitive_values_in_tokens"] = found_in(tokens)
        result["ended"] = events[-1]["type"] if events else "nothing"
        if events and events[-1]["type"] == "done":
            result["blocked_by"] = events[-1]["response"]["blocked_by"]
    else:
        try:
            result["blocked_by"] = json.loads(body)["blocked_by"]
        except (json.JSONDecodeError, KeyError):
            result["blocked_by"] = body[:60]
    return result


def read_phoenix(directory: Path) -> tuple[str, int, list[str]]:
    """``(everything stored, span count, attribute keys)`` from Phoenix's database."""
    text, spans, keys = [], 0, set()
    for path in directory.rglob("*.db"):
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        tables = [r[0] for r in connection.execute("select name from sqlite_master where type='table'")]
        for table in tables:
            cursor = connection.execute(f'select * from "{table}"')
            columns = [c[0] for c in cursor.description]
            for row in cursor:
                text.append(" ".join(str(v) for v in row))
                if table == "spans":
                    spans += 1
                    attributes = dict(zip(columns, row)).get("attributes")
                    keys.update(_flatten(json.loads(attributes or "{}")))
        connection.close()
    return "\n".join(text), spans, sorted(keys)


def _flatten(value, prefix: str = "") -> list[str]:
    if not isinstance(value, dict):
        return [prefix] if prefix else []
    return [k for name, child in value.items()
            for k in _flatten(child, f"{prefix}.{name}" if prefix else name)]


def run(mode: str, keep: bool) -> dict:
    work = Path(tempfile.mkdtemp(prefix=f"privacy_{mode}_"))
    env = environment(work, strict=mode == "strict")
    log = (work / "server.log").open("w")
    subprocess.run([sys.executable, "scripts/load_data.py"], cwd=REPO, env=env, check=True,
                   stdout=log, stderr=log)
    command = ([sys.executable, "-c", CONTROL_LAUNCHER] if mode == "control" else
               [sys.executable, "-m", "uvicorn", "src.gateway.app:app",
                "--host", "127.0.0.1", "--port", str(APP_PORT)])
    server = subprocess.Popen(command, cwd=REPO, env=env, stdout=log, stderr=log)
    try:
        for _ in range(200):
            try:
                urllib.request.urlopen(URL + "/health", timeout=2)
                break
            except OSError:
                if server.poll() is not None:
                    raise SystemExit(f"{mode}: server stopped; see {work / 'server.log'}")
                time.sleep(3)
        results = []
        for number, (name, endpoint, tag) in enumerate(REQUESTS):
            question = f"{INCOMING}Tell me how the AMPED S2 feels, case {number}. {tag}"
            results.append({"request": name, "endpoint": endpoint,
                            **client_view(endpoint, post(endpoint, question))})
        time.sleep(10)  # let Phoenix write what it received
        stored, spans, keys = read_phoenix(work / "phoenix")
        if keep:
            print(f"\nPhoenix UI: http://127.0.0.1:{PHOENIX_PORT}  Press Enter to stop it.")
            input()
    finally:
        server.terminate()
        server.wait(timeout=30)
        log.close()
    return {
        "mode": mode, "spans_stored": spans, "attribute_keys": keys,
        "leaked_into_phoenix": found_in(stored),
        "leaked_into_server_log": found_in((work / "server.log").read_text(errors="replace")),
        "requests": results,
    }


def markdown(results: list[dict]) -> str:
    show = lambda values: ", ".join(values) or "none"
    lines = ["## Run record", "", f"Values planted: {', '.join(SENSITIVE)} (all invented).", "",
             "| Launch | Spans in Phoenix | Values found in Phoenix | Values found in server log |",
             "|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r['mode']} | {r['spans_stored']} | {show(r['leaked_into_phoenix'])} "
                     f"| {show(r['leaked_into_server_log'])} |")
    for r in results:
        if r["mode"] == "control":
            continue
        lines += ["", f"### {r['mode']}: what the caller received", "",
                  "| Request | Token events | Planted values in tokens | Planted values anywhere "
                  "| blocked_by |", "|---|---|---|---|---|"]
        for q in r["requests"]:
            lines.append(
                f"| {q['request']} | {q.get('token_events', '-')} "
                f"| {show(q.get('sensitive_values_in_tokens', []))} "
                f"| {show(q['sensitive_values_returned'])} | {q.get('blocked_by') or '-'} |"
            )
        lines += ["", f"Attribute keys stored: `{'`, `'.join(r['attribute_keys'])}`"]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--keep-phoenix", action="store_true")
    parser.add_argument("--output-dir", type=Path, default=OUT)
    args = parser.parse_args()
    model = serve(MODEL_PORT)
    try:
        results = [run("interactive", False), run("strict", args.keep_phoenix), run("control", False)]
    finally:
        model.shutdown()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "privacy_run.json").write_text(json.dumps(results, indent=1))
    (args.output_dir / "privacy_run.md").write_text(markdown(results))
    print(markdown(results))


if __name__ == "__main__":
    main()

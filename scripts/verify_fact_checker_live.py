"""Check the fact-checker inside the running service.

    python scripts/verify_fact_checker_live.py fault                  # free, injected answers
    python scripts/verify_fact_checker_live.py live                   # free: prints the plan
    python scripts/verify_fact_checker_live.py live --approve-spend   # PAID, capped
    python scripts/verify_fact_checker_live.py report                 # free

``fault`` and ``live`` start the unmodified application in a temporary copy of
the project, with the real guard models, Chroma, cache and Phoenix. Nothing in
the application is patched. The only difference is where it sends model calls:
to a small provider running here.

- ``fault``: the provider is a stand-in. It "generates" chosen wrong or right
  answers; embeddings, the classifier and the judge are fake.
- ``live``: the provider forwards every call to the real one, records what came
  back, and refuses further calls once the spend ceiling is near.

Needs the project's full environment (guard models and Phoenix).
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "scripts")]

import fact_checker_scenarios as suite  # noqa: E402
import fake_openai  # noqa: E402

from src.catalog.store import Catalog, read_directory  # noqa: E402
from src.pricing import MODEL_PRICING  # noqa: E402

OUT = REPO / "reports/integration"
APP_PORT, MODEL_PORT, PHOENIX_PORT = 8092, 8198, 6017
# Phoenix also listens for gRPC (default 4317); another running instance holds that one.
PHOENIX_GRPC_PORT = 4399
URL = f"http://127.0.0.1:{APP_PORT}"
PROJECT = "llm-ops-capstone"
EMBEDDING_USD_PER_MILLION = 0.02
MAX_COMPLETION_TOKENS = 800

# (id, endpoint, strict stream, question). Chosen to reach the model, except "exact".
LIVE_REQUESTS = [
    ("comparison-facts", "/query", False,
     "What are the main differences between the Selkirk Vanguard Power Air and the JOOLA "
     "Hyperion CFS 16, including their weights and prices?"),
    ("comparison-player", "/query", False,
     "Compare the Selkirk Vanguard Power Air with the JOOLA Hyperion CFS 16 for a competitive "
     "player who values power, control, and manageable weight."),
    ("arm-fatigue", "/query", False,
     "Which of the Selkirk Vanguard Power Air and the JOOLA Hyperion CFS 16 might be better for "
     "someone concerned about arm fatigue, and what catalog evidence supports that?"),
    ("beginner-comfort", "/query", False, "Which paddle might be more comfortable for a beginner?"),
    ("net-feel", "/query", False, "How does the Selkirk AMPED S2 feel up at the net?"),
    ("weight-threshold", "/query", False,
     "Walk me through whether any paddle weighs more than 8.35 oz."),
    ("repeat-first", "/query", False,
     "What are the main differences between the Selkirk Vanguard Power Air and the JOOLA "
     "Hyperion CFS 16, including their weights and prices?"),
    ("exact-query", "/query", False, "Which paddles cost less than $150?"),
    ("strict-stream", "/query/stream", True,
     "Tell my neighbour what the JOOLA Hyperion CFS 16 weighs and costs."),
]


# --- the model provider the application talks to -----------------------------

class Provider:
    """Stand-in (``upstream`` is None) or recording pass-through with a spend ceiling."""

    def __init__(self, upstream: str | None = None, max_usd: float = 0.0, port: int = MODEL_PORT):
        self.upstream = upstream.rstrip("/") if upstream else None
        self.max_usd, self.spent, self.inject = max_usd, 0.0, ""
        self.calls: list[dict] = []
        self._lock = threading.Lock()
        provider = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_POST(self):  # noqa: N802 - required name
                body = self.rfile.read(int(self.headers["Content-Length"]))
                status, kind, payload = provider.handle(
                    self.path, body, self.headers.get("Authorization", ""))
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    @staticmethod
    def kind_of(path: str, request: dict) -> str:
        if path.endswith("/embeddings"):
            return "embedding"
        messages = request.get("messages", [])
        if any("fact-checking judge" in str(m.get("content", "")) for m in messages):
            return "judge"
        return "classifier" if len(messages) == 1 else "generation"

    def handle(self, path: str, body: bytes, authorization: str) -> tuple[int, str, bytes]:
        request = json.loads(body)
        kind = self.kind_of(path, request)
        with self._lock:
            if self.upstream is None:
                return self._fake(kind, request)
            return self._forward(kind, path, body, request, authorization)

    def _record(self, kind: str, request: dict, content: str, usd: float, status: int) -> None:
        self.calls.append({"kind": kind, "model": request.get("model"), "content": content,
                           "usd": usd, "status": status})

    def _fake(self, kind: str, request: dict) -> tuple[int, str, bytes]:
        usage = {"prompt_tokens": 50, "completion_tokens": 20, "total_tokens": 70}
        model = request.get("model")
        if kind == "embedding":
            inputs = request["input"] if isinstance(request["input"], list) else [request["input"]]
            data = [{"object": "embedding", "index": i, "embedding": fake_openai._vector(str(t))}
                    for i, t in enumerate(inputs)]
            self._record(kind, request, "", 0.0, 200)
            return _json({"object": "list", "data": data, "model": model, "usage": usage})
        content = {"judge": '{"verdict": "SUPPORTED", "reason": "stand-in"}',
                   "classifier": '{"classification": "simple"}'}.get(kind, self.inject)
        self._record(kind, request, content, 0.0, 200)
        base = {"id": "fake", "created": 0, "model": model}
        if not request.get("stream"):
            return _json({**base, "object": "chat.completion", "usage": usage, "choices": [
                {"index": 0, "finish_reason": "stop",
                 "message": {"role": "assistant", "content": content}}]})
        chunks = [{**base, "object": "chat.completion.chunk", "choices": [
            {"index": 0, "delta": {"content": content[i:i + 7]}, "finish_reason": None}]}
            for i in range(0, len(content), 7)]
        chunks.append({**base, "object": "chat.completion.chunk", "choices": [], "usage": usage})
        text = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
        return 200, "text/event-stream", text.encode()

    def worst_case_usd(self, kind: str, body: bytes, request: dict) -> float:
        prompt = len(body) / 3  # characters per token, erring high
        if kind == "embedding":
            return prompt * EMBEDDING_USD_PER_MILLION / 1e6
        price_in, price_out = MODEL_PRICING.get(request.get("model"), max(MODEL_PRICING.values()))
        output = request.get("max_completion_tokens") or MAX_COMPLETION_TOKENS
        return (prompt * price_in + output * price_out) / 1e6

    def _forward(self, kind, path, body, request, authorization) -> tuple[int, str, bytes]:
        if self.spent + self.worst_case_usd(kind, body, request) > self.max_usd:
            self._record(kind, request, "refused: spend ceiling", 0.0, 400)
            return _json({"error": {"message": "spend ceiling reached", "type": "invalid_request_error"}}, 400)
        outgoing = urllib.request.Request(
            self.upstream + path.removeprefix("/v1"), body,
            {"Authorization": authorization, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(outgoing, timeout=120) as response:
                status, content_type, payload = (
                    response.status, response.headers.get("Content-Type", ""), response.read())
        except urllib.error.HTTPError as exc:
            self._record(kind, request, f"provider error {exc.code}", 0.0, exc.code)
            return exc.code, "application/json", exc.read()
        content, usage = read_reply(payload, request.get("stream", False))
        usd = 0.0
        if kind == "embedding":
            usd = usage.get("total_tokens", 0) * EMBEDDING_USD_PER_MILLION / 1e6
        elif usage:
            price_in, price_out = MODEL_PRICING.get(request.get("model"), max(MODEL_PRICING.values()))
            usd = (usage["prompt_tokens"] * price_in + usage["completion_tokens"] * price_out) / 1e6
        else:  # no usage reported: count the worst case
            usd = self.worst_case_usd(kind, body, request)
        self.spent += usd
        self._record(kind, request, content, usd, status)
        return status, content_type, payload


def _json(payload: dict, status: int = 200) -> tuple[int, str, bytes]:
    return status, "application/json", json.dumps(payload).encode()


def read_reply(payload: bytes, stream: bool) -> tuple[str, dict]:
    """``(text, usage)`` from a chat or embedding reply, streamed or not."""
    if not stream:
        data = json.loads(payload)
        choices = data.get("choices") or []
        text = choices[0]["message"].get("content") or "" if choices else ""
        return text, data.get("usage") or {}
    text, usage = [], {}
    for line in payload.decode().splitlines():
        if line.startswith("data: ") and line != "data: [DONE]":
            chunk = json.loads(line[6:])
            usage = chunk.get("usage") or usage
            for choice in chunk.get("choices") or []:
                text.append(choice.get("delta", {}).get("content") or "")
    return "".join(text), usage


# --- the application ----------------------------------------------------------

def copy_project() -> Path:
    """The application in its own directory, so catalog edits touch nothing real."""
    work = Path(tempfile.mkdtemp(prefix="factcheck_live_"))
    for name in ("src", "prompts", "scripts", "data/products"):
        shutil.copytree(REPO / name, work / name, ignore=shutil.ignore_patterns("__pycache__"))
    return work


def environment(work: Path, provider: Provider, strict: bool) -> dict:
    live = provider.upstream is not None
    return {
        **os.environ,
        "PYTHONPATH": str(work),
        "OPENAI_API_KEY": os.environ["OPENAI_API_KEY"] if live else "test-not-a-key",
        "OPENAI_BASE_URL": provider.url,
        "CHROMA_PATH": str(work / "data/chroma"),
        "CATALOG_DIR": str(work / "data/products"),
        "CATALOG_MANIFEST_PATH": str(work / "data/catalog_manifest.json"),
        "COST_LOG_PATH": str(work / "data/cost_log.jsonl"),
        "TRACING_BACKEND": "phoenix", "PHOENIX_HOST": "127.0.0.1",
        "PHOENIX_PORT": str(PHOENIX_PORT), "PHOENIX_PROJECT_NAME": PROJECT,
        "PHOENIX_GRPC_PORT": str(PHOENIX_GRPC_PORT),
        "PHOENIX_WORKING_DIR": str(work / "phoenix"), "TRACE_CONTENT": "false",
        "STREAM_BUFFER_UNTIL_CHECKED": "true" if strict else "false",
        "FACT_CHECK": "true", "STRUCTURED_ANSWERS": "true", "COMPLETENESS_CHECK": "true",
        "JUDGE_FAIL_CLOSED": "false", "API_KEYS": "", "RATE_LIMIT_PER_MINUTE": "100000",
        "DAILY_COST_LIMIT_USD": "1.00", "MAX_COMPLETION_TOKENS": str(MAX_COMPLETION_TOKENS),
    }


def get(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=30) as response:
        return json.load(response)


class Server:
    """One launch of the application, and the engine the scenarios drive."""

    def __init__(self, work: Path, provider: Provider, strict: bool):
        self.work, self.provider, self.strict = work, provider, strict
        env = environment(work, provider, strict)
        self.log = open(work / f"server_{int(strict)}.log", "w")
        subprocess.run([sys.executable, "scripts/load_data.py"], cwd=work, env=env, check=True,
                       stdout=self.log, stderr=self.log, timeout=600)
        code = f"import uvicorn; uvicorn.run('src.gateway.app:app', host='127.0.0.1', port={APP_PORT})"
        self.process = subprocess.Popen([sys.executable, "-c", code], cwd=work, env=env,
                                        stdout=self.log, stderr=self.log)
        deadline = time.monotonic() + 600
        while True:
            if self.process.poll() is not None or time.monotonic() > deadline:
                raise SystemExit(f"The service did not start. See {self.log.name}")
            try:
                get(f"{URL}/health")
                break
            except OSError:
                time.sleep(2)
        try:  # without Phoenix every span export retries, and requests crawl
            urllib.request.urlopen(f"http://127.0.0.1:{PHOENIX_PORT}/", timeout=30).close()
        except OSError:
            self.stop()
            raise SystemExit(f"Phoenix did not start. See {self.log.name}") from None

    def stop(self) -> None:
        self.process.terminate()
        self.process.wait(timeout=60)
        self.log.close()

    def send(self, step, answer: str) -> dict:
        self.provider.inject = answer
        counters, calls = get(f"{URL}/metrics")["counters"], len(self.provider.calls)
        request = urllib.request.Request(
            URL + step.endpoint, json.dumps({"question": step.question}).encode(),
            {"Content-Type": "application/json"})
        started = time.perf_counter()
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                text = response.read().decode()
        except urllib.error.HTTPError as exc:
            text = json.dumps({"answer": f"HTTP {exc.code}", "blocked_by": f"http_{exc.code}",
                               "cached": False, "model": "", "sources": []})
        ms = (time.perf_counter() - started) * 1000
        tokens = ""
        if step.endpoint == "/query/stream" and text.startswith("data: "):
            events = [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]
            tokens = "".join(e["content"] for e in events if e["type"] == "token")
            body = events[-1].get("response") or {"answer": events[-1].get("message", ""),
                                                  "blocked_by": "stream_error", "cached": False,
                                                  "model": "", "sources": []}
        else:
            body = json.loads(text)
        now = get(f"{URL}/metrics")["counters"]
        decisions = [k.split(":", 1)[1] for k, v in now.items()
                     if k.startswith("fact_check:") and v > counters.get(k, 0)]
        new = self.provider.calls[calls:]
        by_kind = lambda kind: [c for c in new if c["kind"] == kind]
        return {
            "answer": body["answer"], "blocked_by": body["blocked_by"], "cached": body["cached"],
            "model": body["model"], "tokens": tokens, "trace_id": body.get("trace_id"),
            "sources": [s["doc_id"] for s in body["sources"]],
            "decision": decisions[0] if decisions else None,
            "generated": bool(by_kind("generation")), "judged": bool(by_kind("judge")),
            "generated_text": " ".join(c["content"] for c in by_kind("generation")),
            "generation_model": " ".join(str(c["model"]) for c in by_kind("generation")),
            "judge_reply": " ".join(c["content"] for c in by_kind("judge")),
            "ms": round(ms), "usd": round(sum(c["usd"] for c in new), 6),
        }

    def change_price(self, product_id: str, price: float) -> None:
        source = next(f for f in (self.work / "data/products").glob("*.json")
                      if json.loads(f.read_text())["product_id"] == product_id)
        product = {**json.loads(source.read_text()), "price": price}
        (self.work / "data/inbox").mkdir(parents=True, exist_ok=True)
        (self.work / "data/inbox/price_update.json").write_text(json.dumps(product))
        manifest = self.work / "data/catalog_manifest.json"
        for _ in range(60):
            time.sleep(1)
            if manifest.exists() and json.loads(manifest.read_text())["products"].get(
                    product_id, {}).get("product", {}).get("price") == price:
                return
        raise SystemExit("The catalog update was not applied")


# --- traces -------------------------------------------------------------------

def _lookup(attributes: dict, key: str):
    """Phoenix returns attributes flat or nested; accept either."""
    if key in attributes:
        return attributes[key]
    value = attributes
    for part in key.split("."):
        value = value.get(part) if isinstance(value, dict) else None
    return value


def read_traces(records: list[dict], secrets: list[str]) -> dict:
    """Attach each request's spans, and report any content found in the stored traces."""
    spans, cursor = [], None
    base = f"http://127.0.0.1:{PHOENIX_PORT}/v1/projects/{PROJECT}/spans?limit=100"
    time.sleep(3)
    while True:
        page = get(base + (f"&cursor={cursor}" if cursor else ""))
        spans += page["data"]
        cursor = page.get("next_cursor")
        if not cursor:
            break
    for record in records:
        mine = [s for s in spans
                if record.get("trace_id") and s.get("context", {}).get("trace_id") == record["trace_id"]]
        record["spans"] = sorted({s["name"] for s in mine})
        for span in mine:
            if span["name"] == "output_guard.fact_check":
                record["trace_decision"] = _lookup(span.get("attributes") or {}, "guard.decision")
    stored = json.dumps(spans, ensure_ascii=False)
    sensitive = {"questions": [r["question"] for r in records],
                 "answers": [t for r in records for t in (r["answer"], r.get("generated_text")) if t],
                 "credentials": [s for s in secrets if s]}
    return {"spans": len(spans),
            "content_found": {k: sum(v[:60] in stored for v in values) for k, values in sensitive.items()}}


# --- the two runs -------------------------------------------------------------

def metadata(mode: str, catalog: Catalog) -> dict:
    commit = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"],
                            capture_output=True, text=True).stdout.strip()
    digest = hashlib.sha256(json.dumps(catalog.products, sort_keys=True).encode()).hexdigest()
    return {
        "mode": mode, "git_commit": commit, "catalog_sha256": digest[:16],
        "timestamp": datetime.now(UTC).isoformat(timespec="seconds"),
        "models": {k: os.environ.get(k.upper(), d) for k, d in (
            ("model_simple", "gpt-4o-mini"), ("model_complex", "gpt-4o"),
            ("embedding_model", "text-embedding-3-small"))},
    }


def launches(provider: Provider, groups: list, secrets: list[str], run_group) -> tuple[list, list]:
    """Run each (strict, work items) pair in its own launch; collect records and traces."""
    records, traces = [], []
    for strict, items in groups:
        work = copy_project()
        server = Server(work, provider, strict)
        try:
            found = []
            for item in items:
                # A fault scenario has an id; a live request is a tuple starting with its name.
                name = item[0] if isinstance(item, tuple) else item.id
                try:
                    found += run_group(item, server)
                except Exception as exc:  # recorded, and the rest still run
                    found.append({"scenario": name, "question": "", "answer": "",
                                  "problems": [f"runner error: {type(exc).__name__}: {exc}"]})
                print(f"  {name}: done", flush=True)
            try:
                traces.append({"strict": strict, **read_traces(found, secrets)})
            except Exception as exc:
                traces.append({"strict": strict, "error": f"{type(exc).__name__}: {exc}"})
            records += found
        finally:
            server.stop()
    return records, traces


def run_fault() -> dict:
    catalog = Catalog(read_directory(REPO / "data/products"), "committed")
    scenarios = suite.build(catalog)
    provider = Provider()
    try:
        groups = [(strict, [s for s in scenarios if s.strict_stream == strict]) for strict in (False, True)]
        records, traces = launches(provider, groups, [], suite.run_scenario)
    finally:
        provider.close()
    return {**metadata("fault", catalog), "scenarios": len(scenarios), "records": records,
            "traces": traces}


def invariant_problems(name: str, seen: dict) -> list[str]:
    """What must hold for any real answer, right or wrong."""
    found = []
    if name == "exact-query":
        if seen["model"] != "catalog" or seen["generated"]:
            found.append("expected the catalog route")
        return found
    if str(seen["blocked_by"]).startswith(("http_", "stream_error")):
        return [f"request failed: {seen['blocked_by']}"]
    if seen["cached"] and name != "repeat-first":
        return ["served from the cache: the answer to a different question"]
    if seen["cached"] or not seen["generated"]:
        return found
    if seen["decision"] is None:
        found.append("the fact-checker did not run")
    if seen["judged"] != (seen["decision"] == "defer"):
        found.append(f"judge called={seen['judged']} with decision {seen['decision']}")
    blocked = str(seen["blocked_by"] or "")
    if seen["decision"] in ("contradicted", "commitment") and not blocked.startswith(
            ("catalog_contradiction", "unverified_commitment")):
        found.append("a rejected claim was not blocked")
    return found


def run_live(max_usd: float) -> dict:
    catalog = Catalog(read_directory(REPO / "data/products"), "committed")
    upstream = os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1"
    provider = Provider(upstream, max_usd)

    def send(item, server):
        name, endpoint, _strict, question = item
        seen = server.send(suite.Step(question, endpoint=endpoint), "")
        return [{"scenario": name, "endpoint": endpoint, "question": question, **seen,
                 "problems": invariant_problems(name, seen)}]

    try:
        groups = [(strict, [r for r in LIVE_REQUESTS if r[2] == strict]) for strict in (False, True)]
        records, traces = launches(provider, groups, [os.environ["OPENAI_API_KEY"]], send)
    finally:
        provider.close()
    return {**metadata("live", catalog), "max_usd": max_usd,
            "spent_usd_estimate": round(provider.spent, 4),
            "calls": {k: sum(c["kind"] == k for c in provider.calls)
                      for k in ("embedding", "classifier", "generation", "judge")},
            "records": records, "traces": traces}


# --- report -------------------------------------------------------------------

def _cell(text: str, limit: int = 110) -> str:
    text = " ".join(str(text).split()).replace("|", "/")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def report() -> str:
    lines = ["# Fact-checker integration validation", "",
             "<!-- Generated by scripts/verify_fact_checker_live.py report -->", "",
             "Three kinds of evidence, kept apart. This checks wiring, not model accuracy: "
             "no rate should be read from it.", ""]
    for mode, title in (("fault", "Injected answers (stand-in model, real application)"),
                        ("live", "Real model")):
        path = OUT / f"{mode}.json"
        lines += [f"## {title}", ""]
        if not path.exists():
            lines += ["**Not run.**", ""]
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        records = data["records"]
        if mode == "live":  # judge the stored responses by the current rules
            records = [{**r, "problems": list(dict.fromkeys(
                r["problems"] + invariant_problems(r["scenario"], r)))} if "model" in r else r
                for r in records]
        failed = [r for r in records if r["problems"]]
        lines += [f"Commit `{data['git_commit']}`, {data['timestamp']}, catalog "
                  f"`{data['catalog_sha256']}`. {len(records)} requests, "
                  f"{len(records) - len(failed)} as expected, {len(failed)} not.", ""]
        if mode == "live":
            lines += [f"Estimated spend ${data['spent_usd_estimate']:.4f} of a ${data['max_usd']:.2f} "
                      f"ceiling. Calls: {data['calls']}. Models: {data['models']}.", ""]
        lines += ["| Test | Endpoint | Fact-check | Judge | blocked_by | Cached | Final response | Trace id | Result |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for r in records:
            lines.append(
                f"| {r['scenario']} | {r.get('endpoint', '')} | {r.get('decision') or '-'} "
                f"| {'called' if r.get('judged') else '-'} | {_cell(r.get('blocked_by') or '-', 60)} "
                f"| {'yes' if r.get('cached') else '-'} | {_cell(r['answer'])} "
                f"| {r.get('trace_id') or '-'} | {'pass' if not r['problems'] else 'FAIL'} |")
        lines.append("")
        for r in failed:
            lines.append(f"- **{r['scenario']}**: {_cell('; '.join(r['problems']), 600)}")
        for t in data["traces"]:
            lines.append(f"- Traces ({'strict' if t['strict'] else 'interactive'} launch): "
                         + (t.get("error") or f"{t['spans']} spans read from Phoenix; matches of "
                            f"request content in them: {t['content_found']}"))
        checked = [r for r in records if r.get("trace_decision")]
        lines += [f"- Requests whose trace has an `output_guard.fact_check` span with a decision: "
                  f"{len(checked)}.", ""]
    review = OUT / "REVIEW.md"
    if review.exists():
        lines.append(review.read_text(encoding="utf-8"))
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("fault", "live", "report"))
    parser.add_argument("--approve-spend", action="store_true")
    parser.add_argument("--max-usd", type=float, default=0.25)
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.mode == "report":
        (OUT / "FACT_CHECKER_LIVE_VALIDATION.md").write_text(report(), encoding="utf-8")
        print("Wrote reports/integration/FACT_CHECKER_LIVE_VALIDATION.md")
        return
    if args.mode == "live":
        generations = sum(r[0] not in ("exact-query", "repeat-first") for r in LIVE_REQUESTS)
        print(f"{len(LIVE_REQUESTS)} requests; about {generations} generated answers, plus "
              f"classifier, judge and embedding calls. Estimate $0.10; hard ceiling ${args.max_usd:.2f}.")
        if not args.approve_spend:
            print("Nothing sent. Add --approve-spend to run.")
            return
        data = run_live(args.max_usd)
        print(f"Estimated spend: ${data['spent_usd_estimate']:.4f}")
    else:
        data = run_fault()
    (OUT / f"{args.mode}.json").write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    for record in data["records"]:
        status = "pass" if not record["problems"] else f"FAIL {record['problems']}"
        print(f"{record['scenario']:<28} {status}")
    print("Traces:", data["traces"])


if __name__ == "__main__":
    main()

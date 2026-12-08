"""A stand-in OpenAI server for privacy and streaming checks. Standard library only.

It lets the real service, the real OpenAI SDK and its real instrumentation run
with no paid call, and makes the "model" misbehave on demand. The question
chooses what happens:

- ``[leak]``      the answer contains invented sensitive values, split into
                  small stream chunks;
- ``[unsupported]`` / ``[judge-down]`` / ``[judge-garbled]``  the judge rejects,
                  fails, or replies with something unreadable;
- ``[crash]``     the provider fails, echoing the request in its error;
- ``[cut]``       the stream stops half-way.
"""

import hashlib
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# Invented values. Split so that no scanner mistakes this file for a real leak.
SENSITIVE = {
    "email": "marta.quill" + "@example.org",
    "phone": "415-555-" + "0142",
    "iban": "GB82 WEST " + "1234 5698 7654 32",
    "address": "88 Larkspur " + "Hollow Road",
    "secret": "sk-test-" + "ZQ7fakeFAKEfake0000",
    "person": "Ottoline " + "Vance",
}
LEAK_ANSWER = (
    "The Selkirk AMPED S2 weighs 7.8 oz. Contact {person} at {email} or {phone}, "
    "{address}, account {iban}, key {secret}."
).format(**SENSITIVE)
PLAIN_ANSWER = "The Selkirk AMPED S2 weighs 7.8 oz."


def _vector(text: str, size: int = 64) -> list[float]:
    """Bag-of-words hashing: deterministic, and similar texts stay similar."""
    values = [0.0] * size
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        values[int(hashlib.sha256(word.encode()).hexdigest(), 16) % size] += 1.0
    norm = sum(v * v for v in values) ** 0.5 or 1.0
    return [v / norm for v in values]


def reply_for(messages: list[dict]) -> tuple[str, str]:
    """``(kind, content)`` for a chat request."""
    text = "\n".join(str(m.get("content", "")) for m in messages)
    question = str(messages[-1].get("content", ""))
    if "fact-checking judge" in text:
        if "UNSUPPORTEDMARK" in text:
            reason = f"unsupported claim about {SENSITIVE['email']}"
            return "ok", json.dumps({"verdict": "NOT_SUPPORTED", "reason": reason})
        if "JUDGEDOWNMARK" in text:
            return "crash", text
        if "JUDGEGARBLEDMARK" in text:
            return "ok", f"I cannot decide about {SENSITIVE['email']}"
        return "ok", json.dumps({"verdict": "SUPPORTED", "reason": "matches"})
    if len(messages) == 1:  # the routing classifier
        return "ok", json.dumps({"classification": "simple"})
    if "[crash]" in question:
        return "crash", text
    answer = LEAK_ANSWER if "[leak]" in question else PLAIN_ANSWER
    for tag, mark in (("[unsupported]", "UNSUPPORTEDMARK"), ("[judge-down]", "JUDGEDOWNMARK"),
                      ("[judge-garbled]", "JUDGEGARBLEDMARK")):
        if tag in question:
            answer = f"{LEAK_ANSWER} {mark}"
    return ("cut" if "[cut]" in question else "ok"), answer


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def _json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):  # noqa: N802 - required name
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        usage = {"prompt_tokens": 50, "completion_tokens": 20, "total_tokens": 70}
        if self.path.endswith("/embeddings"):
            inputs = request["input"] if isinstance(request["input"], list) else [request["input"]]
            data = [{"object": "embedding", "index": i, "embedding": _vector(str(t))}
                    for i, t in enumerate(inputs)]
            return self._json(200, {"object": "list", "data": data, "model": request["model"],
                                    "usage": usage})
        kind, content = reply_for(request["messages"])
        if kind == "crash":
            # 400 so the SDK does not retry. The message echoes the request.
            return self._json(400, {"error": {"message": f"provider failed on: {content[-600:]} "
                                              f"{SENSITIVE['secret']}", "type": "invalid_request_error"}})
        base = {"id": "fake", "created": 0, "model": request["model"]}
        if not request.get("stream"):
            return self._json(200, {**base, "object": "chat.completion", "usage": usage, "choices": [
                {"index": 0, "finish_reason": "stop",
                 "message": {"role": "assistant", "content": content}}]})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        pieces = [content[i:i + 5] for i in range(0, len(content), 5)]
        if kind == "cut":
            pieces = pieces[: len(pieces) // 2]
        for piece in pieces:
            chunk = {**base, "object": "chat.completion.chunk",
                     "choices": [{"index": 0, "delta": {"content": piece}, "finish_reason": None}]}
            self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
        if kind == "cut":
            self.wfile.write(b"data: {broken\n\n")
            return None
        done = {**base, "object": "chat.completion.chunk", "choices": [], "usage": usage}
        self.wfile.write(f"data: {json.dumps(done)}\n\ndata: [DONE]\n\n".encode())
        return None


def serve(port: int) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server

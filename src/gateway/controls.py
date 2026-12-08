"""Access, rate, size and spend limits, and structured errors.

Two modes, chosen by configuration:

- **Local development** (``API_KEYS`` empty): only direct requests from this
  machine are accepted. A remote or proxied caller is refused unless
  ``ALLOW_UNAUTHENTICATED=true`` is set on purpose.
- **Keyed** (``API_KEYS`` set): every protected route needs a key in
  ``X-API-Key`` or ``Authorization: Bearer``.

Limits are per process and in memory. The daily ceiling counts logged
completion costs (not embeddings) and is checked before a request starts, so
concurrent requests can overshoot it by their own cost.
"""

import hashlib
import hmac
import json
import logging
import threading
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

import openai
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from src import metrics
from src.config import settings
from src.safe_log import describe, log_failure

LOGGER = logging.getLogger(__name__)

# "testclient" is Starlette's in-process client; a network peer is always an IP.
_LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}
_FORWARDING_HEADERS = ("x-forwarded-for", "x-real-ip", "forwarded")
_WINDOW_S = 60.0
_MAX_TRACKED_CALLERS = 10_000


class ServiceError(Exception):
    def __init__(self, status: int, code: str, message: str, headers: dict | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.headers = status, code, message, headers


def _error(status: int, code: str, message: str, headers: dict | None = None, **extra):
    return JSONResponse(
        {"error": {"code": code, "message": message}, **extra}, status_code=status, headers=headers
    )


class RateLimiter:
    """Sliding one-minute window per caller."""

    def __init__(self) -> None:
        self._hits: dict[str, deque] = {}
        self._lock = threading.Lock()

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()

    def check(self, caller: str, limit: int, now: float | None = None) -> float:
        """0 if allowed, otherwise seconds until the caller may retry."""
        if limit <= 0:
            return 0.0
        now = time.monotonic() if now is None else now
        with self._lock:
            if len(self._hits) >= _MAX_TRACKED_CALLERS:
                self._hits = {k: v for k, v in self._hits.items() if v and now - v[-1] < _WINDOW_S}
            hits = self._hits.setdefault(caller, deque())
            while hits and now - hits[0] >= _WINDOW_S:
                hits.popleft()
            if len(hits) >= limit:
                return _WINDOW_S - (now - hits[0])
            hits.append(now)
            return 0.0


class DailySpend:
    """Today's (UTC) total from the cost log, read incrementally."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._key: tuple[str, str] | None = None
        self._offset = 0
        self._total = 0.0

    def today(self) -> float:
        path = Path(settings.cost_log_path)
        day = datetime.now(timezone.utc).date().isoformat()
        with self._lock:
            size = path.stat().st_size if path.exists() else 0
            if self._key != (str(path), day) or size < self._offset:
                self._key, self._offset, self._total = (str(path), day), 0, 0.0
            if size > self._offset:
                with open(path, "rb") as stream:
                    stream.seek(self._offset)
                    chunk = stream.read()
                complete = chunk.rfind(b"\n") + 1  # leave a half-written line
                for line in chunk[:complete].splitlines():
                    try:
                        record = json.loads(line)
                        if str(record["timestamp"]).startswith(day):
                            self._total += float(record["cost_usd"])
                    except (ValueError, KeyError, TypeError):
                        continue
                self._offset += complete
            return self._total


rate_limiter = RateLimiter()
daily_spend = DailySpend()


def configured_keys() -> list[str]:
    return [key.strip() for key in settings.api_keys.split(",") if key.strip()]


def _presented_key(request: Request) -> str:
    if key := request.headers.get("x-api-key"):
        return key
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    return value.strip() if scheme.lower() == "bearer" else ""


def _limit(caller: str) -> None:
    if wait := rate_limiter.check(caller, settings.rate_limit_per_minute):
        metrics.increment("rate_limited")
        raise ServiceError(
            429, "rate_limited", "Too many requests. Try again shortly.",
            {"Retry-After": str(int(wait) + 1)},
        )


def require_access(request: Request) -> None:
    """FastAPI dependency: authenticate, then rate limit."""
    host = request.client.host if request.client else ""
    keys = configured_keys()
    if keys:
        presented = _presented_key(request).encode()
        # Compare against every key so timing does not reveal which one matched.
        matched = [hmac.compare_digest(presented, key.encode()) for key in keys]
        if not any(matched):
            _limit(f"anonymous:{host}")  # slows key guessing
            metrics.increment("auth_failures")
            raise ServiceError(
                401, "unauthorized", "A valid API key is required.", {"WWW-Authenticate": "Bearer"}
            )
        _limit("key:" + hashlib.sha256(presented).hexdigest()[:12])
        return
    if not settings.allow_unauthenticated:
        proxied = any(header in request.headers for header in _FORWARDING_HEADERS)
        if host not in _LOCAL_HOSTS or proxied:
            metrics.increment("auth_failures")
            raise ServiceError(
                403, "authentication_not_configured",
                "Remote access is disabled. The operator must set API_KEYS.",
            )
    _limit(f"anonymous:{host}")


def require_budget() -> None:
    """Call before any paid work."""
    limit = settings.daily_cost_limit_usd
    if limit > 0 and daily_spend.today() >= limit:
        metrics.increment("budget_refusals")
        raise ServiceError(
            429, "daily_cost_limit",
            "The daily spend limit is reached. Catalog list and comparison questions still work.",
        )


class BodyLimitMiddleware:
    """Reject oversized request bodies before they are parsed."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or settings.max_request_bytes <= 0:
            return await self.app(scope, receive, send)
        limit = settings.max_request_bytes
        too_large = _error(413, "request_too_large", f"Request bodies are limited to {limit} bytes.")
        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > limit:
            return await too_large(scope, receive, send)
        # The header can be absent or wrong (chunked uploads), so count too.
        buffered, size = [], 0
        while True:
            message = await receive()
            buffered.append(message)
            size += len(message.get("body", b""))
            if size > limit:
                return await too_large(scope, receive, send)
            if message["type"] != "http.request" or not message.get("more_body"):
                break

        async def replay():
            return buffered.pop(0) if buffered else await receive()

        return await self.app(scope, replay, send)


class SafeErrorMiddleware:
    """Turn an unexpected error into a generic 500 without logging its message.

    An ``exception_handler(Exception)`` is not enough: Starlette re-raises after
    it, and the server then logs the full traceback, message included.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        started = False

        async def tracked(message):
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self.app(scope, receive, tracked)
        except Exception as exc:
            log_failure(LOGGER, logging.ERROR, "Unhandled error", exc)
            metrics.increment("internal_errors")
            if not started:
                response = _error(500, "internal_error", "The request could not be completed.")
                await response(scope, receive, send)


def install(app: FastAPI) -> None:
    """Add the body limit and structured error responses to ``app``."""
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(SafeErrorMiddleware)

    @app.exception_handler(ServiceError)
    async def service_error(_: Request, exc: ServiceError):
        return _error(exc.status, exc.code, exc.message, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, exc: RequestValidationError):
        # Never echo the submitted values back: they may contain personal data.
        detail = [{k: e[k] for k in ("loc", "msg", "type") if k in e} for e in exc.errors()]
        return _error(422, "invalid_request", "The request body is not valid.", detail=detail)

    @app.exception_handler(openai.OpenAIError)
    async def upstream(_: Request, exc: openai.OpenAIError):
        LOGGER.warning("Model provider call failed: %s", describe(exc))
        metrics.increment("upstream_errors")
        return _error(502, "upstream_error", "The model provider could not complete the request.")

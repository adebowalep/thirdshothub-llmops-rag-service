"""Process-local counters for events that would otherwise be silent.

Fail-open checks, classifier fallbacks and stream errors keep the service
answering, so nothing in the response tells an operator they happened. These
counters make them visible at ``GET /metrics``. They reset on restart and are
not shared between processes.
"""

import threading
from collections import Counter

_lock = threading.Lock()
_counts: Counter[str] = Counter()


def increment(name: str) -> None:
    with _lock:
        _counts[name] += 1


def snapshot() -> dict[str, int]:
    with _lock:
        return dict(sorted(_counts.items()))


def reset() -> None:
    with _lock:
        _counts.clear()

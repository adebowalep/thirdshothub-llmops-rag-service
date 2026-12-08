"""Failure logging that never copies request or model text.

Exception messages from SDKs and parsers can quote the prompt, the answer or a
header, so only the exception type, an HTTP status and the code locations are
written.
"""

import logging
import traceback


def describe(exc: BaseException) -> str:
    status = getattr(exc, "status_code", None)
    suffix = f" status={status}" if isinstance(status, int) else ""
    return f"{type(exc).__name__}{suffix}"


def log_failure(logger: logging.Logger, level: int, message: str, exc: BaseException) -> None:
    # format_tb lists files, lines and source code; it holds no runtime values.
    frames = "".join(traceback.format_tb(exc.__traceback__))
    write = getattr(logger, logging.getLevelName(level).lower())
    write("%s: %s\n%s", message, describe(exc), frames.rstrip())


def quiet_ml_loggers() -> None:
    """LLM Guard logs through structlog, at DEBUG by default, including findings."""
    try:
        import structlog

        structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.ERROR))
    except ImportError:  # not installed in lightweight test environments
        pass

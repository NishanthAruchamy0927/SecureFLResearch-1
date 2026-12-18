"""Secret redaction for every log line, error message and API response.

Known secret values are registered at start-up (the configured API key) and replaced
wherever they appear; key-shaped strings and auth headers are masked by pattern even if
they were never registered.
"""

from __future__ import annotations

import logging
import re
import threading
from typing import Any

MASK = "[REDACTED]"
_PATTERNS = [
    re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"AIza[0-9A-Za-z_\-]{20,}"),
    re.compile(r"(?i)(x-goog-api-key\s*[:=]\s*)[^\s,;'\"]+"),
    re.compile(r"(?i)(gemini_api_key\s*[:=]\s*)[^\s,;'\"]+"),
    re.compile(r"(?i)([?&]key=)[^\s&'\"]+"),
    re.compile(r"(?i)(x-api-key\s*[:=]\s*)[^\s,;'\"]+"),
    re.compile(r"(?i)(authorization\s*[:=]\s*(bearer\s+)?)[^\s,;'\"]+"),
    re.compile(r"(?i)(anthropic_api_key\s*[:=]\s*)[^\s,;'\"]+"),
    re.compile(r"(?i)(\"?api_key\"?\s*[:=]\s*\"?)[^\s,;'\"]+"),
]
_lock = threading.Lock()
_secrets: set[str] = set()


def register_secret(value: str | None) -> None:
    if value and len(value) >= 8:
        with _lock:
            _secrets.add(value)


def redact(text: Any) -> str:
    out = str(text)
    with _lock:
        secrets = sorted(_secrets, key=len, reverse=True)
    for secret in secrets:
        out = out.replace(secret, MASK)
    for pattern in _PATTERNS:
        if pattern.groups:
            out = pattern.sub(lambda m: m.group(1) + MASK, out)
        else:
            out = pattern.sub(MASK, out)
    return out


def redact_obj(value: Any, depth: int = 0) -> Any:
    if depth > 8:
        return "…"
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {k: redact_obj(v, depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_obj(v, depth + 1) for v in value]
    return value


class RedactingFilter(logging.Filter):
    """Logging filter: redacts the message template and every argument in place.

    Arguments are redacted individually (not merged into the message) so formatters that
    read ``record.args`` themselves, such as uvicorn's access log, keep working.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(redact(a) if isinstance(a, str) else a for a in record.args)
        elif isinstance(record.args, dict):
            record.args = {k: redact(v) if isinstance(v, str) else v
                           for k, v in record.args.items()}
        return True


def install_log_redaction(*logger_names: str) -> None:
    names = logger_names or ("", "uvicorn", "uvicorn.error", "uvicorn.access", "anthropic",
                             "google_genai", "google", "httpx", "httpx2", "fastapi")
    for name in names:
        logger = logging.getLogger(name)
        if not any(isinstance(f, RedactingFilter) for f in logger.filters):
            logger.addFilter(RedactingFilter())
        for handler in logger.handlers:
            if not any(isinstance(f, RedactingFilter) for f in handler.filters):
                handler.addFilter(RedactingFilter())

"""Append-only JSONL audit log of tool calls, stored in the extension's data dir."""

from __future__ import annotations

import json
import os
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_MAX_STRING = 300


def _redact(value: Any, depth: int = 0) -> Any:
    """Bound the size of logged arguments; never log more than a summary of big inputs."""
    if depth > 4:
        return "…"
    if isinstance(value, str):
        return value if len(value) <= _MAX_STRING else value[:_MAX_STRING] + "…"
    if isinstance(value, dict):
        items = list(value.items())[:50]
        return {str(k)[:100]: _redact(v, depth + 1) for k, v in items}
    if isinstance(value, (list, tuple)):
        return [_redact(v, depth + 1) for v in list(value)[:50]]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return repr(value)[:_MAX_STRING]


class AuditLog:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()

    def record(self, entry: dict[str, Any]) -> None:
        line = {
            "ts_utc": datetime.now(UTC).isoformat(),
            **{k: _redact(v) for k, v in entry.items()},
        }
        data = json.dumps(line, ensure_ascii=False, sort_keys=True) + "\n"
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())

    def read_all(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        with open(self.path, encoding="utf-8") as handle:
            return [json.loads(line) for line in handle if line.strip()]

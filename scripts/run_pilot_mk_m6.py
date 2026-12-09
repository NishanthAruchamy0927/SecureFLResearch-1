"""Execute the eight Multi-Krum m=6 pilot configs in configs/pilot_mk_m6/.

Verifies every config against configs/pilot_mk_m6/manifest.json before running,
runs each config in a fresh subprocess, and writes one log row per attempt to
reports/PILOT_MK_M6_RUN_LOG.csv. It never edits a config.
"""
from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIGS = ROOT / "configs" / "pilot_mk_m6"
OUTPUT = ROOT / "reports" / "PILOT_MK_M6_RUN_LOG.csv"


def manifest_match(path: Path, digest: str) -> str | None:
    """Return which byte encoding of ``path`` matches ``digest``, or None.

    The manifest was written on Windows with ``Path.write_text`` (CRLF), but the
    repository checks text out as LF (.gitattributes ``eol=lf``). Both encodings
    of the same text are accepted; any other difference is rejected.
    """
    raw = path.read_bytes()
    lf = raw.replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() == digest:
        return "raw"
    if hashlib.sha256(lf.replace(b"\n", b"\r\n")).hexdigest() == digest:
        return "crlf"
    if hashlib.sha256(lf).hexdigest() == digest:
        return "lf"
    return None


def main() -> int:
    manifest = json.loads((CONFIGS / "manifest.json").read_text(encoding="utf-8"))
    expected = {entry["file"]: entry["sha256"] for entry in manifest["configs"]}
    encodings = {}
    for name, digest in expected.items():
        encodings[name] = manifest_match(CONFIGS / name, digest)
        if encodings[name] is None:
            raise SystemExit(f"Config hash mismatch for {name}: expected {digest}")

    rows = []
    failures = 0
    for index, name in enumerate(sorted(expected), start=1):
        path = CONFIGS / name
        started = time.monotonic()
        timestamp = datetime.now(timezone.utc).isoformat()
        result = subprocess.run(
            [sys.executable, "-m", "securefl.cli", "run", "--config", str(path)],
            cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
        lines = result.stdout.strip().splitlines()
        row = {
            "index": index,
            "total": len(expected),
            "config": name,
            "manifest_sha256": expected[name],
            "manifest_match_encoding": encodings[name],
            "started_at_utc": timestamp,
            "runtime_seconds": round(time.monotonic() - started, 3),
            "return_code": result.returncode,
            "output": lines[-1] if lines else "",
        }
        rows.append(row)
        print(json.dumps(row), flush=True)
        if result.returncode != 0:
            failures += 1
            print(result.stdout, file=sys.stderr)

    with OUTPUT.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())

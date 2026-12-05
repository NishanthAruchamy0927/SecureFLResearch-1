from __future__ import annotations

import csv
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIGS = ROOT / "configs" / "pilot"
OUTPUT = ROOT / "reports" / "PILOT_RUN_LOG.csv"


def main() -> None:
    paths = sorted(CONFIGS.glob("*.yaml"))
    if not paths:
        raise RuntimeError("No pilot configs found")

    rows = []
    for index, path in enumerate(paths, start=1):
        started = time.monotonic()
        timestamp = datetime.now(timezone.utc).isoformat()
        result = subprocess.run(
            [sys.executable, "-m", "securefl.cli", "run", "--config", str(path)],
            cwd=ROOT,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        runtime = round(time.monotonic() - started, 3)
        row = {
            "index": index,
            "total": len(paths),
            "config": path.name,
            "started_at_utc": timestamp,
            "runtime_seconds": runtime,
            "return_code": result.returncode,
            "output": (result.stdout.strip().splitlines()[-1] if result.stdout.strip() else ""),
        }
        rows.append(row)
        print(json.dumps(row), flush=True)
        if result.returncode != 0:
            print(result.stdout, file=sys.stderr)

    with OUTPUT.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()

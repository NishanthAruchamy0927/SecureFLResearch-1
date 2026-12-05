from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    commands = [
        [sys.executable, "scripts/create_source_manifest.py"],
        [sys.executable, "scripts/run_verified_statistical_analysis.py"],
    ]
    for command in commands:
        result = subprocess.run(command, cwd=ROOT, text=True)
        if result.returncode != 0:
            raise SystemExit(result.returncode)

    for relative in (
        "reports/final_verified_metrics_4seeds.csv",
        "reports/final_verified_krum_scores_4seeds.csv",
        "reports/verified_paired_statistics.csv",
        "reports/STATISTICAL_ANALYSIS.md",
        "reports/SOURCE_REVISION_MANIFEST.json",
    ):
        path = ROOT / relative
        print(f"{sha256(path)}  {relative}" if path.is_file() else f"MISSING  {relative}")


if __name__ == "__main__":
    main()

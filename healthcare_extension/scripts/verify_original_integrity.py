"""Verify that the original SecureFLResearch project is unchanged.

Read-only. Stdlib only. Checks:
  1. every file hash against healthcare_docs/ORIGINAL_SHA256_MANIFEST.json
     (no added, removed or changed files outside the excluded cache/venv folders);
  2. `git status --porcelain` in the original repo is empty and HEAD is unchanged;
  3. optionally (--provenance) the original's own provenance gate, run with the
     original's venv in --verify mode (read-only);
  4. optionally (--tests) the original test suite, without writing a pytest cache.

Usage:
  python scripts/verify_original_integrity.py [--root D:\\SecureFLResearch-main] [--provenance] [--tests]
Exit code 0 only if every requested check passes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
DEFAULT_MANIFEST = HERE.parents[2] / "healthcare_docs" / "ORIGINAL_SHA256_MANIFEST.json"


def hash_tree(root: Path, excluded: set[str]) -> dict[str, str]:
    current: dict[str, str] = {}
    for directory, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in excluded)
        for name in sorted(names):
            path = Path(directory) / name
            current[path.relative_to(root).as_posix()] = hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
    return current


def aggregate(files: dict[str, str]) -> str:
    text = "".join(f"{p}\0{files[p]}\n" for p in sorted(files))
    return hashlib.sha256(text.encode()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=None)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--provenance", action="store_true")
    parser.add_argument("--tests", action="store_true")
    args = parser.parse_args()

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    root = (args.root or Path(manifest["root"])).resolve()
    expected = {e["path"]: e["sha256"] for e in manifest["files"]}
    current = hash_tree(root, set(manifest["excluded_dirs"]))

    added = sorted(current.keys() - expected.keys())
    removed = sorted(expected.keys() - current.keys())
    changed = sorted(p for p in expected.keys() & current.keys() if expected[p] != current[p])
    report: dict = {
        "root": str(root),
        "expected_file_count": len(expected),
        "current_file_count": len(current),
        "expected_aggregate_sha256": manifest["aggregate_sha256"],
        "current_aggregate_sha256": aggregate(current),
        "added": added,
        "removed": removed,
        "changed": changed,
    }
    ok = not (added or removed or changed)

    def git(*a: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", *a], cwd=root, capture_output=True, text=True, check=False)

    status = git("status", "--porcelain").stdout.strip()
    head = git("rev-parse", "HEAD").stdout.strip()
    report["git_status_clean"] = status == ""
    report["git_status"] = status.splitlines()
    report["git_head"] = head
    report["git_head_matches"] = head == manifest["git_head"]
    ok = ok and report["git_status_clean"] and report["git_head_matches"]

    original_python = root / ".venv" / "Scripts" / "python.exe"
    if not original_python.exists():
        original_python = root / ".venv" / "bin" / "python"
    if args.provenance:
        proc = subprocess.run(
            [str(original_python), "scripts/create_source_manifest.py", "--verify"],
            cwd=root, capture_output=True, text=True, check=False,
        )
        try:
            result = json.loads(proc.stdout)
            report["provenance"] = {k: result.get(k) for k in ("valid", "file_count", "errors")}
            ok = ok and bool(result.get("valid"))
        except json.JSONDecodeError:
            report["provenance"] = {"valid": False, "error": proc.stderr[-2000:]}
            ok = False
    if args.tests:
        proc = subprocess.run(
            [str(original_python), "-m", "pytest", "-q", "-p", "no:cacheprovider"],
            cwd=root, capture_output=True, text=True, check=False,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        )
        tail = [line for line in proc.stdout.splitlines() if line.strip()][-1:]
        report["original_tests"] = {"returncode": proc.returncode, "summary": tail}
        ok = ok and proc.returncode == 0

    report["ok"] = ok
    print(json.dumps(report, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

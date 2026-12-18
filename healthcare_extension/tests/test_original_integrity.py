"""The original project still matches the Stage 0 SHA-256 manifest (hashes + git)."""

import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve()
MANIFEST = HERE.parents[2] / "healthcare_docs" / "ORIGINAL_SHA256_MANIFEST.json"
SCRIPT = HERE.parents[1] / "scripts" / "verify_original_integrity.py"


def _load_script():
    spec = importlib.util.spec_from_file_location("verify_original_integrity", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_original_hashes_unchanged(real_root):
    script = _load_script()
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    current = script.hash_tree(real_root, set(manifest["excluded_dirs"]))
    expected = {e["path"]: e["sha256"] for e in manifest["files"]}
    assert sorted(current.keys() - expected.keys()) == []
    assert sorted(expected.keys() - current.keys()) == []
    assert [p for p in expected if expected[p] != current[p]] == []
    assert script.aggregate(current) == manifest["aggregate_sha256"]

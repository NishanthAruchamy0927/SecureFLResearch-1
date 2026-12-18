"""No network, no subprocesses, no writes to the original project; audit trail."""

import json
import socket
import subprocess
from pathlib import Path

import pytest

from securefl_agent.tools import TOOL_SPECS, ToolRegistry
from securefl_agent.tools.base import ToolSpec

ALL_CALLS = [
    ("get_project_status", {}),
    ("get_experiment_results", {"experiment": "E1-4_iid", "limit": 3}),
    ("compare_aggregation_algorithms", {"experiment": "E1-4_iid", "attack": "scale"}),
    ("analyse_model_metrics", {"run": "v2_iid_krum_scale_s43"}),
    ("analyse_malicious_client_impact", {"attack": "label_flip", "evaluation_only_ground_truth": True}),
    ("retrieve_research_documents", {"query": "Krum f_assumed"}),
    ("search_experiment_logs", {"query": "completed"}),
    ("generate_experiment_summary", {"experiment": "E7a_fraction"}),
    ("propose_experiment_configuration", {"aggregator": "fedavg"}),
    ("validate_experiment_configuration", {"config": {"run": {}}}),
    ("generate_research_report", {"sections": ["summary", "provenance"]}),
]


def _snapshot(root: Path) -> dict[str, tuple[int, int]]:
    out = {}
    for path in root.rglob("*"):
        if ".git" in path.parts or ".venv" in path.parts or "node_modules" in path.parts:
            continue
        if path.is_file():
            st = path.stat()
            out[path.relative_to(root).as_posix()] = (st.st_size, st.st_mtime_ns)
    return out


def test_tools_make_no_network_or_subprocess_calls(registry, monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError("network or subprocess access attempted")

    monkeypatch.setattr(socket, "socket", deny)
    monkeypatch.setattr(socket, "create_connection", deny)
    monkeypatch.setattr(subprocess, "Popen", deny)
    monkeypatch.setattr(subprocess, "run", deny)
    for tool, args in ALL_CALLS:
        r = registry.invoke(tool, args)
        assert r.error is None or r.error["type"] != "internal_error", (tool, r.error)


def test_tools_write_nothing_into_the_original_project(registry, real_root):
    before = _snapshot(real_root)
    for tool, args in ALL_CALLS:
        registry.invoke(tool, args)
    assert _snapshot(real_root) == before


def test_audit_log_records_every_call(registry):
    for tool, args in ALL_CALLS:
        registry.invoke(tool, args)
    registry.invoke("not_a_tool", {})
    registry.invoke("get_experiment_results", {"bogus": True})
    entries = registry.audit.read_all()
    assert [e["tool"] for e in entries] == [t for t, _ in ALL_CALLS] + [
        "not_a_tool", "get_experiment_results"]
    assert entries[-2]["error_type"] == "unknown_tool"
    assert entries[-1]["error_type"] == "invalid_arguments"
    assert all(len(e["call_id"]) == 32 and e["actor"] == "local" for e in entries)
    ok = [e for e in entries if e["ok"]]
    assert ok and all(e["sources"] for e in ok if e["tool"] != "validate_experiment_configuration")


def test_audit_log_lives_outside_the_original(registry, real_root):
    registry.invoke("get_project_status", {"include_provenance_check": False})
    assert real_root not in registry.audit.path.resolve().parents
    line = registry.audit.path.read_text(encoding="utf-8").splitlines()[-1]
    assert json.loads(line)["tool"] == "get_project_status"


def test_audit_log_bounds_argument_size(registry):
    registry.invoke("retrieve_research_documents", {"query": "k" * 450})
    logged = registry.audit.read_all()[-1]["arguments"]["query"]
    assert len(logged) <= 301


def test_registry_refuses_state_changing_tools(registry):
    spec = ToolSpec("run_experiment", "x", TOOL_SPECS[0].input_model, lambda c, p: None,
                    read_only=False)
    with pytest.raises(ValueError):
        ToolRegistry(registry.sandbox, registry.audit).register(spec)


def test_no_tool_named_for_execution_or_writing():
    names = {spec.name for spec in TOOL_SPECS}
    assert not {n for n in names if any(w in n for w in ("run_", "execute", "write", "delete",
                                                         "shell", "command"))}


def test_original_module_loading_writes_no_bytecode(real_root):
    from securefl_agent.original import load_original_module

    pycache = real_root / "src" / "securefl" / "__pycache__"
    before = sorted((p.name, p.stat().st_mtime_ns) for p in pycache.glob("*")) if pycache.exists() else []
    load_original_module(real_root, "validation")
    load_original_module(real_root, "provenance")
    after = sorted((p.name, p.stat().st_mtime_ns) for p in pycache.glob("*")) if pycache.exists() else []
    assert before == after
    with pytest.raises(ValueError):
        load_original_module(real_root, "api")

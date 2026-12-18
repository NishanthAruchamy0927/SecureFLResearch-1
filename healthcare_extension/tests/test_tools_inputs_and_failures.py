"""Malformed input, missing files and invalid data are reported, never raised."""

from pathlib import Path

import pytest
from conftest import make_registry


@pytest.mark.parametrize("tool,args", [
    ("get_project_status", {"unexpected": 1}),
    ("get_experiment_results", {"experiment": "E99"}),
    ("get_experiment_results", {"run": "../../etc/passwd"}),
    ("get_experiment_results", {"run": "a; rm -rf /"}),
    ("get_experiment_results", {"seed": -1}),
    ("get_experiment_results", {"limit": 10_000}),
    ("compare_aggregation_algorithms", {"metric": "auc"}),
    ("analyse_model_metrics", {}),
    ("analyse_model_metrics", {"run": "x", "drop_threshold_pp": -1}),
    ("analyse_malicious_client_impact", {"attack": "none"}),
    ("retrieve_research_documents", {"query": ""}),
    ("retrieve_research_documents", {"query": "the of and"}),
    ("retrieve_research_documents", {"query": "x" * 501}),
    ("retrieve_research_documents", {"query": "krum", "top_k": 0}),
    ("search_experiment_logs", {"query": "a"}),
    ("search_experiment_logs", {"query": "ok", "logs": ["/etc/passwd"]}),
    ("generate_experiment_summary", {"experiment": None}),
    ("propose_experiment_configuration", {"aggregator": "krum", "malicious_fraction": 0.9}),
    ("propose_experiment_configuration", {"aggregator": "median"}),
    ("validate_experiment_configuration", {"config": "not a dict"}),
    ("validate_experiment_configuration", {"config": {"a": {"b": {"c": {"d": {"e": {"f": {"g": 1}}}}}}}}),
    ("generate_research_report", {"format": "pdf"}),
    ("generate_research_report", {"experiments": []}),
])
def test_invalid_arguments_rejected(registry, tool, args):
    r = registry.invoke(tool, args)
    assert not r.ok and r.error["type"] == "invalid_arguments", (tool, r.error)
    assert r.data is None and r.sources == []


@pytest.mark.parametrize("arguments", [None, [], "x", 5])
def test_non_object_arguments(registry, arguments):
    r = registry.invoke("get_experiment_results", arguments)
    assert r.ok if arguments is None else (not r.ok and r.error["type"] == "invalid_arguments")


def test_unknown_tool(registry):
    r = registry.invoke("run_shell", {"cmd": "dir"})
    assert not r.ok and r.error["type"] == "unknown_tool"


def test_oversized_arguments(registry):
    r = registry.invoke("validate_experiment_configuration", {"config": {"x": "y" * 70_000}})
    assert not r.ok and r.error["type"] == "invalid_arguments"


def test_unknown_run_is_data_unavailable(registry):
    r = registry.invoke("analyse_model_metrics", {"run": "v2_iid_krum_scale_s999"})
    assert not r.ok and r.error["type"] == "data_unavailable"


# ------------------------------------------------------------ missing / corrupt files
def test_missing_final_results(mini_project: Path, tmp_path: Path):
    (mini_project / "FINAL_RESULTS.csv").unlink()
    registry = make_registry(mini_project, tmp_path)
    for tool, args in [("get_experiment_results", {}), ("get_project_status", {}),
                       ("generate_experiment_summary", {"experiment": "E1-4_iid"})]:
        r = registry.invoke(tool, args)
        assert not r.ok and r.error["type"] == "data_unavailable", tool


def test_missing_run_metrics(mini_project: Path, tmp_path: Path):
    (mini_project / "results_v2/v2_iid_fedavg_scale_s43/metrics.csv").unlink()
    r = make_registry(mini_project, tmp_path).invoke("analyse_model_metrics",
                                                     {"run": "v2_iid_fedavg_scale_s43"})
    assert not r.ok and r.error["type"] == "data_unavailable"
    assert "metrics.csv" in r.error["message"]


def test_missing_optional_status_files_degrade_gracefully(mini_project: Path, tmp_path: Path):
    r = make_registry(mini_project, tmp_path).invoke(
        "get_project_status", {"include_provenance_check": False})
    assert r.ok
    assert r.data["independent_verification"]["available"] is False
    assert any("independent_verification" in w for w in r.warnings)


def test_missing_log_files(mini_project: Path, tmp_path: Path):
    r = make_registry(mini_project, tmp_path).invoke(
        "search_experiment_logs", {"query": "x1", "logs": ["campaign_console"]})
    assert not r.ok and r.error["type"] == "data_unavailable"


@pytest.mark.parametrize("corruption,expected", [
    (lambda t: t.replace("test_accuracy", "acc", 1), "missing required column"),
    (lambda t: t.replace(",0.9452,", ",not_a_number,", 1), "not a number"),
    (lambda t: t.replace(",0.9452,", ",nan,", 1), "not finite"),
    (lambda t: t.replace("v2_iid_fedavg_clean_s43", "../escape", 1), "invalid run name"),
    (lambda t: t.splitlines()[0] + "\n", "no data rows"),
    (lambda t: t + "a,b\n", "wrong number of fields"),
])
def test_corrupt_final_results(mini_project: Path, tmp_path: Path, corruption, expected):
    path = mini_project / "FINAL_RESULTS.csv"
    path.write_text(corruption(path.read_text(encoding="utf-8")), encoding="utf-8")
    r = make_registry(mini_project, tmp_path).invoke("get_experiment_results", {})
    assert not r.ok and r.error["type"] == "data_invalid"
    assert expected in r.error["message"]


def test_corrupt_json_record(mini_project: Path, tmp_path: Path):
    (mini_project / "results_v2/v2_iid_fedavg_scale_s43/summary.json").write_text("{bad")
    r = make_registry(mini_project, tmp_path).invoke(
        "get_experiment_results", {"run": "v2_iid_fedavg_scale_s43", "include_run_record": True})
    assert not r.ok and r.error["type"] == "data_invalid"


def test_inconsistent_metrics_are_detected(mini_project: Path, tmp_path: Path):
    path = mini_project / "results_v2/v2_iid_fedavg_scale_s43/metrics.csv"
    lines = path.read_text(encoding="utf-8").splitlines()
    fields = lines[-1].split(",")
    fields[2] = "0.5"  # last-round accuracy no longer equals FINAL_RESULTS.csv
    lines[-1] = ",".join(fields)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    r = make_registry(mini_project, tmp_path).invoke(
        "analyse_model_metrics", {"run": "v2_iid_fedavg_scale_s43", "compare_to_clean": False})
    assert r.ok
    assert any(w.startswith("INCONSISTENCY") for w in r.warnings)


def test_internal_errors_do_not_leak_tracebacks(registry, monkeypatch):
    from securefl_agent import data as data_module

    def boom(self):
        raise RuntimeError("secret internal detail C:\\path")

    monkeypatch.setattr(data_module.ResearchData, "final_results", boom)
    r = registry.invoke("get_experiment_results", {})
    assert not r.ok and r.error["type"] == "internal_error"
    assert "secret" not in r.error["message"]

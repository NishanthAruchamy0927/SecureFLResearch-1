"""All 11 tools against the real project, including numerical accuracy checks.

Expected numbers are taken from the original project's published release tables and
are recomputed independently here from raw rows of FINAL_RESULTS.csv / metrics.csv.
"""

import csv
import io
from pathlib import Path

import pytest

from securefl_agent.tools import TOOL_SPECS


def _rows(real_root: Path, name: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO((real_root / name).read_text(encoding="utf-8-sig"))))


def _assert_sourced(result):
    assert result.ok, result.error
    assert result.sources, "every successful tool call must cite its source files"
    for s in result.sources:
        assert len(s.sha256) == 64 and not s.path.startswith(("/", ".."))


def test_registry_has_exactly_the_12_tools(registry):
    assert registry.names == [
        "get_project_status", "get_experiment_results", "compare_aggregation_algorithms",
        "analyse_model_metrics", "analyse_malicious_client_impact",
        "retrieve_research_documents", "search_experiment_logs", "generate_experiment_summary",
        "propose_experiment_configuration", "validate_experiment_configuration",
        "generate_research_report", "search_knowledge_base",
    ]
    assert all(spec.read_only for spec in TOOL_SPECS)
    for schema in registry.schemas():
        assert schema["input_schema"]["type"] == "object"
        assert schema["input_schema"].get("additionalProperties") is False


# ---------------------------------------------------------------- 1
def test_get_project_status(registry):
    r = registry.invoke("get_project_status", {})
    _assert_sourced(r)
    d = r.data
    assert d["release_runs"]["total"] == 314
    assert d["release_runs"]["by_experiment"]["E1-4_iid"] == 120
    assert d["dataset"]["name"] == "mnist"
    assert d["independent_verification"]["all_passed"] is True
    assert d["provenance_gate"]["valid"] is True
    assert d["provenance_gate"]["file_count"] == 567
    assert d["campaign"]["runs_not_completed"] == 0


# ---------------------------------------------------------------- 2
def test_get_experiment_results_filters_and_cites(registry, real_root):
    r = registry.invoke("get_experiment_results",
                        {"experiment": "E1-4_iid", "aggregator": "fedavg", "attack": "scale"})
    _assert_sourced(r)
    raw = [x for x in _rows(real_root, "FINAL_RESULTS.csv")
           if x["experiment"] == "E1-4_iid" and x["aggregator"] == "fedavg" and x["attack"] == "scale"]
    assert r.data["matching_runs"] == len(raw) == 10
    by_run = {x["run"]: float(x["test_accuracy"]) for x in raw}
    for run in r.data["runs"]:
        assert run["test_accuracy"] == by_run[run["run"]]
        assert run["source"].startswith("FINAL_RESULTS.csv#L")


def test_get_experiment_results_run_record_hides_attacker_ids(registry):
    r = registry.invoke("get_experiment_results",
                        {"run": "v2_iid_krum_scale_s43", "include_run_record": True})
    _assert_sourced(r)
    record = r.data["run_record"]
    assert record["status"] == "completed"
    assert record["final_metrics"]["accuracy"] == 0.9385
    assert "designated_malicious_clients" not in record
    assert "malicious_clients" not in str(r.data["runs"][0].keys())


# ---------------------------------------------------------------- 3
def test_compare_reproduces_confirmatory_table(registry, real_root):
    r = registry.invoke("compare_aggregation_algorithms", {"experiment": "E1-4_iid"})
    _assert_sourced(r)
    cc = r.data["release_cross_check"]
    assert cc["family_size_for_holm"] == 12
    assert len(cc["checks"]) == 12 and not cc["mismatches"]
    published = {(x["attack"], x["contrast"]): x for x in _rows(real_root, "AGGREGATOR_COMPARISON.csv")}
    for check in cc["checks"]:
        pub = published[(check["attack"], check["contrast"])]
        assert check["recomputed"]["mean_diff_pp"] == pytest.approx(float(pub["mean_diff_pp"]), abs=6e-4)
        assert check["recomputed"]["p_holm"] == pytest.approx(float(pub["p_holm"]), abs=6e-7)
        assert check["recomputed"]["significant_holm_0_05"] == (pub["significant_holm_0_05"] == "True")


def test_compare_mean_diff_from_raw_rows(registry, real_root):
    raw = _rows(real_root, "FINAL_RESULTS.csv")
    pick = {(x["aggregator"], int(x["seed"])): float(x["test_accuracy"]) for x in raw
            if x["experiment"] == "E1-4_iid" and x["attack"] == "scale"}
    seeds = sorted(s for a, s in pick if a == "krum")
    expected = sum((pick[("krum", s)] - pick[("fedavg", s)]) * 100 for s in seeds) / len(seeds)
    r = registry.invoke("compare_aggregation_algorithms",
                        {"experiment": "E1-4_iid", "attack": "scale"})
    contrast = next(c for c in r.data["groups"][0]["contrasts"] if c["contrast"] == "Krum − FedAvg")
    assert contrast["mean_diff_pp"] == pytest.approx(expected, abs=1e-6)
    assert contrast["mean_diff_pp"] == pytest.approx(63.903, abs=6e-4)  # AGGREGATOR_COMPARISON.csv
    assert contrast["p_exact_signflip"] == pytest.approx(2 / 1024)


def test_compare_exploratory_experiment_is_labelled(registry):
    r = registry.invoke("compare_aggregation_algorithms", {"experiment": "E7b_m"})
    assert r.ok and "release_cross_check" not in r.data
    assert any("exploratory" in n for n in r.notes)
    labels = {c["contrast"] for g in r.data["groups"] for c in g["contrasts"]}
    assert labels == {"Multi-Krum (m=4) − Multi-Krum (m=2)"}


def test_compare_macro_f1(registry):
    r = registry.invoke("compare_aggregation_algorithms",
                        {"experiment": "E5_noniid", "metric": "macro_f1", "attack": "none"})
    assert r.ok and r.data["metric"] == "macro_f1"


# ---------------------------------------------------------------- 4
def test_analyse_model_metrics_against_raw_csv(registry, real_root):
    run = "v2_iid_fedavg_scale_s43"
    raw = _rows(real_root, f"results_v2/{run}/metrics.csv")
    r = registry.invoke("analyse_model_metrics", {"run": run})
    _assert_sourced(r)
    acc = [float(x["accuracy"]) for x in raw]
    assert r.data["final"]["accuracy_pct"] == pytest.approx(acc[-1] * 100)
    assert r.data["best"]["accuracy_pct"] == pytest.approx(max(acc) * 100)
    expected_drops = [int(raw[i]["round"]) for i in range(1, len(acc)) if (acc[i - 1] - acc[i]) * 100 >= 1.0]
    assert [d["round"] for d in r.data["accuracy_drops"]] == expected_drops
    clean = next(x for x in _rows(real_root, "FINAL_RESULTS.csv") if x["run"] == "v2_iid_fedavg_clean_s43")
    assert r.data["vs_matched_clean_run"]["accuracy_degradation_pp"] == pytest.approx(
        (float(clean["test_accuracy"]) - acc[-1]) * 100, abs=1e-6)
    assert not [a for a in r.data["anomalies"] if a.startswith("INCONSISTENCY")]
    assert any("below the best round" in a for a in r.data["anomalies"])


def test_analyse_model_metrics_clean_run_converges(registry):
    r = registry.invoke("analyse_model_metrics", {"run": "v2_iid_multi_krum_clean_s43"})
    assert r.ok and r.data["final"]["accuracy_pct"] > 90
    assert "vs_matched_clean_run" not in r.data


# ---------------------------------------------------------------- 5
def test_malicious_impact_matches_attack_analysis(registry, real_root):
    r = registry.invoke("analyse_malicious_client_impact", {"attack": "scale"})
    _assert_sourced(r)
    published = {x["aggregator"]: x for x in _rows(real_root, "ATTACK_ANALYSIS.csv")
                 if x["experiment"] == "E1-4_iid" and x["attack"] == "scale"}
    for entry in r.data["impact"]:
        pub = published[entry["aggregator"]]
        assert entry["release_cross_check"]["matches"] is True
        deg = entry["degradation_vs_clean_pp"]["accuracy"]["mean_diff_pp"]
        assert deg == pytest.approx(float(pub["degradation_vs_own_clean_pp"]), abs=6e-4)
        assert entry["f_assumed_given_to_aggregator"] == 2
    assert "client_selection" not in r.data  # ground truth withheld by default


def test_malicious_ground_truth_only_when_requested_and_labelled(registry):
    r = registry.invoke("analyse_malicious_client_impact", {
        "experiment": "E5_noniid", "attack": "label_flip", "aggregator": "multi_krum",
        "evaluation_only_ground_truth": True, "run": "v2_dir05_multi_krum_labelflip_s43"})
    _assert_sourced(r)
    assert "EVALUATION-ONLY" in r.data["client_selection"]["label"]
    assert "EVALUATION-ONLY" in r.data["run_detail"]["label"]
    cells = r.data["client_selection"]["cells"]
    assert cells and all(c["aggregator"] == "multi_krum" for c in cells)
    rounds = r.data["run_detail"]["rounds"]
    assert len(rounds) == 10 and all(rd["f_assumed"] == 2 for rd in rounds)


def test_malicious_run_detail_requires_ground_truth_flag(registry):
    r = registry.invoke("analyse_malicious_client_impact",
                        {"attack": "scale", "run": "v2_iid_krum_scale_s43"})
    assert not r.ok and r.error["type"] == "invalid_request"


# ---------------------------------------------------------------- 6
def test_retrieve_documents_finds_and_cites_correct_section(registry, real_root):
    r = registry.invoke("retrieve_research_documents",
                        {"query": "identical Krum selections across attacks"})
    _assert_sourced(r)
    top = r.data["results"][0]
    assert top["path"] == "FINAL_STATISTICAL_ANALYSIS.md"
    lines = (real_root / top["path"]).read_text(encoding="utf-8").splitlines()
    start, end = top["lines"]
    cited = "\n".join(lines[start - 1:end]).strip()
    assert top["excerpt"] == cited[:1500]  # citation line range is exact
    assert "identical" in top["heading"].lower()


@pytest.mark.parametrize("query,expected_path", [
    ("limitations threat model adaptive attackers", "LIMITATIONS.md"),
    ("Multi-Krum parameter m decision pilot", "MULTI_KRUM_PARAMETER_DECISION.md"),
])
def test_retrieve_documents_relevance(registry, query, expected_path):
    r = registry.invoke("retrieve_research_documents", {"query": query, "top_k": 3})
    assert r.ok and expected_path in [x["path"] for x in r.data["results"]]


def test_retrieve_documents_restricted_set(registry):
    r = registry.invoke("retrieve_research_documents",
                        {"query": "seeds", "documents": ["LIMITATIONS.md"]})
    assert r.ok and {x["path"] for x in r.data["results"]} <= {"LIMITATIONS.md"}
    bad = registry.invoke("retrieve_research_documents",
                          {"query": "seeds", "documents": ["src/securefl/api.py"]})
    assert not bad.ok and bad.error["type"] == "invalid_request"


# ---------------------------------------------------------------- 7
def test_search_logs_counts_match_raw(registry, real_root):
    r = registry.invoke("search_experiment_logs", {"query": "completed", "logs": ["run_log"]})
    _assert_sourced(r)
    text = (real_root / "reports/protocol_v2/run_log.csv").read_text(encoding="utf-8")
    expected = sum("completed" in line.lower() for line in text.splitlines())
    assert r.data["total_matches"] == expected
    first = r.data["matches"][0]
    assert text.splitlines()[first["line"] - 1][:500] == first["text"]


def test_search_logs_is_literal_not_regex(registry):
    r = registry.invoke("search_experiment_logs", {"query": ".*", "logs": ["run_log"]})
    assert r.ok and r.data["total_matches"] == 0


# ---------------------------------------------------------------- 8
def test_experiment_summary_consistency_and_flags(registry):
    r = registry.invoke("generate_experiment_summary", {"experiment": "E1-4_iid"})
    _assert_sourced(r)
    assert r.data["consistency"]["checked"] == 12 and not r.data["consistency"]["mismatches"]
    flagged = {f["arm"] for f in r.data["identical_outcome_flags"]}
    assert flagged == {"Krum", "Multi-Krum (m=6)"}  # documented in FINAL_STATISTICAL_ANALYSIS §6
    fedavg_scale = next(c for c in r.data["cells"] if c["arm"] == "FedAvg" and c["attack"] == "scale")
    assert fedavg_scale["accuracy_mean_pct"] == pytest.approx(29.914, abs=6e-4)  # ATTACK_ANALYSIS
    assert "no clinical" in r.data["dataset_note"]


@pytest.mark.parametrize("experiment", ["E5_noniid", "E6_pairs", "E7a_fraction", "E7b_m", "repro"])
def test_experiment_summary_all_experiments(registry, experiment):
    r = registry.invoke("generate_experiment_summary", {"experiment": experiment})
    assert r.ok and not r.data["consistency"]["mismatches"]


# ---------------------------------------------------------------- 9
def test_propose_configuration_is_valid_and_not_written(registry, real_root):
    before = {p.name for p in real_root.iterdir()}
    r = registry.invoke("propose_experiment_configuration",
                        {"aggregator": "multi_krum", "attack": "sign_flip", "seed": 99})
    _assert_sourced(r)
    assert r.data["validation"]["valid"] is True
    assert r.data["config"]["federation"]["f_assumed"] == 2
    assert r.data["config"]["run"]["output_dir"] == "results_agent_proposals"
    assert "PROPOSAL ONLY" in r.data["status"]
    assert {p.name for p in real_root.iterdir()} == before


def test_propose_infeasible_krum_is_reported(registry):
    r = registry.invoke("propose_experiment_configuration",
                        {"aggregator": "krum", "attack": "scale", "num_clients": 5, "f_assumed": 2})
    assert r.ok and r.data["validation"]["valid"] is False
    assert any(e["check"] == "Krum feasibility" for e in r.data["validation"]["errors"])


# ---------------------------------------------------------------- 10
def _config(**federation):
    return {"run": {"name": "x_test", "seed": 1, "output_dir": "results_agent_proposals"},
            "data": {"name": "mnist", "num_clients": 10, "partition": "iid"},
            "model": {"name": "mnist_cnn"},
            "training": {"rounds": 10, "local_epochs": 1, "batch_size": 64, "learning_rate": 0.01},
            "federation": {"aggregator": "krum", **federation},
            "attack": {"type": "scale", "malicious_fraction": 0.2}}


def test_validate_flags_oracle_f(registry):
    r = registry.invoke("validate_experiment_configuration", {"config": _config()})
    assert r.ok and r.data["valid"] is False
    assert any("oracle" in e["message"] for e in r.data["errors"])


def test_validate_accepts_protocol_config(registry):
    r = registry.invoke("validate_experiment_configuration", {"config": _config(f_assumed=2)})
    assert r.ok and r.data["valid"] is True, r.data


def test_validate_uses_original_validator(registry):
    cfg = _config(f_assumed=2)
    cfg["training"]["rounds"] = 0
    r = registry.invoke("validate_experiment_configuration", {"config": cfg})
    assert r.ok and r.data["valid"] is False
    assert r.data["errors"][0]["message"] == "training.rounds must be positive"


def test_validate_refuses_frozen_output_dir_and_warns_on_existing_name(registry):
    cfg = _config(f_assumed=2)
    cfg["run"].update({"output_dir": "results_v2", "name": "v2_iid_krum_scale_s43"})
    r = registry.invoke("validate_experiment_configuration", {"config": cfg})
    assert r.data["valid"] is False
    assert any(e["check"] == "output location" for e in r.data["errors"])
    assert any(w["check"] == "run name" for w in r.data["warnings"])


# ---------------------------------------------------------------- 11
def test_research_report_markdown(registry):
    r = registry.invoke("generate_research_report", {"experiments": ["E1-4_iid"]})
    _assert_sourced(r)
    md = r.data["markdown"]
    assert "not clinical evidence" in md
    assert "12/12 contrasts match" in md
    assert "## Limitations (verbatim from `LIMITATIONS.md`)" in md
    for s in r.sources:  # every file used is listed with its hash in the report
        assert f"`{s.path}` | `{s.sha256}`" in md
    assert "29.91" in md  # FedAvg under scaling, ATTACK_ANALYSIS.csv


def test_research_report_json(registry):
    r = registry.invoke("generate_research_report",
                        {"experiments": ["E5_noniid"], "sections": ["summary"], "format": "json"})
    assert r.ok and r.data["markdown"] is None and "E5_noniid" in r.data["content"]["summaries"]


@pytest.mark.parametrize("output_dir,allowed", [
    ("results_agent_proposals", True),
    ("results_new_study", True),
    ("results_v2", False),
    ("results_v2_pairs/sub", False),
    ("results", False),
    ("results_pilot_mk_m6", False),
    ("results_diagnostic_seed43", False),
    ("../outside", False),
    ("C:/temp", False),
    ("/abs", False),
])
def test_validate_output_dir_rules(registry, output_dir, allowed):
    cfg = _config(f_assumed=2)
    cfg["run"]["output_dir"] = output_dir
    r = registry.invoke("validate_experiment_configuration", {"config": cfg})
    has_error = any(e["check"] == "output location" for e in r.data["errors"])
    assert has_error is (not allowed)

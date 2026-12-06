"""Tests for the protocol-v2 API additions (algorithms, custom runs, logs, artifacts,
provenance, analysis, figures, campaign)."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from securefl import api
from securefl.validation import validate_config

client = TestClient(api.app)


@pytest.fixture
def run_root(tmp_path, monkeypatch):
    root = tmp_path / "results_v2"
    run_dir = root / "v2_iid_krum_scale_s43"
    run_dir.mkdir(parents=True)
    (run_dir / "metrics.csv").write_text("round,accuracy,macro_f1\n1,0.5,0.4\n", encoding="utf-8")
    (run_dir / "summary.json").write_text(json.dumps({"aggregator": "krum"}), encoding="utf-8")
    (run_dir / "round_diagnostics.jsonl").write_text(
        json.dumps({"round": 1, "selected_clients": [3], "krum_scores": {"3": 1.0}}) + "\n",
        encoding="utf-8",
    )
    (run_dir / "secret.txt").write_text("not downloadable", encoding="utf-8")
    monkeypatch.setattr(api, "RESULT_ROOTS", ((root, "protocol_v2"),))
    return run_dir


def test_algorithms_describe_protocol_aggregators_and_attacks():
    data = client.get("/api/algorithms").json()
    assert [a["id"] for a in data["aggregators"]][:3] == ["fedavg", "krum", "multi_krum"]
    protocol_attacks = {a["id"] for a in data["attacks"] if a["in_protocol_v2"]}
    assert protocol_attacks == {"none", "scale", "sign_flip", "label_flip"}


def test_custom_config_defaults_match_protocol_and_validate():
    request = api.CustomRunRequest(aggregator="multi_krum", attack="scale")
    config = api.build_custom_config(request, "api_test")
    validate_config(config)
    assert config["federation"]["m"] == 10 - 2 - 2
    assert config["run"]["output_dir"] == "results_api"
    assert config["run"]["rng_scheme"] == "per_client_stream"
    assert config["data"]["validation_size"] == 5000
    clean = api.build_custom_config(api.CustomRunRequest(aggregator="fedavg", attack="none"), "x")
    assert clean["attack"]["malicious_fraction"] == 0.0
    assert clean["federation"]["m"] is None


@pytest.mark.parametrize(
    "payload",
    [
        {"aggregator": "multi_krum", "attack": "scale", "m": 9},  # m > n - f - 2
        {"aggregator": "krum", "attack": "scale", "num_clients": 6, "f_assumed": 2},  # n <= 2f+2
        {"aggregator": "fedavg", "attack": "label_flip", "flip_source": 3, "flip_target": 3},
        {"aggregator": "fedavg", "attack": "scale", "malicious_fraction": 0.05},  # 0 attackers
    ],
)
def test_custom_run_rejects_invalid_parameters(payload, monkeypatch):
    monkeypatch.setattr(api, "_launch", lambda *a, **k: pytest.fail("must not launch"))
    response = client.post("/api/runs/custom", json=payload)
    assert response.status_code == 422


def test_custom_run_schema_rejects_unknown_aggregator():
    response = client.post("/api/runs/custom", json={"aggregator": "median", "attack": "none"})
    assert response.status_code == 422


def test_custom_run_writes_config_outside_source_scope_and_launches(tmp_path, monkeypatch):
    requests_dir = tmp_path / "results_api" / "_requests"
    monkeypatch.setattr(api, "INTERACTIVE_REQUESTS", requests_dir)
    monkeypatch.setattr(api, "ROOT", tmp_path)
    launched = {}

    def fake_launch(label, path, destination, extra=None):
        launched.update(label=label, path=path, destination=destination, extra=extra)
        return {"run_id": "abc", "status": "queued"}

    monkeypatch.setattr(api, "_launch", fake_launch)
    response = client.post("/api/runs/custom",
                           json={"aggregator": "krum", "attack": "sign_flip", "seed": 7})
    assert response.status_code == 200, response.text
    assert launched["path"].parent == requests_dir
    written = api._read_yaml(launched["path"])
    assert written["federation"]["aggregator"] == "krum"
    assert written["run"]["seed"] == 7
    assert launched["destination"].parent.name == "results_api"
    assert launched["extra"]["custom"] is True


def test_run_log_supports_offsets_and_unknown_ids():
    api._runs["log-test"] = {"run_id": "log-test", "status": "running",
                             "log": ["a", "b", "c"], "process": None}
    try:
        data = client.get("/api/runs/log-test/log", params={"offset": 1}).json()
        assert data["lines"] == ["b", "c"] and data["next_offset"] == 3
        assert client.get("/api/runs/log-test/log", params={"offset": -1}).status_code == 400
    finally:
        api._runs.pop("log-test")
    assert client.get("/api/runs/missing/log").status_code == 404


def test_cancelled_run_is_not_overwritten_as_failed(tmp_path, monkeypatch):
    class FakeProcess:
        def __init__(self):
            self.stdout = self._lines()

        def _lines(self):
            yield "Round 1\n"
            for state in api._runs.values():
                if state.get("config") == "fake.yaml":
                    state["status"] = "cancelled"
            yield "terminated\n"

        def wait(self):
            return 1

        def poll(self):
            return 1

    monkeypatch.setattr(api.subprocess, "Popen", lambda *a, **k: FakeProcess())
    state = api._launch("fake.yaml", tmp_path / "fake.yaml", None)
    run_id = state["run_id"]
    for _ in range(200):
        if api._runs[run_id].get("return_code") is not None:
            break
        import time

        time.sleep(0.01)
    assert api._runs[run_id]["status"] == "cancelled"
    assert api._runs[run_id]["return_code"] == 1
    api._runs.pop(run_id)


def test_rounds_and_file_endpoints_use_whitelist(run_root):
    rounds = client.get(f"/api/experiments/{run_root.name}/rounds").json()
    assert rounds["available"] and rounds["rounds"][0]["selected_clients"] == [3]
    files = {f["filename"] for f in client.get(f"/api/experiments/{run_root.name}/files").json()}
    assert files == {"metrics.csv", "summary.json", "round_diagnostics.jsonl"}
    download = client.get(f"/api/experiments/{run_root.name}/files/metrics.csv")
    assert download.status_code == 200 and download.text.startswith("round,accuracy")
    assert "attachment" in download.headers["content-disposition"]
    assert client.get(f"/api/experiments/{run_root.name}/files/secret.txt").status_code == 404
    assert client.get(f"/api/experiments/{run_root.name}/files/config.json").status_code == 404
    assert client.get("/api/experiments/..%2F..%2Fetc/files/metrics.csv").status_code in (400, 404)
    assert client.get("/api/experiments/unknown_run/rounds").status_code == 404


def test_figure_endpoint_rejects_unsafe_names(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "FIGURE_DIR", tmp_path)
    (tmp_path / "fig1_accuracy.png").write_bytes(b"\x89PNG\r\n")
    assert client.get("/api/figures/fig1_accuracy.png").status_code == 200
    assert client.get("/api/figures/missing.png").status_code == 404
    assert client.get("/api/figures/..%2Fsecret.png").status_code in (400, 404)
    assert client.get("/api/figures/notes.txt").status_code == 400


def test_analysis_endpoint_reports_absence_and_converts_tables(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "ANALYSIS_DIR", tmp_path)
    monkeypatch.setattr(api, "FIGURE_DIR", tmp_path / "figs")
    assert client.get("/api/analysis").json()["available"] is False
    (tmp_path / "analysis_overview.json").write_text(json.dumps({"completed_runs": 2}),
                                                     encoding="utf-8")
    (tmp_path / "confirmatory_tests.csv").write_text(
        "attack,n,mean_diff_pp,p_holm,significant_holm_0.05\nscale,10,1.5,,True\n",
        encoding="utf-8")
    data = client.get("/api/analysis").json()
    row = data["tables"]["confirmatory_tests"][0]
    assert row == {"attack": "scale", "n": 10, "mean_diff_pp": 1.5, "p_holm": None,
                   "significant_holm_0.05": True}
    assert data["figures"] == []


def test_analysis_rounds_aggregates_over_seeds(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "ANALYSIS_DIR", tmp_path)
    (tmp_path / "rounds_long.csv").write_text(
        "experiment,aggregator,attack,seed,condition,round,accuracy\n"
        "E1-4_iid,krum,scale,43,,1,0.5\nE1-4_iid,krum,scale,44,,1,0.7\n"
        "E6_pairs,krum,scale,43,C1,1,0.1\n", encoding="utf-8")
    series = client.get("/api/analysis/rounds").json()["series"]
    assert len(series) == 1
    point = series[0]["points"][0]
    assert point["n"] == 2 and point["accuracy"] == pytest.approx(0.6)
    assert point["accuracy_sd"] == pytest.approx(0.1414213562)


def test_provenance_reports_manifest_and_dataset_state():
    data = client.get("/api/provenance").json()
    assert set(data) >= {"source_manifest", "dataset_identity", "protocol_v2", "git_head"}
    assert isinstance(data["source_manifest"]["valid"], bool)
    for key in ("changed_files", "missing_files", "unexpected_files"):
        assert all(isinstance(path, str) for path in data["source_manifest"][key])
    assert data["protocol_v2"]["available"] is True
    assert data["protocol_v2"]["config_count"] == 314


def test_campaign_counts_items_by_group(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "ANALYSIS_DIR", tmp_path)
    data = client.get("/api/campaign").json()
    assert data["available"] and data["attempts"] == 0
    assert data["groups"]["pairs"]["total"] == 27
    assert data["groups"]["main_iid"]["total"] == 60
    assert data["groups"]["repro"]["total"] == 2
    assert data["items"] == 287  # 314 configs; each of the 27 pairs has two
    (tmp_path / "run_log.csv").write_text(
        "item,group,kind,status\nv2-iid-fedavg-scale-s43,pairs,pair,completed\n",
        encoding="utf-8")
    data = client.get("/api/campaign").json()
    assert data["groups"]["pairs"]["completed"] == 1
    assert data["status_counts"]["completed"] == 1


def test_client_endpoint_exposes_krum_scores_from_diagnostics(run_root):
    (run_root / "metrics.csv").write_text(
        'round,krum_selected_clients,accuracy,macro_f1\n1,"[3]",0.5,0.4\n', encoding="utf-8")
    (run_root / "summary.json").write_text(
        json.dumps({"aggregator": "krum", "malicious_clients": [1, 2], "num_clients": 10}),
        encoding="utf-8")
    data = client.get(f"/api/experiments/{run_root.name}/clients").json()
    assert data["scores_available"] is True
    assert data["selections"][0]["krum_scores"] == {"3": 1.0}
    assert data["selections"][0]["malicious_selected"] == []

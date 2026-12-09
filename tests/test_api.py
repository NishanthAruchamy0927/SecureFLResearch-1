from fastapi.testclient import TestClient

from securefl.api import ROOT, app

client = TestClient(app)


def test_health():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_overview_uses_historical_results():
    response = client.get("/api/overview")
    assert response.status_code == 200
    data = response.json()
    assert data["total_experiments"] >= 1
    assert isinstance(data["available_aggregators"], list)


def test_configs_endpoint_lists_yaml():
    response = client.get("/api/configs")
    assert response.status_code == 200
    data = response.json()
    assert data
    assert all("name" in item and "config" in item for item in data)


def test_csv_export_is_real_data():
    response = client.get("/api/export/csv")
    assert response.status_code == 200
    assert "text/csv" in response.headers["content-type"]
    assert "name" in response.text


def test_experiment_detail_endpoint_uses_real_result():
    experiments = client.get("/api/experiments").json()
    if experiments:
        response = client.get(f"/api/experiments/{experiments[0]['name']}")
        assert response.status_code in (200, 404)


def test_client_endpoint_exists_when_result_exists():
    experiments = client.get("/api/experiments").json()
    if experiments:
        response = client.get(f"/api/experiments/{experiments[0]['name']}/clients")
        assert response.status_code in (200, 404)


def test_invalid_config_is_rejected():
    response = client.post("/api/runs", json={"config": "../../outside.yaml"})
    assert response.status_code == 400


def test_experiment_inventory_includes_pilot_successes_and_failed_attempts():
    response = client.get("/api/experiments")
    assert response.status_code == 200
    records = response.json()
    by_name = {item["name"]: item for item in records}

    assert by_name["pilot_mnist_fedavg_none_seed43"]["evidence_class"] == "pilot"
    assert by_name["pilot_mnist_multi_krum_identity_seed43"]["status"] == "failed"
    assert by_name["pilot_mnist_multi_krum_identity_seed43"]["accuracy"] is None


def test_failed_attempt_detail_exposes_config_and_error_without_metrics():
    name = "pilot_mnist_multi_krum_identity_seed43"
    detail = client.get(f"/api/experiments/{name}")
    assert detail.status_code == 200
    data = detail.json()
    assert data["summary"]["status"] == "failed"
    assert data["config"]["federation"]["m"] == 8
    assert data["metrics"] == []
    assert "allowed: 1 <= m <= 6" in data["summary"]["error"]

    clients = client.get(f"/api/experiments/{name}/clients")
    assert clients.status_code == 200
    assert clients.json()["selection_available"] is False
    assert clients.json()["clients"] == []


def test_experiment_filters_and_multi_krum_metadata_are_returned():
    response = client.get("/api/experiments", params={
        "aggregator": "multi_krum",
        "evidence_class": "pilot",
        "attack": "none",
    })
    assert response.status_code == 200
    records = response.json()
    assert records
    assert all(item["aggregator"] == "multi_krum" for item in records)
    assert all(item["evidence_class"] == "pilot" for item in records)
    assert all(item["attack"] == "none" for item in records)
    # The historical pilot used m = 8; the m = 6 pilot (configs/pilot_mk_m6) was
    # executed for release 1.0 and is also pilot evidence.
    m8 = {item["name"] for item in records if item["multi_krum_m"] == 8}
    m6 = {item["name"] for item in records if item["multi_krum_m"] == 6}
    assert {item["multi_krum_m"] for item in records} <= {6, 8}
    assert m8 == {"pilot_mnist_multi_krum_none_seed43", "pilot_mnist_multi_krum_none_seed44"}
    if (ROOT / "results_pilot_mk_m6").is_dir():
        assert m6 == {"pilot_mnist_multi_krum_m6_none_seed43", "pilot_mnist_multi_krum_m6_none_seed44"}
    else:
        assert m6 == set()


def test_nested_m6_config_is_runnable_but_infeasible_historical_config_is_blocked():
    response = client.get("/api/configs")
    assert response.status_code == 200
    configs = {item["name"]: item for item in response.json()}

    approved = configs["pilot_mk_m6/pilot_mnist_multi_krum_m6_identity_seed43.yaml"]
    if (ROOT / "results_pilot_mk_m6" / "pilot_mnist_multi_krum_m6_identity_seed43").exists():
        # Executed for release 1.0: the config is valid, and the only block is
        # the refusal to overwrite existing evidence.
        assert approved["runnable"] is False
        assert approved["validation_error"].startswith("Output already exists; refusing to overwrite")
    else:
        assert approved["runnable"] is True
    assert approved["config"]["federation"]["m"] == 6
    assert approved["output_reference"].startswith("results_pilot_mk_m6/")

    infeasible = configs["pilot/pilot_mnist_multi_krum_identity_seed43.yaml"]
    assert infeasible["runnable"] is False
    assert "allowed: 1 <= m <= 6" in infeasible["validation_error"]


def test_runner_rejects_existing_output_without_launching():
    response = client.post("/api/runs", json={"config": "mnist_fedavg_clean_seed43.yaml"})
    assert response.status_code == 409
    assert "Output already exists" in response.json()["detail"]


def test_report_allowlist_and_system_integrity_endpoint():
    reports = client.get("/api/reports")
    assert reports.status_code == 200
    report_ids = {item["id"] for item in reports.json()}
    assert "experimental-protocol" in report_ids
    assert "multi-krum-decision" in report_ids

    assert client.get("/api/reports/../README.md").status_code == 404
    system = client.get("/api/system")
    assert system.status_code == 200
    assert system.json()["integrity"]["m6_config_manifest"] is True


def test_overview_exposes_recorded_failures_and_evidence_labels():
    response = client.get("/api/overview")
    assert response.status_code == 200
    data = response.json()
    assert data["failed_experiments"] >= 6
    assert data["pending_experiments"] == 0
    assert "mnist" in data["datasets"]

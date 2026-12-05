from __future__ import annotations

import copy
import hashlib
import json
import sys

import pytest
import yaml

from securefl import cli
from securefl.counterfactual_pair import (
    PAIR_SCHEMA_VERSION,
    PairExecutionError,
    PairValidationError,
    run_validated_pair,
    validate_pair_configs,
    write_pair_manifest,
)


def valid_pair():
    common = {
        "run": {
            "name": "matched_seed43_c1",
            "seed": 43,
            "device": "cpu",
            "output_dir": "results_counterfactual",
        },
        "data": {
            "name": "mnist",
            "root": "data/raw",
            "download": False,
            "num_clients": 10,
            "partition": "iid",
            "dirichlet_alpha": 0.5,
            "min_samples_per_client": 10,
        },
        "model": {"name": "mnist_cnn"},
        "training": {
            "rounds": 3,
            "local_epochs": 1,
            "batch_size": 64,
            "learning_rate": 0.01,
            "momentum": 0.0,
            "mu": 0.01,
        },
        "federation": {
            "clients_per_round": 10,
            "aggregator": "multi_krum",
            "f_assumed": 2,
            "m": 6,
        },
        "attack": {
            "type": "sign_flip",
            "malicious_fraction": 0.2,
            "scale_factor": 10.0,
            "flip_source": 1,
            "flip_target": 7,
            "z": 1.0,
            "epsilon": 0.1,
        },
        "counterfactual": {"condition": "C1", "pair_id": "mnist-mk6-seed43-signflip"},
    }
    c1 = copy.deepcopy(common)
    c2 = copy.deepcopy(common)
    c2["run"]["name"] = "matched_seed43_c2"
    c2["counterfactual"]["condition"] = "C2"
    return c1, c2


def write_config(path, config):
    path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return path


def write_pair(tmp_path, c1, c2):
    c1_path = write_config(tmp_path / "c1.yaml", c1)
    c2_path = write_config(tmp_path / "c2.yaml", c2)
    return c1_path, c2_path


def test_valid_pair_accepts_only_documented_operational_differences(tmp_path):
    c1, c2 = valid_pair()
    c2["run"]["output_dir"] = "separate_counterfactual_outputs"
    c1_path, c2_path = write_pair(tmp_path, c1, c2)

    report = validate_pair_configs(c1_path, c2_path)

    assert report["schema_version"] == PAIR_SCHEMA_VERSION
    assert report["pair_id"] == "mnist-mk6-seed43-signflip"
    assert report["validation"] == {"valid": True, "errors": []}
    assert (
        report["configurations"]["C1"]["file_sha256"]
        == hashlib.sha256(c1_path.read_bytes()).hexdigest()
    )
    assert (
        report["configurations"]["C2"]["file_sha256"]
        == hashlib.sha256(c2_path.read_bytes()).hexdigest()
    )
    for label, config in (("C1", c1), ("C2", c2)):
        canonical = json.dumps(
            config, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
        assert (
            report["configurations"][label]["canonical_config_sha256"]
            == hashlib.sha256(canonical).hexdigest()
        )
    assert "training.rounds" in report["matching_fields"]
    assert "federation.f_assumed" in report["matching_fields"]
    assert report["intentionally_different_fields"]["counterfactual.condition"]["C1"] == "C1"
    assert report["intentionally_different_fields"]["counterfactual.condition"]["C2"] == "C2"


@pytest.mark.parametrize(
    "path,value",
    [
        ("run.seed", 44),
        ("run.device", "cuda"),
        ("data.name", "cifar10"),
        ("data.root", "other-data"),
        ("data.download", True),
        ("data.num_clients", 9),
        ("data.partition", "dirichlet"),
        ("data.dirichlet_alpha", 0.7),
        ("data.min_samples_per_client", 9),
        ("model.name", "other_model"),
        ("training.rounds", 4),
        ("training.local_epochs", 2),
        ("training.batch_size", 32),
        ("training.learning_rate", 0.02),
        ("training.momentum", 0.5),
        ("training.mu", 0.02),
        ("federation.clients_per_round", 9),
        ("federation.aggregator", "fedavg"),
        ("federation.f_assumed", 1),
        ("federation.m", 5),
        ("attack.type", "scaled_sign_flip"),
        ("attack.malicious_fraction", 0.1),
        ("attack.scale_factor", 11.0),
        ("attack.flip_source", 2),
        ("attack.flip_target", 8),
        ("attack.z", 2.0),
        ("attack.epsilon", 0.2),
    ],
)
def test_rejects_each_meaningful_configuration_mismatch(tmp_path, path, value):
    c1, c2 = valid_pair()
    section, key = path.split(".", maxsplit=1)
    c2[section][key] = value
    c1_path, c2_path = write_pair(tmp_path, c1, c2)

    with pytest.raises(PairValidationError) as raised:
        validate_pair_configs(c1_path, c2_path)

    assert raised.value.report["validation"]["valid"] is False
    assert any(path in reason for reason in raised.value.report["validation"]["errors"])


def test_rejects_missing_optional_matching_field(tmp_path):
    c1, c2 = valid_pair()
    del c2["attack"]["z"]
    c1_path, c2_path = write_pair(tmp_path, c1, c2)

    with pytest.raises(PairValidationError, match="attack.z"):
        validate_pair_configs(c1_path, c2_path)


@pytest.mark.parametrize(
    "section,key",
    [("run", "device"), ("data", "root"), ("model", "name"), ("training", "rounds")],
)
def test_rejects_missing_required_field_even_when_absent_from_both(tmp_path, section, key):
    c1, c2 = valid_pair()
    del c1[section][key]
    del c2[section][key]
    c1_path, c2_path = write_pair(tmp_path, c1, c2)

    with pytest.raises(PairValidationError) as raised:
        validate_pair_configs(c1_path, c2_path)

    assert any(f"{section}.{key}" in error for error in raised.value.report["validation"]["errors"])


@pytest.mark.parametrize(
    "mutate,expected",
    [
        (lambda c1, c2: c2["counterfactual"].update(pair_id="different-pair"), "pair_id"),
        (lambda c1, c2: c2["counterfactual"].pop("pair_id"), "pair_id"),
        (lambda c1, c2: c2["counterfactual"].update(condition="C1"), "condition"),
        (
            lambda c1, c2: c2["counterfactual"].update(unreviewed_option="x"),
            "unexpected counterfactual field",
        ),
        (lambda c1, c2: c2["run"].pop("output_dir"), "run.output_dir"),
        (lambda c1, c2: c2["model"].pop("name"), "model.name"),
        (lambda c1, c2: c2.update(custom={"value": 1}), "custom"),
    ],
)
def test_rejects_pair_identity_condition_missing_and_extra_fields(tmp_path, mutate, expected):
    c1, c2 = valid_pair()
    mutate(c1, c2)
    c1_path, c2_path = write_pair(tmp_path, c1, c2)

    with pytest.raises(PairValidationError) as raised:
        validate_pair_configs(c1_path, c2_path)

    assert any(expected in reason for reason in raised.value.report["validation"]["errors"])


def test_rejects_same_resolved_output_destination(tmp_path):
    c1, c2 = valid_pair()
    c2["run"]["name"] = c1["run"]["name"]
    c1_path, c2_path = write_pair(tmp_path, c1, c2)

    with pytest.raises(PairValidationError, match="same output directory"):
        validate_pair_configs(c1_path, c2_path)


def test_existing_destination_rejects_pair_before_either_runner_call(tmp_path):
    c1, c2 = valid_pair()
    c1["run"]["output_dir"] = str(tmp_path / "c1-results")
    c2["run"]["output_dir"] = str(tmp_path / "c2-results")
    c1_path, c2_path = write_pair(tmp_path, c1, c2)
    existing_c2 = tmp_path / "c2-results" / c2["run"]["name"]
    existing_c2.mkdir(parents=True)
    manifest_path = tmp_path / "pair-validation.json"
    calls = []

    with pytest.raises(PairValidationError, match="destination already exists"):
        run_validated_pair(c1_path, c2_path, manifest_path, lambda config: calls.append(config))

    assert calls == []
    assert (tmp_path / "c1-results").exists() is False
    failure_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert failure_manifest["validation"]["valid"] is False


def test_rejects_identical_unknown_extension_even_when_both_sides_match(tmp_path):
    c1, c2 = valid_pair()
    c1["unreviewed_extension"] = {"enabled": True}
    c2["unreviewed_extension"] = {"enabled": True}
    c1_path, c2_path = write_pair(tmp_path, c1, c2)

    with pytest.raises(PairValidationError, match="unexpected top-level field"):
        validate_pair_configs(c1_path, c2_path)


def test_rejects_malformed_yaml_duplicate_keys_and_non_mapping_root(tmp_path):
    c1, c2 = valid_pair()
    c1_path, c2_path = write_pair(tmp_path, c1, c2)
    c2_path.write_text("run:\n  name: first\n  name: second\n", encoding="utf-8")

    with pytest.raises(PairValidationError, match="duplicate mapping key"):
        validate_pair_configs(c1_path, c2_path)

    c2_path.write_text("- not-a-mapping\n", encoding="utf-8")
    with pytest.raises(PairValidationError, match="root must be a mapping"):
        validate_pair_configs(c1_path, c2_path)


def test_rejects_integer_float_type_mismatch_instead_of_normalizing(tmp_path):
    c1, c2 = valid_pair()
    c2["training"]["rounds"] = 3.0
    c1_path, c2_path = write_pair(tmp_path, c1, c2)

    with pytest.raises(PairValidationError) as raised:
        validate_pair_configs(c1_path, c2_path)

    assert any(
        "type=int" in item and "type=float" in item
        for item in raised.value.report["validation"]["errors"]
    )


def test_pair_validation_is_independent_of_yaml_key_order(tmp_path):
    c1, c2 = valid_pair()
    c1_path, c2_path = write_pair(tmp_path, c1, c2)
    first = validate_pair_configs(c1_path, c2_path)
    c1_path.write_text(yaml.safe_dump(c1, sort_keys=True), encoding="utf-8")
    c2_path.write_text(yaml.safe_dump(c2, sort_keys=True), encoding="utf-8")
    reordered = validate_pair_configs(c1_path, c2_path)

    assert first["validation"] == reordered["validation"]
    assert first["matching_fields"] == reordered["matching_fields"]
    for label in ("C1", "C2"):
        assert (
            first["configurations"][label]["canonical_config_sha256"]
            == reordered["configurations"][label]["canonical_config_sha256"]
        )
    assert (
        first["configurations"]["C1"]["file_sha256"]
        != reordered["configurations"]["C1"]["file_sha256"]
    )


def test_pair_manifest_hashes_and_no_overwrite(tmp_path):
    c1, c2 = valid_pair()
    c1_path, c2_path = write_pair(tmp_path, c1, c2)
    report = validate_pair_configs(c1_path, c2_path)
    manifest_path = tmp_path / "pair-validation.json"

    write_pair_manifest(report, manifest_path)
    stored = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert stored == report
    assert (
        stored["configurations"]["C1"]["file_sha256"]
        == hashlib.sha256(c1_path.read_bytes()).hexdigest()
    )
    with pytest.raises(FileExistsError):
        write_pair_manifest(report, manifest_path)


def test_invalid_pair_is_rejected_before_runner_and_failure_manifest_is_saved(tmp_path):
    c1, c2 = valid_pair()
    c2["training"]["rounds"] += 1
    c1_path, c2_path = write_pair(tmp_path, c1, c2)
    manifest_path = tmp_path / "pair-validation.json"
    calls = []

    with pytest.raises(PairValidationError):
        run_validated_pair(c1_path, c2_path, manifest_path, lambda config: calls.append(config))

    assert calls == []
    failure_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert failure_manifest["validation"]["valid"] is False
    assert any("training.rounds" in error for error in failure_manifest["validation"]["errors"])


def test_valid_pair_manifest_is_written_before_runner_calls(tmp_path):
    c1, c2 = valid_pair()
    c1_path, c2_path = write_pair(tmp_path, c1, c2)
    manifest_path = tmp_path / "pair-validation.json"
    calls = []

    def runner(config):
        assert manifest_path.is_file()
        calls.append(config)
        raise RuntimeError("synthetic execution failure")

    with pytest.raises(PairExecutionError) as raised:
        run_validated_pair(c1_path, c2_path, manifest_path, runner)

    assert raised.value.report["validation"]["valid"] is True
    assert raised.value.report["pair_status"] == "failed"
    assert len(calls) == 1
    assert calls[0]["counterfactual"]["condition"] == "C1"
    stored = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert stored["execution"]["status"] == "failed"


def test_validate_pair_cli_writes_validation_manifest(tmp_path, monkeypatch, capsys):
    c1, c2 = valid_pair()
    c1_path, c2_path = write_pair(tmp_path, c1, c2)
    manifest_path = tmp_path / "cli-validation.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "securefl",
            "validate-pair",
            "--c1-config",
            str(c1_path),
            "--c2-config",
            str(c2_path),
            "--manifest-output",
            str(manifest_path),
        ],
    )

    cli.main()

    assert json.loads(manifest_path.read_text(encoding="utf-8"))["validation"]["valid"] is True
    assert json.loads(capsys.readouterr().out)["pair_id"] == "mnist-mk6-seed43-signflip"


def test_run_pair_cli_reports_execution_failure(tmp_path, monkeypatch, capsys):
    report = {
        "pair_id": "synthetic-pair",
        "execution": {"errors": ["synthetic failure"]},
    }

    def fail_run(*_args):
        raise PairExecutionError(report)

    monkeypatch.setattr(cli, "run_validated_pair", fail_run)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "securefl",
            "run-pair",
            "--c1-config",
            str(tmp_path / "c1.yaml"),
            "--c2-config",
            str(tmp_path / "c2.yaml"),
            "--manifest-output",
            str(tmp_path / "pair.json"),
        ],
    )

    with pytest.raises(SystemExit) as raised:
        cli.main()

    assert raised.value.code == 3
    assert json.loads(capsys.readouterr().out)["pair_id"] == "synthetic-pair"

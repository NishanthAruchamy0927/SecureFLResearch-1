"""Simulation-level integration tests for ``run_experiment``.

These tests exercise the real ``run_experiment`` control flow (client selection,
malicious-participant accounting, attack application, aggregation dispatch,
result persistence) without downloading datasets or running research training:

* ``securefl.data.datasets`` is replaced by a stub module, so torchvision is never
  touched and any attempt to download raises immediately;
* clients are tiny synthetic datasets (``TaggedDataset``);
* ``build_model`` returns a 10x10 bias-free linear layer;
* ``train_local`` is replaced by a spy that either fabricates deterministic updates
  (Krum scenarios) or delegates to the real ``train_local`` (label-flip scenario).

All outputs are written to pytest's ``tmp_path``; the project's ``results/``
directory is never touched.
"""

from __future__ import annotations

import json
import sys
import types
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import torch
import yaml
from torch.utils.data import Dataset

import securefl.server.simulation as sim
from securefl.attacks.attacks import LabelFlippedDataset
from securefl.clients.train import train_local as real_train_local
from securefl.counterfactual_pair import (
    PairExecutionError,
    run_validated_pair,
    validate_pair_artifacts,
)
from securefl.data.datasets import (
    verify_dataset_identity as verify_dataset_identity_real,
)
from securefl.data.datasets import (
    write_manifest as write_dataset_manifest,
)

NUM_CLASSES = 10


# --------------------------------------------------------------------------
# Synthetic data and fixtures
# --------------------------------------------------------------------------
class TaggedDataset(Dataset):
    """Client dataset in which every sample has the same class ``label``.

    The feature vector is the one-hot encoding of ``label``, so a bias-free linear
    model's logits are exactly ``W[:, label]``. ``cid`` lets spies identify clients.
    """

    def __init__(self, cid: int, size: int = 4, label: int = 1):
        self.cid, self.size, self.label = cid, size, label

    def __len__(self) -> int:
        return self.size

    def __getitem__(self, index: int):
        x = torch.zeros(NUM_CLASSES)
        x[self.label] = 1.0
        return x, self.label


class TrainSpy:
    """Replacement for ``train_local`` that records every call.

    ``positions`` maps client id -> scalar added to the global weights to fabricate
    that client's update. With ``delegate_to_real`` the real ``train_local`` runs.
    """

    def __init__(self, positions: dict[int, float] | None = None, delegate_to_real: bool = False):
        self.positions = positions or {}
        self.delegate_to_real = delegate_to_real
        self.calls: list[dict] = []

    def __call__(self, model, dataset, config, device, method="fedavg", *, rng_seed=None):
        flipped = isinstance(dataset, LabelFlippedDataset)
        base = dataset.dataset if flipped else dataset
        record = {
            "cid": base.cid,
            "flipped": flipped,
            "dataset_type": type(dataset).__name__,
            "labels": sorted({int(dataset[i][1]) for i in range(len(dataset))}),
            "rng_seed": rng_seed,
        }
        if self.delegate_to_real:
            state, loss, n = real_train_local(
                model, dataset, config, device, method, rng_seed=rng_seed
            )
        else:
            offset = self.positions.get(base.cid, 0.0)
            if rng_seed is not None:
                generator = torch.Generator(device="cpu")
                generator.manual_seed(rng_seed)
                offset += float(torch.rand((), generator=generator)) / 1000
            state = {k: v.detach().cpu().clone() + offset for k, v in model.state_dict().items()}
            loss, n = 0.0, len(dataset)
        record["state"] = state
        self.calls.append(record)
        return state, loss, n

    def rounds(self, per_round: int) -> list[list[dict]]:
        return [self.calls[i : i + per_round] for i in range(0, len(self.calls), per_round)]

    def participants_by_round(self, per_round: int) -> list[list[int]]:
        return [[c["cid"] for c in chunk] for chunk in self.rounds(per_round)]


class EvalSpy:
    """Replacement for ``evaluate`` that records the global model after each round."""

    def __init__(self):
        self.weights: list[torch.Tensor] = []

    def __call__(self, model, dataset, device, batch_size: int = 256):
        self.weights.append(model.weight.detach().clone())
        return {"accuracy": 0.0, "macro_f1": 0.0}


def _zero_linear(_name: str):
    layer = torch.nn.Linear(NUM_CLASSES, NUM_CLASSES, bias=False)
    torch.nn.init.zeros_(layer.weight)
    return layer


@pytest.fixture
def pipeline(monkeypatch):
    """Install the stub data pipeline; returns a ``dict`` with the spies."""
    download_attempts: list[tuple] = []

    def fake_load_dataset(name, root, download=True):
        download_attempts.append((name, str(root), download))
        if download:
            raise AssertionError("tests must never download datasets")
        raw_directory = Path(root) / "MNIST" / "raw"
        raw_directory.mkdir(parents=True, exist_ok=True)
        (raw_directory / "train-images-idx3-ubyte").write_bytes(b"synthetic-train-images")
        (raw_directory / "t10k-images-idx3-ubyte").write_bytes(b"synthetic-test-images")
        return TaggedDataset(-1, size=8), TaggedDataset(-1, size=6)

    stub = types.ModuleType("securefl.data.datasets")
    stub.load_dataset = fake_load_dataset
    stub.write_manifest = write_dataset_manifest
    stub.verify_dataset_identity = verify_dataset_identity_real
    monkeypatch.setitem(sys.modules, "securefl.data.datasets", stub)

    def fake_partition(dataset, num_clients, mode, alpha=0.5, seed=42, min_samples=1):
        dataset.size = num_clients * 4
        partitions = {}
        for cid in range(num_clients):
            part = TaggedDataset(cid, size=4)
            part.indices = list(range(cid * 4, (cid + 1) * 4))
            partitions[cid] = part
        return partitions

    monkeypatch.setattr("securefl.data.partition.partition_dataset", fake_partition)
    monkeypatch.setattr(sim, "build_model", _zero_linear)
    # The source-manifest gate is exercised by its own tests; integration tests must not
    # depend on whether the live project manifest happens to be current.
    monkeypatch.setattr(
        "securefl.provenance.verify_source_manifest",
        lambda root, manifest_path=None: {
            "valid": True,
            "errors": [],
            "manifest_sha256": "a" * 64,
            "source_revision_sha256": "b" * 64,
        },
    )

    eval_spy = EvalSpy()
    monkeypatch.setattr(sim, "evaluate", eval_spy)
    return {"download_attempts": download_attempts, "eval": eval_spy, "monkeypatch": monkeypatch}


def install_train(pipeline, **kwargs) -> TrainSpy:
    spy = TrainSpy(**kwargs)
    pipeline["monkeypatch"].setattr(sim, "train_local", spy)
    return spy


def set_malicious(pipeline, ids: set[int]) -> None:
    pipeline["monkeypatch"].setattr(
        sim, "choose_malicious_clients", lambda num_clients, fraction, seed=42: set(ids)
    )


def fix_participants(pipeline, schedule) -> None:
    """Force the participants of each round (a dict round->ids, or one list)."""

    def selector(client_ids, count, seed, round_index):
        return list(schedule[round_index] if isinstance(schedule, dict) else schedule)

    pipeline["monkeypatch"].setattr(sim, "_select_participating_clients", selector)


def make_cfg(
    tmp_path,
    *,
    num_clients=10,
    clients_per_round=None,
    aggregator="fedavg",
    m=None,
    attack="none",
    rounds=2,
    seed=7,
    name="run",
    counterfactual=None,
) -> dict:
    cfg = {
        "run": {"name": name, "seed": seed, "device": "cpu", "output_dir": str(tmp_path)},
        "data": {
            "name": "mnist",
            "root": str(tmp_path / "data"),
            "download": False,
            "num_clients": num_clients,
            "partition": "iid",
            "dirichlet_alpha": 0.5,
            "min_samples_per_client": 1,
        },
        "model": {"name": "mnist_cnn"},
        "training": {
            "rounds": rounds,
            "local_epochs": 1,
            "batch_size": 4,
            "learning_rate": 0.1,
            "momentum": 0.0,
            "mu": 0.01,
        },
        "federation": {
            "clients_per_round": num_clients if clients_per_round is None else clients_per_round,
            "aggregator": aggregator,
            "m": m,
        },
        "attack": {
            "type": attack,
            "malicious_fraction": 0.2,
            "scale_factor": 10.0,
            "flip_source": 1,
            "flip_target": 7,
        },
    }
    if counterfactual is not None:
        cfg["counterfactual"] = {"condition": counterfactual}
    return cfg


def read_metrics(run_dir) -> pd.DataFrame:
    return pd.read_csv(run_dir / "metrics.csv")


def read_diagnostics(run_dir) -> list[dict]:
    path = run_dir / "counterfactual.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def persisted_krum_ids(run_dir) -> list[list[int]]:
    column = read_metrics(run_dir)["krum_selected_clients"].dropna()
    return [json.loads(value) for value in column]


# Krum scenario used by several tests: five fixed, unsorted, non-contiguous
# participants. With f = 1 the neighbour count is n - f - 2 = 2 and the scores are
#   client 6: 1 + 2.25 = 3.25   client 4: 1 + 6.25 = 7.25   client 2: 2.25 + 6.25 = 8.5
# then the far outliers 7 and 9. Hence Krum selects client 6 (list POSITION 2) and
# Multi-Krum(m=2) selects clients [6, 4] (positions [2, 1]) -- IDs differ from positions.
KRUM_PARTICIPANTS = [9, 4, 6, 2, 7]
KRUM_POSITIONS = {9: 100.0, 4: 1.0, 6: 2.0, 2: 3.5, 7: 50.0}


def run_krum_scenario(pipeline, tmp_path, aggregator, m=None, rounds=2):
    install = install_train(pipeline, positions=KRUM_POSITIONS)
    fix_participants(pipeline, KRUM_PARTICIPANTS)
    set_malicious(pipeline, {9})  # exactly one malicious participant -> f = 1
    cfg = make_cfg(tmp_path, clients_per_round=5, aggregator=aggregator, m=m, rounds=rounds)
    run_dir = sim.run_experiment(cfg)
    return run_dir, install


# --------------------------------------------------------------------------
# Safety net: the harness itself cannot download or touch project results
# --------------------------------------------------------------------------
def test_harness_never_downloads_and_writes_only_to_tmp(pipeline, tmp_path):
    install_train(pipeline)
    cfg = make_cfg(tmp_path, rounds=1)
    run_dir = sim.run_experiment(cfg)
    assert run_dir.parent == tmp_path
    assert all(download is False for _, _, download in pipeline["download_attempts"])
    assert pipeline["download_attempts"], "stub load_dataset must have been used"


def test_c0_executes_honest_ten_client_baseline(pipeline, tmp_path):
    spy = install_train(pipeline)
    cfg = make_cfg(tmp_path, rounds=1, counterfactual="C0")
    cfg["attack"]["malicious_fraction"] = 0.0
    run_dir = sim.run_experiment(cfg)

    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    records = read_diagnostics(run_dir)
    assert summary["counterfactual_condition"] == "C0"
    assert summary["source_manifest_verified"] is True
    assert len(summary["source_manifest_sha256"]) == 64
    assert len(summary["source_revision_sha256"]) == 64
    assert len(summary["dataset_manifest_sha256"]) == 64
    assert len(summary["dataset_split_sha256"]) == 64
    assert summary["dataset_split"]["train_test_boundary"] == {
        "training_samples": 40,
        "validation_samples": 0,
        "test_samples": 6,
    }
    assert summary["malicious_clients"] == []
    assert spy.participants_by_round(10) == [list(range(10))]
    assert all(
        record["client_role"] == "honest"
        for record in records
        if record["record_type"] == "client_update"
    )
    assert all(
        record["attack_applied"] is False
        for record in records
        if record["record_type"] == "client_update"
    )


def test_c1_and_c2_use_matched_client_streams_and_c2_preserves_c1_trajectory(pipeline, tmp_path):
    set_malicious(pipeline, {1, 8})
    c1_spy = install_train(pipeline, delegate_to_real=True)
    c1_cfg = make_cfg(
        tmp_path / "c1", attack="sign_flip", rounds=2, seed=29, name="c1", counterfactual="C1"
    )
    c1_cfg["federation"] = {**c1_cfg["federation"], "f_assumed": 2}
    c1_dir = sim.run_experiment(c1_cfg)

    c2_spy = install_train(pipeline, delegate_to_real=True)
    c2_cfg = make_cfg(
        tmp_path / "c2", attack="sign_flip", rounds=2, seed=29, name="c2", counterfactual="C2"
    )
    c2_cfg["federation"] = {**c2_cfg["federation"], "f_assumed": 2}
    c2_dir = sim.run_experiment(c2_cfg)

    c1_records = read_diagnostics(c1_dir)
    c2_records = read_diagnostics(c2_dir)
    c2_summary = json.loads((c2_dir / "summary.json").read_text(encoding="utf-8"))
    c1_rounds = [row for row in c1_records if row["record_type"] == "round_state"]
    c2_rounds = [row for row in c2_records if row["record_type"] == "round_state"]
    assert [row["global_state_after_sha256"] for row in c1_rounds] == [
        row["global_state_after_sha256"] for row in c2_rounds
    ]
    c2_replays = [row for row in c2_records if row["record_type"] == "shadow_replay"]
    assert len(c2_replays) == 4
    assert len(c2_summary["shadow_aggregate_hashes"]) == 2
    assert c2_summary["counterfactual_condition"] == "C2"
    assert all(row["trajectory_preserved"] is True for row in c2_replays)
    assert all(
        row["c1_global_state_sha256_before_shadow"] == row["c1_global_state_sha256_after_shadow"]
        for row in c2_replays
    )
    assert all(row["stream_match"] is True for row in c2_replays)

    c1_updates = [row for row in c1_records if row["record_type"] == "client_update"]
    c2_updates = [row for row in c2_records if row["record_type"] == "client_update"]
    key = lambda row: (row["round_index"], row["client_id"])
    assert {key(row): row["random_stream_id"] for row in c1_updates} == {
        key(row): row["random_stream_id"] for row in c2_updates
    }
    assert {key(row): row["submitted_update_sha256"] for row in c1_updates} == {
        key(row): row["submitted_update_sha256"] for row in c2_updates
    }
    assert all(call["rng_seed"] is not None for call in c1_spy.calls + c2_spy.calls)
    assert len(c2_spy.calls) == len(c1_spy.calls) + 4


def _write_runtime_pair_configs(tmp_path):
    pair_id = "synthetic-pair-seed7"
    configs = []
    for condition in ("C1", "C2"):
        config = make_cfg(
            tmp_path,
            aggregator="fedavg",
            attack="sign_flip",
            rounds=2,
            seed=7,
            name=f"synthetic-{condition}",
            counterfactual=condition,
        )
        config["run"]["output_dir"] = str(tmp_path / "pair-runs")
        config["federation"]["f_assumed"] = 2
        config["counterfactual"]["pair_id"] = pair_id
        path = tmp_path / f"{condition.lower()}.yaml"
        path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
        configs.append(path)
    return configs


def test_run_pair_persists_and_validates_runtime_artifacts(pipeline, tmp_path):
    install_train(pipeline)
    c1_path, c2_path = _write_runtime_pair_configs(tmp_path)
    manifest_path = tmp_path / "pair-manifest.json"

    report, c1_dir, c2_dir = run_validated_pair(c1_path, c2_path, manifest_path, sim.run_experiment)

    assert report["pair_status"] == "completed"
    assert report["execution"]["status"] == "completed"
    assert report["artifact_validation"]["validation"]["valid"] is True
    assert report["artifact_validation"]["runs"]["C1"]["client_update_count"] == 20
    assert report["artifact_validation"]["runs"]["C2"]["shadow_replay_count"] == 4
    assert report["artifact_validation"]["runs"]["C1"]["config_file_sha256"]
    assert report["artifact_validation"]["runs"]["C2"]["metrics_sha256"]

    c1_records = read_diagnostics(c1_dir)
    c2_records = read_diagnostics(c2_dir)
    assert all(record["pair_id"] == report["pair_id"] for record in c1_records + c2_records)
    for run_dir in (c1_dir, c2_dir):
        summary = json.loads((run_dir / "summary.json").read_text())
        assert summary["pair_id"] == report["pair_id"]
        assert summary["source_manifest_verified"] is True
        assert len(summary["dataset_manifest_sha256"]) == 64
        assert len(summary["dataset_split_sha256"]) == 64
        assert json.loads((run_dir / "run_status.json").read_text())["pair_id"] == report["pair_id"]

    stored = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert stored["artifact_validation"] == report["artifact_validation"]
    assert validate_pair_artifacts(c1_dir, c2_dir, stored)["validation"]["valid"] is True


def test_pair_artifact_validation_detects_corruption_after_validation(pipeline, tmp_path):
    install_train(pipeline)
    c1_path, c2_path = _write_runtime_pair_configs(tmp_path)
    manifest_path = tmp_path / "pair-manifest.json"
    report, c1_dir, c2_dir = run_validated_pair(c1_path, c2_path, manifest_path, sim.run_experiment)

    summary_path = c2_dir / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary["pair_id"] = "wrong-pair"
    summary_path.write_text(json.dumps(summary), encoding="utf-8")

    validation = validate_pair_artifacts(c1_dir, c2_dir, report)
    assert validation["validation"]["valid"] is False
    assert any("pair_id" in error for error in validation["validation"]["errors"])
    assert any("summary_sha256 changed" in error for error in validation["validation"]["errors"])


def test_pair_artifact_validation_rejects_duplicate_and_missing_artifacts(pipeline, tmp_path):
    install_train(pipeline)
    c1_path, c2_path = _write_runtime_pair_configs(tmp_path)
    report, c1_dir, c2_dir = run_validated_pair(
        c1_path, c2_path, tmp_path / "pair-manifest.json", sim.run_experiment
    )

    diagnostics_path = c1_dir / "counterfactual.jsonl"
    original_diagnostics = diagnostics_path.read_text(encoding="utf-8")
    diagnostics_path.write_text(
        original_diagnostics + original_diagnostics.splitlines()[0] + "\n",
        encoding="utf-8",
    )
    duplicate_validation = validate_pair_artifacts(c1_dir, c2_dir, report)
    assert duplicate_validation["validation"]["valid"] is False
    assert any("duplicate" in error for error in duplicate_validation["validation"]["errors"])

    diagnostics_path.write_text(original_diagnostics, encoding="utf-8")
    (c2_dir / "metrics.csv").unlink()
    missing_validation = validate_pair_artifacts(c1_dir, c2_dir, report)
    assert missing_validation["validation"]["valid"] is False
    assert any("metrics.csv" in error for error in missing_validation["validation"]["errors"])


def test_c2_execution_failure_leaves_pair_partial_not_completed(pipeline, tmp_path):
    install_train(pipeline)
    c1_path, c2_path = _write_runtime_pair_configs(tmp_path)
    manifest_path = tmp_path / "pair-manifest.json"
    calls = 0

    def fail_c2(config):
        nonlocal calls
        calls += 1
        if config["counterfactual"]["condition"] == "C2":

            def fail_evaluation(*_args, **_kwargs):
                raise RuntimeError("synthetic C2 evaluation failure")

            pipeline["monkeypatch"].setattr(sim, "evaluate", fail_evaluation)
        return sim.run_experiment(config)

    with pytest.raises(PairExecutionError) as raised:
        run_validated_pair(c1_path, c2_path, manifest_path, fail_c2)

    assert calls == 2
    assert raised.value.report["pair_status"] == "partial"
    assert raised.value.report["execution"]["status"] == "partial"
    assert raised.value.report["execution"]["C1"]["status"] == "completed"
    assert raised.value.report["execution"]["C2"]["status"] == "failed"
    stored = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert stored["pair_status"] == "partial"
    c2_dir = tmp_path / "pair-runs" / "synthetic-C2"
    assert json.loads((c2_dir / "run_status.json").read_text())["status"] == "failed"
    failure_records = read_diagnostics(c2_dir)
    assert any(record["record_type"] == "execution_failure" for record in failure_records)
    assert all(record["pair_id"] == stored["pair_id"] for record in failure_records)


def test_identity_c1_matches_c0_under_real_local_training(pipeline, tmp_path):
    set_malicious(pipeline, {1, 8})
    c0_train = install_train(pipeline, delegate_to_real=True)
    c0_cfg = make_cfg(tmp_path / "c0", rounds=2, seed=31, name="c0", counterfactual="C0")
    c0_cfg["attack"]["malicious_fraction"] = 0.0
    c0_dir = sim.run_experiment(c0_cfg)

    c1_train = install_train(pipeline, delegate_to_real=True)
    c1_cfg = make_cfg(
        tmp_path / "identity-c1",
        attack="identity",
        rounds=2,
        seed=31,
        name="identity-c1",
        counterfactual="C1",
    )
    c1_cfg["federation"]["f_assumed"] = 2
    c1_dir = sim.run_experiment(c1_cfg)

    c0_rounds = [row for row in read_diagnostics(c0_dir) if row["record_type"] == "round_state"]
    c1_rounds = [row for row in read_diagnostics(c1_dir) if row["record_type"] == "round_state"]
    assert [row["global_state_after_sha256"] for row in c0_rounds] == [
        row["global_state_after_sha256"] for row in c1_rounds
    ]
    assert all(call["rng_seed"] is not None for call in c0_train.calls + c1_train.calls)


def test_c3_removes_exactly_two_designated_clients_and_trains_eight_honest_clients(
    pipeline, tmp_path
):
    set_malicious(pipeline, {1, 8})
    spy = install_train(pipeline)
    cfg = make_cfg(tmp_path, clients_per_round=8, attack="sign_flip", rounds=1, counterfactual="C3")
    run_dir = sim.run_experiment(cfg)

    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    records = read_diagnostics(run_dir)
    assert summary["designated_malicious_clients"] == [1, 8]
    assert summary["removed_client_ids"] == [1, 8]
    assert summary["active_client_ids"] == [0, 2, 3, 4, 5, 6, 7, 9]
    assert summary["malicious_clients"] == []
    assert spy.participants_by_round(8) == [[0, 2, 3, 4, 5, 6, 7, 9]]
    updates = [row for row in records if row["record_type"] == "client_update"]
    assert all(row["client_role"] == "honest" and not row["attack_applied"] for row in updates)


def test_c2_shadow_aggregation_respects_multikrum_selection_parameters(pipeline, tmp_path):
    set_malicious(pipeline, {1, 8})
    install_train(pipeline)
    cfg = make_cfg(
        tmp_path, aggregator="multi_krum", m=6, attack="sign_flip", rounds=1, counterfactual="C2"
    )
    cfg["federation"]["f_assumed"] = 2
    run_dir = sim.run_experiment(cfg)

    records = read_diagnostics(run_dir)
    round_record = next(row for row in records if row["record_type"] == "round_state")
    replay_record = next(row for row in records if row["record_type"] == "shadow_replay")
    chosen_ids = replay_record["shadow_aggregator_metadata"]["chosen_client_ids"]
    assert len(chosen_ids) == 6
    assert set(chosen_ids).issubset(set(round_record["participants"]))
    assert round_record["f_assumed"] == 2
    assert round_record["multi_krum_m"] == 6


def test_counterfactual_run_rejects_existing_output_without_modification(pipeline, tmp_path):
    run_dir = tmp_path / "existing"
    run_dir.mkdir()
    sentinel = run_dir / "sentinel.txt"
    sentinel.write_text("preserve", encoding="utf-8")
    cfg = make_cfg(tmp_path, name="existing", rounds=1, counterfactual="C0")
    cfg["attack"]["malicious_fraction"] = 0.0
    with pytest.raises(FileExistsError, match="Refusing to overwrite"):
        sim.run_experiment(cfg)
    assert sentinel.read_text(encoding="utf-8") == "preserve"


def test_counterfactual_failure_is_persisted_and_reraised(pipeline, tmp_path):
    def fail_training(*args, **kwargs):
        raise RuntimeError("controlled synthetic training failure")

    pipeline["monkeypatch"].setattr(sim, "train_local", fail_training)
    cfg = make_cfg(tmp_path, attack="sign_flip", rounds=1, counterfactual="C1")
    cfg["federation"]["f_assumed"] = 2
    with pytest.raises(RuntimeError, match="controlled synthetic"):
        sim.run_experiment(cfg)
    run_dir = tmp_path / "run"
    status = json.loads((run_dir / "run_status.json").read_text(encoding="utf-8"))
    event = read_diagnostics(run_dir)[0]
    assert status["status"] == "failed"
    assert event["record_type"] == "execution_failure"
    assert event["error"] == "controlled synthetic training failure"


# --------------------------------------------------------------------------
# 1. Partial participation: expected clients, reproducibly
# --------------------------------------------------------------------------
def test_partial_participation_is_reproducible_and_follows_documented_rule(pipeline, tmp_path):
    seed, rounds, n_clients, k = 11, 6, 10, 4

    def run_once(out_dir, run_seed):
        spy = install_train(pipeline)
        sim.run_experiment(
            make_cfg(
                out_dir, num_clients=n_clients, clients_per_round=k, rounds=rounds, seed=run_seed
            )
        )
        return spy.participants_by_round(k)

    first = run_once(tmp_path / "a", seed)
    second = run_once(tmp_path / "b", seed)
    other = run_once(tmp_path / "c", seed + 100)

    assert first == second, "same seed must give identical participants every round"
    assert first != other, "a different seed must change the schedule"

    # Pin the documented rule: default_rng(seed + round).choice(sorted ids, k, no replacement)
    expected = [
        np.random.default_rng(seed + r)
        .choice(list(range(n_clients)), size=k, replace=False)
        .tolist()
        for r in range(1, rounds + 1)
    ]
    assert first == expected

    for round_ids in first:
        assert len(round_ids) == k and len(set(round_ids)) == k
        assert set(round_ids) <= set(range(n_clients))
    assert len({tuple(sorted(r)) for r in first}) > 1, "selection must vary across rounds"


def test_only_selected_clients_train_each_round(pipeline, tmp_path):
    spy = install_train(pipeline)
    sim.run_experiment(make_cfg(tmp_path, num_clients=10, clients_per_round=3, rounds=4))
    assert len(spy.calls) == 4 * 3


def test_full_participation_trains_every_client_in_sorted_order(pipeline, tmp_path):
    spy = install_train(pipeline)
    sim.run_experiment(make_cfg(tmp_path, num_clients=6, rounds=2))
    assert spy.participants_by_round(6) == [list(range(6))] * 2


def test_selection_does_not_depend_on_client_dict_order():
    a = sim._select_participating_clients([3, 1, 2, 0, 5, 4], 3, 5, 2)
    b = sim._select_participating_clients([0, 1, 2, 3, 4, 5], 3, 5, 2)
    assert a == b


@pytest.mark.parametrize("bad_count", [0, -1, 11, True, 2.5])
def test_invalid_clients_per_round_is_rejected(bad_count):
    with pytest.raises(ValueError, match="clients_per_round"):
        sim._select_participating_clients(range(10), bad_count, seed=1, round_index=1)


@pytest.mark.parametrize("bad_count", [0, 11])
def test_run_experiment_rejects_out_of_range_clients_per_round(pipeline, tmp_path, bad_count):
    install_train(pipeline)
    with pytest.raises(ValueError, match="clients_per_round must be between 1 and num_clients"):
        sim.run_experiment(make_cfg(tmp_path, num_clients=10, clients_per_round=bad_count))


# --------------------------------------------------------------------------
# 2. Malicious participants are counted among the SELECTED clients
# --------------------------------------------------------------------------
def test_malicious_count_is_computed_from_selected_participants(pipeline, tmp_path):
    seed, rounds, n_clients, k = 11, 12, 10, 4
    malicious = {1, 8}
    set_malicious(pipeline, malicious)
    spy = install_train(pipeline)
    run_dir = sim.run_experiment(
        make_cfg(
            tmp_path,
            num_clients=n_clients,
            clients_per_round=k,
            attack="sign_flip",
            rounds=rounds,
            seed=seed,
        )
    )

    expected = [len(malicious & set(ids)) for ids in spy.participants_by_round(k)]
    recorded = read_metrics(run_dir)["num_malicious"].dropna().astype(int).tolist()

    assert recorded == expected
    # Non-vacuous: counts vary with the sample and are not the global total (2).
    assert len(set(expected)) > 1
    assert any(count != len(malicious) for count in expected)
    assert json.loads((run_dir / "summary.json").read_text())["malicious_clients"] == [1, 8]


def test_malicious_participants_helper_intersects_with_selection():
    assert sim._malicious_participants({1, 8}, [0, 1, 3]) == {1}
    assert sim._malicious_participants({1, 8}, [0, 2, 3]) == set()
    assert sim._malicious_participants({1, 8}, [8, 1]) == {1, 8}


# --------------------------------------------------------------------------
# 3. Krum / Multi-Krum: selected indices are translated to real client IDs
# --------------------------------------------------------------------------
def test_krum_helper_translates_positions_to_client_ids():
    ids = sim._map_selected_indices_to_client_ids(KRUM_PARTICIPANTS, [2, 1])
    assert ids == [6, 4]
    assert all(type(i) is int for i in ids)
    assert json.dumps(ids) == "[6, 4]"  # JSON-serialisable even for numpy-int inputs
    numpy_participants = [np.int64(v) for v in KRUM_PARTICIPANTS]
    assert json.dumps(sim._map_selected_indices_to_client_ids(numpy_participants, [2])) == "[6]"


def test_krum_persists_actual_client_ids_not_positions(pipeline, tmp_path):
    run_dir, spy = run_krum_scenario(pipeline, tmp_path, "krum", rounds=2)

    assert [c["cid"] for c in spy.calls[:5]] == KRUM_PARTICIPANTS  # training order
    persisted = persisted_krum_ids(run_dir)
    assert persisted == [[6], [6]]
    assert persisted != [[2], [2]], "array positions must not be recorded as client IDs"
    # And the update that was really aggregated is that of client 6 (offset +2.0).
    assert torch.allclose(pipeline["eval"].weights[0], torch.full((10, 10), 2.0))


def test_multi_krum_persists_actual_client_ids_for_explicit_m(pipeline, tmp_path):
    run_dir, _ = run_krum_scenario(pipeline, tmp_path, "multi_krum", m=2, rounds=1)
    assert persisted_krum_ids(run_dir) == [[6, 4]]
    # uniform mean of client 6 (+2.0) and client 4 (+1.0)
    assert torch.allclose(pipeline["eval"].weights[0], torch.full((10, 10), 1.5))


def test_multi_krum_m_one_selects_only_the_best_client(pipeline, tmp_path):
    run_dir, _ = run_krum_scenario(pipeline, tmp_path, "multi_krum", m=1, rounds=1)
    assert persisted_krum_ids(run_dir) == [[6]]


def test_multi_krum_default_m_is_n_minus_f_minus_two(pipeline, tmp_path):
    # n = 5, f = 1 -> default m = 2
    run_dir, _ = run_krum_scenario(pipeline, tmp_path, "multi_krum", m=None, rounds=1)
    assert persisted_krum_ids(run_dir) == [[6, 4]]


def test_krum_selected_ids_are_always_round_participants(pipeline, tmp_path):
    n_clients, k, rounds = 12, 8, 6
    set_malicious(pipeline, {0})
    spy = install_train(pipeline, positions={c: float(c) for c in range(n_clients)})
    run_dir = sim.run_experiment(
        make_cfg(
            tmp_path,
            num_clients=n_clients,
            clients_per_round=k,
            aggregator="multi_krum",
            m=3,
            rounds=rounds,
            seed=5,
        )
    )
    per_round = spy.participants_by_round(k)
    selected = persisted_krum_ids(run_dir)
    assert len(selected) == rounds
    for participants, chosen in zip(per_round, selected):
        assert len(chosen) == 3 and len(set(chosen)) == 3
        assert set(chosen) <= set(participants)


def test_fedavg_runs_persist_no_krum_column(pipeline, tmp_path):
    install_train(pipeline)
    run_dir = sim.run_experiment(make_cfg(tmp_path, rounds=1))
    assert "krum_selected_clients" not in read_metrics(run_dir).columns


# --------------------------------------------------------------------------
# 4. Label-flipped datasets are really what local training sees
# --------------------------------------------------------------------------
def _label_flip_scenario(pipeline, tmp_path, attack, delegate_to_real=True):
    spy = install_train(pipeline, delegate_to_real=delegate_to_real)
    set_malicious(pipeline, {0, 2})  # client 2 is malicious but NOT selected
    fix_participants(pipeline, [4, 0, 3, 5])  # client 0 is malicious AND selected
    cfg = make_cfg(tmp_path, num_clients=6, clients_per_round=4, attack=attack, rounds=1)
    sim.run_experiment(cfg)
    return {call["cid"]: call for call in spy.calls}


def test_label_flip_wraps_only_participating_malicious_clients(pipeline, tmp_path):
    calls = _label_flip_scenario(pipeline, tmp_path, "label_flip")

    assert set(calls) == {4, 0, 3, 5}, "non-selected malicious client 2 must not train"
    assert calls[0]["flipped"] and calls[0]["dataset_type"] == "LabelFlippedDataset"
    assert calls[0]["labels"] == [7], "class 1 must be relabelled to 7 for the attacker"
    for benign in (4, 3, 5):
        assert not calls[benign]["flipped"]
        assert calls[benign]["labels"] == [1], "benign clients keep their true labels"


def test_label_flip_changes_the_trained_local_update(pipeline, tmp_path):
    """End-to-end with the REAL train_local: the attacker's gradient follows label 7.

    All samples are class 1 with one-hot features, so logits = W[:, 1]. From zero
    weights one SGD step (lr=0.1) on label y moves W[y, 1] by +0.09 and every other
    entry of that column by -0.01.
    """
    calls = _label_flip_scenario(pipeline, tmp_path, "label_flip", delegate_to_real=True)

    attacker = calls[0]["state"]["weight"]
    benign = calls[4]["state"]["weight"]
    assert attacker[7, 1].item() == pytest.approx(0.09, abs=1e-6)
    assert attacker[1, 1].item() == pytest.approx(-0.01, abs=1e-6)
    assert benign[1, 1].item() == pytest.approx(0.09, abs=1e-6)
    assert benign[7, 1].item() == pytest.approx(-0.01, abs=1e-6)


@pytest.mark.parametrize("attack", ["none", "sign_flip", "scale"])
def test_other_attacks_do_not_wrap_datasets(pipeline, tmp_path, attack):
    calls = _label_flip_scenario(pipeline, tmp_path, attack)
    assert not any(call["flipped"] for call in calls.values())
    assert all(call["labels"] == [1] for call in calls.values())


# --------------------------------------------------------------------------
# 5. Infeasible Krum configurations fail clearly and early
# --------------------------------------------------------------------------
def test_infeasible_round_reports_round_counts_and_condition(pipeline, tmp_path):
    spy = install_train(pipeline)
    set_malicious(pipeline, {0})
    fix_participants(
        pipeline,
        {
            1: [1, 2, 3, 4, 5],  # n=5, f=0  feasible
            2: [0, 2, 3, 4, 5],  # n=5, f=1  feasible (5 > 4)
            3: [0, 1, 2, 3],
        },
    )  # n=4, f=1  INFEASIBLE (4 <= 4)
    cfg = make_cfg(tmp_path, num_clients=8, clients_per_round=5, aggregator="krum", rounds=3)

    with pytest.raises(sim.InfeasibleKrumRoundError) as info:
        sim.run_experiment(cfg)

    err = info.value
    assert isinstance(err, ValueError)
    assert (err.round_index, err.n, err.f) == (3, 4, 1)
    message = str(err)
    for fragment in (
        "round 3",
        "4 participating clients",
        "1 malicious participant",
        "n > 2f + 2",
        "aggregator='krum'",
    ):
        assert fragment in message, f"missing {fragment!r} in: {message}"
    assert "f was not reduced" in message and "resampled" in message

    # Fail fast: nothing trained, nothing written.
    assert spy.calls == []
    assert not (tmp_path / "run").exists()


def test_infeasible_krum_with_real_selection_reports_clients_per_round(pipeline, tmp_path):
    spy = install_train(pipeline)
    set_malicious(pipeline, set(range(6)))  # every client malicious -> f == n
    cfg = make_cfg(tmp_path, num_clients=6, clients_per_round=4, aggregator="krum", rounds=2)

    with pytest.raises(sim.InfeasibleKrumRoundError) as info:
        sim.run_experiment(cfg)

    err = info.value
    assert (err.round_index, err.n, err.f) == (1, 4, 4)
    assert "round 1" in str(err) and "clients_per_round=4" in str(err)
    assert spy.calls == []


def test_infeasibility_is_decided_by_selected_participants_not_global_config(pipeline, tmp_path):
    """2 malicious of 10 clients, 6 per round: infeasible only if BOTH are selected."""
    seed, n_clients, k, malicious = 7, 10, 6, {0, 1}

    def independent_selection(rnd):  # independent of the implementation under test
        return set(
            np.random.default_rng(seed + rnd)
            .choice(list(range(n_clients)), size=k, replace=False)
            .tolist()
        )

    first_bad = next(r for r in range(1, 100) if malicious <= independent_selection(r))
    assert first_bad > 1, "scenario must have feasible rounds before the first bad one"

    set_malicious(pipeline, malicious)
    install_train(pipeline)

    # Rounds before the first both-selected round are feasible -> completes normally.
    ok_cfg = make_cfg(
        tmp_path / "ok",
        num_clients=n_clients,
        clients_per_round=k,
        aggregator="krum",
        rounds=first_bad - 1,
        seed=seed,
    )
    run_dir = sim.run_experiment(ok_cfg)
    assert len(persisted_krum_ids(run_dir)) == first_bad - 1

    # Extending the run to the first both-selected round must fail at exactly that round.
    bad_cfg = make_cfg(
        tmp_path / "bad",
        num_clients=n_clients,
        clients_per_round=k,
        aggregator="krum",
        rounds=first_bad + 3,
        seed=seed,
    )
    with pytest.raises(sim.InfeasibleKrumRoundError) as info:
        sim.run_experiment(bad_cfg)
    assert info.value.round_index == first_bad
    assert (info.value.n, info.value.f) == (k, 2)
    assert f"round {first_bad}" in str(info.value)


@pytest.mark.parametrize("bad_m", [0, -3, 8, 50])
def test_multi_krum_infeasible_m_reports_bounds_and_round(pipeline, tmp_path, bad_m):
    spy = install_train(pipeline)
    set_malicious(pipeline, {0})  # n = 10, f = 1 -> allowed 1 <= m <= 7
    cfg = make_cfg(tmp_path, num_clients=10, aggregator="multi_krum", m=bad_m, rounds=2)

    with pytest.raises(sim.InfeasibleKrumRoundError) as info:
        sim.run_experiment(cfg)

    err = info.value
    message = str(err)
    assert (err.round_index, err.n, err.f, err.m) == (1, 10, 1, bad_m)
    assert "round 1" in message and f"m={bad_m}" in message
    assert "1 <= m <= n-f-2" in message and "1 <= m <= 7" in message
    assert spy.calls == []


def test_multi_krum_boundary_m_values_run_under_partial_participation(pipeline, tmp_path):
    # k = 9 selected of 12, one malicious client: f <= 1, so max m is 6 (f=1) or 7 (f=0).
    set_malicious(pipeline, {0})
    install_train(pipeline, positions={c: float(c) for c in range(12)})
    cfg = make_cfg(
        tmp_path,
        num_clients=12,
        clients_per_round=9,
        aggregator="multi_krum",
        m=6,
        rounds=4,
        seed=3,
    )
    run_dir = sim.run_experiment(cfg)
    assert all(len(ids) == 6 for ids in persisted_krum_ids(run_dir))


def test_feasible_partial_participation_krum_completes(pipeline, tmp_path):
    set_malicious(pipeline, {0, 1})  # worst case f = 2 -> needs n >= 7
    install_train(pipeline, positions={c: float(c) for c in range(10)})
    cfg = make_cfg(tmp_path, num_clients=10, clients_per_round=7, aggregator="krum", rounds=5)
    run_dir = sim.run_experiment(cfg)
    assert [len(ids) for ids in persisted_krum_ids(run_dir)] == [1] * 5


def test_non_krum_aggregators_are_never_subject_to_krum_feasibility(pipeline, tmp_path):
    # n = 3 with f = 3 would be infeasible for Krum, but FedAvg must be unaffected.
    set_malicious(pipeline, {0, 1, 2, 3})
    install_train(pipeline)
    cfg = make_cfg(tmp_path, num_clients=4, clients_per_round=3, aggregator="fedavg", rounds=2)
    run_dir = sim.run_experiment(cfg)
    assert len(read_metrics(run_dir)["num_malicious"].dropna()) == 2


# --------------------------------------------------------------------------
# Remediation of the independent C1/C2 runtime audit (M-1 .. M-5, L-1) and the
# protocol-v2 extensions (validation hold-out, per-client streams, round diagnostics)
# --------------------------------------------------------------------------
from securefl.counterfactual_pair import (  # noqa: E402
    _update_pair_manifest,
    reconcile_pair_manifest,
)


def test_m1_artifacts_from_another_execution_are_rejected(pipeline, tmp_path):
    install_train(pipeline)
    c1_path, c2_path = _write_runtime_pair_configs(tmp_path)
    report, c1_dir, c2_dir = run_validated_pair(
        c1_path, c2_path, tmp_path / "pair-manifest.json", sim.run_experiment
    )
    for run_dir in (c1_dir, c2_dir):
        assert json.loads((run_dir / "summary.json").read_text())["execution_id"] == (
            report["execution_id"]
        )
        assert all(r["execution_id"] == report["execution_id"] for r in read_diagnostics(run_dir))
    stale_expectation = {**report, "execution_id": "0" * 32}
    stale_expectation.pop("artifact_validation")
    result = validate_pair_artifacts(c1_dir, c2_dir, stale_expectation)
    assert result["validation"]["valid"] is False
    assert any("not bound to this pair execution" in e for e in result["validation"]["errors"])


def _rewrite_records(run_dir, mutate):
    path = run_dir / "counterfactual.jsonl"
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    mutate(records)
    path.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in records), "utf-8")


def _fresh_pair(pipeline, tmp_path):
    install_train(pipeline)
    c1_path, c2_path = _write_runtime_pair_configs(tmp_path)
    report, c1_dir, c2_dir = run_validated_pair(
        c1_path, c2_path, tmp_path / "pair-manifest.json", sim.run_experiment
    )
    expectation = {k: v for k, v in report.items() if k != "artifact_validation"}
    return expectation, c1_dir, c2_dir


def test_m2_global_state_chain_break_is_detected(pipeline, tmp_path):
    expectation, c1_dir, c2_dir = _fresh_pair(pipeline, tmp_path)

    def break_chain(records):
        for record in records:
            if record["record_type"] == "round_state" and record["round_index"] == 1:
                record["global_state_after_sha256"] = "c" * 64

    _rewrite_records(c1_dir, break_chain)
    errors = validate_pair_artifacts(c1_dir, c2_dir, expectation)["validation"]["errors"]
    assert any("global-state chain broken" in e for e in errors)


def test_m2_summary_semantics_are_cross_checked(pipeline, tmp_path):
    expectation, c1_dir, c2_dir = _fresh_pair(pipeline, tmp_path)
    summary_path = c2_dir / "summary.json"
    summary = json.loads(summary_path.read_text())
    summary["malicious_clients"] = []
    summary["attack_type"] = "scale"
    summary["attack_execution"] = "legacy"
    summary_path.write_text(json.dumps(summary), encoding="utf-8")
    errors = validate_pair_artifacts(c1_dir, c2_dir, expectation)["validation"]["errors"]
    assert any("malicious_clients" in e for e in errors)
    assert any("attack_type" in e for e in errors)
    assert any("attack_execution" in e for e in errors)


@pytest.mark.parametrize(
    "field",
    ["client_update_sha256", "submitted_update_sha256", "local_model_state_sha256"],
)
def test_m4_corrupted_client_hash_is_detected(pipeline, tmp_path, field):
    expectation, c1_dir, c2_dir = _fresh_pair(pipeline, tmp_path)

    def corrupt(records):
        for record in records:
            if record["record_type"] == "client_update":
                record[field] = "d" * 64
                break

    _rewrite_records(c2_dir, corrupt)
    errors = validate_pair_artifacts(c1_dir, c2_dir, expectation)["validation"]["errors"]
    assert any(field in e for e in errors)


def test_m4_altered_rng_metadata_is_detected(pipeline, tmp_path):
    expectation, c1_dir, c2_dir = _fresh_pair(pipeline, tmp_path)

    def alter(records):
        for record in records:
            if record["record_type"] == "client_update":
                record["random_stream_seed"] = 12345
                break

    _rewrite_records(c1_dir, alter)
    errors = validate_pair_artifacts(c1_dir, c2_dir, expectation)["validation"]["errors"]
    assert any("RNG provenance" in e for e in errors)


def test_m4_missing_round_is_detected(pipeline, tmp_path):
    expectation, c1_dir, c2_dir = _fresh_pair(pipeline, tmp_path)
    _rewrite_records(
        c1_dir,
        lambda records: records.__setitem__(
            slice(None),
            [r for r in records if not (r.get("round_index") == 2)],
        ),
    )
    errors = validate_pair_artifacts(c1_dir, c2_dir, expectation)["validation"]["errors"]
    assert any("incomplete or unexpected" in e or "missing" in e for e in errors)


@pytest.mark.parametrize(
    "artifact", ["config.json", "run_status.json", "summary.json", "counterfactual.jsonl"]
)
def test_m4_each_missing_required_artifact_is_detected(pipeline, tmp_path, artifact):
    expectation, c1_dir, c2_dir = _fresh_pair(pipeline, tmp_path)
    (c1_dir / artifact).unlink()
    errors = validate_pair_artifacts(c1_dir, c2_dir, expectation)["validation"]["errors"]
    assert any(artifact in e for e in errors)


def test_m3_interruption_marks_pair_interrupted_and_reconcile_reports_it(pipeline, tmp_path):
    install_train(pipeline)
    c1_path, c2_path = _write_runtime_pair_configs(tmp_path)
    manifest_path = tmp_path / "pair-manifest.json"

    def interrupt_c2(config, execution_id=None):
        if config["counterfactual"]["condition"] == "C2":
            raise KeyboardInterrupt
        return sim.run_experiment(config, execution_id=execution_id)

    with pytest.raises(KeyboardInterrupt):
        run_validated_pair(c1_path, c2_path, manifest_path, interrupt_c2)
    stored = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert stored["pair_status"] == "interrupted"
    assert stored["execution"]["C2"]["status"] == "interrupted"
    assert reconcile_pair_manifest(manifest_path)["classification"] == "not_completed"


def test_m3_run_interrupted_mid_round_records_interrupted_status(pipeline, tmp_path):
    def interrupting_train(*_args, **_kwargs):
        raise KeyboardInterrupt

    pipeline["monkeypatch"].setattr(sim, "train_local", interrupting_train)
    cfg = make_cfg(tmp_path, rounds=1, name="interrupted")
    with pytest.raises(KeyboardInterrupt):
        sim.run_experiment(cfg)
    status = json.loads((tmp_path / "interrupted" / "run_status.json").read_text())
    assert status["status"] == "interrupted"


def test_reconcile_classifies_running_manifest_as_incomplete(tmp_path):
    manifest = tmp_path / "m.json"
    manifest.write_text(json.dumps({"pair_status": "running"}), encoding="utf-8")
    assert reconcile_pair_manifest(manifest)["classification"] == "incomplete"


def test_reconcile_completed_pair_and_detects_later_edits(pipeline, tmp_path):
    install_train(pipeline)
    c1_path, c2_path = _write_runtime_pair_configs(tmp_path)
    manifest_path = tmp_path / "pair-manifest.json"
    _, _, c2_dir = run_validated_pair(c1_path, c2_path, manifest_path, sim.run_experiment)
    assert reconcile_pair_manifest(manifest_path)["classification"] == "completed"
    (c2_dir / "metrics.csv").write_text("round,accuracy,macro_f1\n1,1,1\n", encoding="utf-8")
    assert (
        reconcile_pair_manifest(manifest_path)["classification"]
        == "completed_but_artifacts_changed"
    )


def test_l1_manifest_replacement_by_another_writer_is_detected(tmp_path):
    manifest = tmp_path / "m.json"
    report = {
        "schema_version": "securefl-c1-c2-pair-validation/v1",
        "validator_sha256": "v",
        "pair_id": "p",
        "configurations": {},
        "execution_id": "e",
    }
    from securefl.counterfactual_pair import write_pair_manifest

    write_pair_manifest(report, manifest)
    import hashlib as _hashlib

    sha = _hashlib.sha256(manifest.read_bytes()).hexdigest()
    sha = _update_pair_manifest(manifest, {**report, "pair_status": "running"}, sha)
    # Another process rewrites the manifest with identical ownership fields.
    manifest.write_text(json.dumps({**report, "pair_status": "foreign"}), encoding="utf-8")
    with pytest.raises(PairExecutionError, match="bytes changed"):
        _update_pair_manifest(manifest, {**report, "pair_status": "completed"}, sha)
    assert json.loads(manifest.read_text())["pair_status"] == "foreign"


def test_m5_client_training_order_does_not_change_streams_or_results(pipeline, tmp_path):
    """Per-client streams make results independent of client iteration order."""
    set_malicious(pipeline, {1, 8})
    results = []
    for order_name, order in (("sorted", list(range(10))), ("permuted", [7, 2, 9, 0, 5, 1, 8, 3, 6, 4])):
        install_train(pipeline, delegate_to_real=True)
        fix_participants(pipeline, order)
        cfg = make_cfg(
            tmp_path / order_name, attack="sign_flip", rounds=2, seed=11, name="run",
            counterfactual="C1",
        )
        cfg["federation"]["f_assumed"] = 2
        run_dir = sim.run_experiment(cfg)
        updates = {
            (r["round_index"], r["client_id"]): r["submitted_update_sha256"]
            for r in read_diagnostics(run_dir)
            if r["record_type"] == "client_update"
        }
        finals = [
            r["global_state_after_sha256"]
            for r in read_diagnostics(run_dir)
            if r["record_type"] == "round_state"
        ]
        results.append((updates, finals))
    assert results[0][0] == results[1][0]
    assert results[0][1] == results[1][1]


def test_m4_pair_with_real_local_trainer_validates(pipeline, tmp_path):
    install_train(pipeline, delegate_to_real=True)
    c1_path, c2_path = _write_runtime_pair_configs(tmp_path)
    report, _, _ = run_validated_pair(
        c1_path, c2_path, tmp_path / "pair-manifest.json", sim.run_experiment
    )
    assert report["pair_status"] == "completed"
    assert report["artifact_validation"]["validation"]["valid"] is True


def test_source_manifest_gate_refuses_to_run(pipeline, tmp_path):
    install_train(pipeline)
    pipeline["monkeypatch"].setattr(
        "securefl.provenance.verify_source_manifest",
        lambda root, manifest_path=None: {"valid": False, "errors": ["synthetic stale"]},
    )
    with pytest.raises(RuntimeError, match="Source revision manifest"):
        sim.run_experiment(make_cfg(tmp_path, rounds=1, name="gated"))
    assert not (tmp_path / "gated").exists()


def test_per_client_stream_scheme_without_counterfactual_condition(pipeline, tmp_path):
    spy = install_train(pipeline)
    cfg = make_cfg(tmp_path, rounds=2, name="streams", aggregator="krum")
    cfg["run"]["rng_scheme"] = "per_client_stream"
    cfg["federation"]["f_assumed"] = 2
    run_dir = sim.run_experiment(cfg)
    assert all(call["rng_seed"] is not None for call in spy.calls)
    summary = json.loads((run_dir / "summary.json").read_text())
    assert summary["random_stream_scheme"].startswith("sha256(")
    rounds = [
        json.loads(line)
        for line in (run_dir / "round_diagnostics.jsonl").read_text().splitlines()
    ]
    assert [r["round"] for r in rounds] == [1, 2]
    assert all(len(r["krum_scores"]) == 10 for r in rounds)
    assert all(len(r["selected_clients"]) == 1 for r in rounds)
    metrics = read_metrics(run_dir)
    assert list(metrics["round"]) == [1, 2]  # one consolidated row per round
    assert metrics["num_selected"].tolist() == [1, 1]


def test_validation_holdout_is_disjoint_and_recorded(pipeline, tmp_path):
    install_train(pipeline)

    class LabelledDataset(TaggedDataset):
        def __init__(self, size):
            super().__init__(-1, size=size)
            self.targets = np.arange(size) % NUM_CLASSES

    def fake_load(name, root, download=True):
        raw = Path(root) / "MNIST" / "raw"
        raw.mkdir(parents=True, exist_ok=True)
        (raw / "train-images-idx3-ubyte").write_bytes(b"synthetic")
        return LabelledDataset(50), TaggedDataset(-1, size=6)

    sys.modules["securefl.data.datasets"].load_dataset = fake_load

    def pool_partition(dataset, num_clients, mode, alpha=0.5, seed=42, min_samples=1):
        from securefl.data.partition import iid_partition

        parts = iid_partition(dataset, num_clients, seed)
        for cid, part in parts.items():
            part.cid = cid
        return parts

    pipeline["monkeypatch"].setattr("securefl.data.partition.partition_dataset", pool_partition)

    def tagged_spy(model, dataset, config, device, method="fedavg", *, rng_seed=None):
        state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        return state, 0.5, len(dataset)

    pipeline["monkeypatch"].setattr(sim, "train_local", tagged_spy)
    cfg = make_cfg(tmp_path, rounds=1, name="holdout")
    cfg["data"]["validation_size"] = 10
    cfg["data"]["validation_seed"] = 3
    run_dir = sim.run_experiment(cfg)
    summary = json.loads((run_dir / "summary.json").read_text())
    boundary = summary["dataset_split"]["train_test_boundary"]
    assert boundary["training_samples"] == 40
    assert boundary["validation_samples"] == 10
    assert summary["dataset_split"]["source_training_file_samples"] == 50
    assert summary["dataset_split"]["validation_holdout"]["validation_samples"] == 10
    assert len(pipeline["eval"].weights) == 2  # test + validation evaluation in one round
    metrics = read_metrics(run_dir)
    assert metrics["train_loss"].tolist() == [0.5]

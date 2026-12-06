"""Unit tests for protocol-v2 additions: hold-out split, metrics, Krum scores,
attack formulas, line-ending-independent source hashing and config validation."""

from __future__ import annotations

import copy

import numpy as np
import pytest
import torch
from torch.utils.data import Dataset, TensorDataset

from securefl.aggregators.aggregation import krum, krum_scores
from securefl.attacks.attacks import (
    scale_update,
    scaled_sign_flip_update,
    sign_flip_update,
)
from securefl.data.datasets import MaterializedDataset, materialize
from securefl.data.partition import dirichlet_partition, iid_partition
from securefl.data.splits import holdout_indices, split_train_validation
from securefl.evaluation.metrics import evaluate, source_class_recall, targeted_flip_rate
from securefl.provenance import build_source_manifest, verify_source_manifest
from securefl.validation import validate_config


class LabelledToy(Dataset):
    def __init__(self, n=600):
        self.targets = np.arange(n) % 10

    def __len__(self):
        return len(self.targets)

    def __getitem__(self, index):
        return torch.tensor([float(index)]), int(self.targets[index])


# ---------------------------------------------------------------- split
def test_holdout_split_sizes_disjoint_and_complete():
    train, val = holdout_indices(60_000, 5_000, 0)
    assert len(train) == 55_000 and len(val) == 5_000
    assert not set(train) & set(val)
    assert sorted(train + val) == list(range(60_000))


def test_holdout_split_is_deterministic_and_seed_dependent():
    assert holdout_indices(1000, 100, 7) == holdout_indices(1000, 100, 7)
    assert holdout_indices(1000, 100, 7)[1] != holdout_indices(1000, 100, 8)[1]


@pytest.mark.parametrize("size", [-1, 1000, 1001])
def test_holdout_split_rejects_invalid_sizes(size):
    with pytest.raises(ValueError):
        holdout_indices(1000, size, 0)


def test_split_subsets_expose_targets_and_partition_only_the_pool():
    data = LabelledToy()
    pool, val, identity = split_train_validation(data, 100, 0)
    assert len(pool) == 500 and len(val) == 100
    assert identity["validation_samples"] == 100
    assert len(identity["validation_indices_sha256"]) == 64
    np.testing.assert_array_equal(pool.targets, data.targets[pool.indices])
    for parts in (iid_partition(pool, 5, seed=1), dirichlet_partition(pool, 5, 0.5, seed=1)):
        covered = sorted(pool.indices[i] for p in parts.values() for i in p.indices)
        assert covered == sorted(pool.indices)  # every pool sample exactly once
        assert not set(covered) & set(val.indices)  # no validation leakage


def test_materialize_preserves_values_and_targets():
    base = TensorDataset(torch.randn(7, 1, 2, 2), torch.arange(7) % 3)
    base.targets = torch.arange(7) % 3
    cached = materialize(base)
    assert isinstance(cached, MaterializedDataset)
    for index in range(7):
        assert torch.equal(cached[index][0], base[index][0])
        assert cached[index][1] == int(base[index][1])


# ---------------------------------------------------------------- metrics
class FixedModel(torch.nn.Module):
    def __init__(self, logits):
        super().__init__()
        self.logits = logits
        self.dummy = torch.nn.Parameter(torch.zeros(1))

    def forward(self, x):
        return self.logits[x.long().view(-1)]


def test_evaluate_reports_loss_and_confusion():
    logits = torch.full((4, 10), -10.0)
    logits[0, 1] = logits[1, 7] = logits[2, 2] = logits[3, 7] = 10.0
    data = TensorDataset(torch.arange(4), torch.tensor([1, 1, 2, 7]))
    result = evaluate(FixedModel(logits), data, torch.device("cpu"))
    assert result["accuracy"] == pytest.approx(0.75)
    assert result["loss"] > 0
    confusion = result["confusion_matrix"]
    assert confusion[1][1] == 1 and confusion[1][7] == 1
    assert targeted_flip_rate(confusion, 1, 7) == pytest.approx(0.5)
    assert source_class_recall(confusion, 1) == pytest.approx(0.5)
    assert targeted_flip_rate(confusion, 3, 7) is None  # no class-3 samples


# ---------------------------------------------------------------- Krum
def _states(points):
    return [{"w": torch.tensor([float(p)])} for p in points]


def test_krum_scores_match_hand_computation():
    global_state = {"w": torch.tensor([0.0])}
    clients = _states([0, 1, 3, 10, 100])
    scores = krum_scores(global_state, clients, f=1).tolist()
    # n=5, f=1 -> each score sums the 2 nearest squared distances
    assert scores == pytest.approx([1 + 9, 1 + 4, 4 + 9, 49 + 81, 8100 + 9409])
    _, chosen, returned = krum(global_state, clients, f=1, return_scores=True)
    assert chosen == [1]
    assert returned == pytest.approx(scores)


def test_multi_krum_averages_exactly_the_m_best():
    global_state = {"w": torch.tensor([0.0])}
    clients = _states([0, 1, 3, 10, 100, 2, 4, 5, 6, 7])
    result, chosen = krum(global_state, clients, f=2, multi=True, m=6)
    assert len(chosen) == 6 and 4 not in chosen  # the far outlier is never selected
    expected = torch.stack([clients[i]["w"] for i in chosen]).mean()
    assert torch.allclose(result["w"], expected.view(1))


# ---------------------------------------------------------------- attacks
def test_attack_formulas():
    g = {"w": torch.tensor([1.0, 2.0])}
    local = {"w": torch.tensor([2.0, 0.0])}  # delta = (1, -2)
    assert torch.equal(scale_update(g, local, 10.0)["w"], torch.tensor([11.0, -18.0]))
    assert torch.equal(sign_flip_update(g, local)["w"], torch.tensor([0.0, 4.0]))
    assert torch.equal(scaled_sign_flip_update(g, local, 3.0)["w"], torch.tensor([-2.0, 8.0]))
    assert torch.equal(local["w"], torch.tensor([2.0, 0.0]))  # input not mutated


# ---------------------------------------------------------------- provenance
def test_source_hash_is_line_ending_independent(tmp_path):
    lf, crlf = tmp_path / "lf", tmp_path / "crlf"
    for root, newline in ((lf, b"\n"), (crlf, b"\r\n")):
        (root / "src").mkdir(parents=True)
        (root / "src" / "a.py").write_bytes(newline.join([b"x = 1", b"y = 2", b""]))
    assert (
        build_source_manifest(lf)["aggregate_sha256"]
        == build_source_manifest(crlf)["aggregate_sha256"]
    )


def test_schema_one_manifests_still_verify_with_raw_bytes(tmp_path):
    import hashlib
    import json

    (tmp_path / "a.py").write_bytes(b"x = 1\r\n")
    manifest = build_source_manifest(tmp_path)
    manifest["schema_version"] = 1
    manifest["files"] = [{"path": "a.py", "sha256": hashlib.sha256(b"x = 1\r\n").hexdigest()}]
    from securefl.provenance import _aggregate_digest

    manifest["aggregate_sha256"] = _aggregate_digest(manifest["files"])
    path = tmp_path / "reports" / "SOURCE_REVISION_MANIFEST.json"
    path.parent.mkdir()
    path.write_text(json.dumps(manifest), encoding="utf-8")
    assert verify_source_manifest(tmp_path, path)["valid"]


# ---------------------------------------------------------------- config validation
BASE = {
    "run": {"name": "x", "seed": 1, "rng_scheme": "per_client_stream"},
    "data": {"name": "mnist", "num_clients": 10, "partition": "iid", "validation_size": 5000,
             "validation_seed": 0, "in_memory": True},
    "model": {"name": "mnist_cnn"},
    "training": {"rounds": 1, "local_epochs": 1, "batch_size": 64, "learning_rate": 0.01},
    "federation": {"aggregator": "multi_krum", "f_assumed": 2, "m": 6},
    "attack": {"type": "none", "malicious_fraction": 0.0},
}


def test_protocol_v2_config_is_valid():
    validate_config(copy.deepcopy(BASE))


@pytest.mark.parametrize(
    "section,key,value",
    [
        ("run", "rng_scheme", "random"),
        ("data", "validation_size", -5),
        ("data", "validation_size", True),
        ("data", "in_memory", "yes"),
        ("federation", "m", 2.5),
    ],
)
def test_protocol_v2_config_rejects_invalid_values(section, key, value):
    cfg = copy.deepcopy(BASE)
    cfg[section][key] = value
    with pytest.raises(ValueError):
        validate_config(cfg)


def test_dirichlet_alpha_must_be_positive():
    cfg = copy.deepcopy(BASE)
    cfg["data"].update(partition="dirichlet", dirichlet_alpha=0)
    with pytest.raises(ValueError):
        validate_config(cfg)


# ---------------------------------------------------------------- fast loader equivalence
def _nested_materialized():
    from torch.utils.data import Subset

    from securefl.attacks.attacks import LabelFlippedDataset

    base = MaterializedDataset(torch.randn(300, 1, 4, 4), (np.arange(300) * 7) % 10)
    pool, _, _ = split_train_validation(base, 50, 1)
    client = Subset(pool, list(range(3, 203, 2)))
    return base, client, LabelFlippedDataset(client, 1, 7)


@pytest.mark.parametrize("flipped", [False, True])
def test_tensor_batch_loader_matches_dataloader_exactly(flipped):
    from torch.utils.data import DataLoader

    from securefl.clients.train import _resolve_tensor_view, _TensorBatchLoader

    _, client, flipped_client = _nested_materialized()
    dataset = flipped_client if flipped else client
    g1, g2 = torch.Generator().manual_seed(99), torch.Generator().manual_seed(99)
    reference = DataLoader(dataset, batch_size=16, shuffle=True, generator=g1)
    fast = _TensorBatchLoader(_resolve_tensor_view(dataset), 16, g2)
    for _epoch in range(2):
        pairs = list(zip(reference, fast, strict=True))
        for (x_ref, y_ref), (x_fast, y_fast) in pairs:
            assert torch.equal(x_ref, x_fast)
            assert torch.equal(y_ref, y_fast)
    assert torch.equal(g1.get_state(), g2.get_state())


def test_train_local_fast_path_is_bitwise_identical(monkeypatch):
    import securefl.clients.train as train_module
    from securefl.clients.train import train_local

    _, _, dataset = _nested_materialized()
    model = torch.nn.Sequential(torch.nn.Flatten(), torch.nn.Linear(16, 10))
    config = {"batch_size": 8, "learning_rate": 0.05, "local_epochs": 2}
    fast_state, fast_loss, n = train_local(model, dataset, config, torch.device("cpu"), rng_seed=5)
    monkeypatch.setattr(train_module, "_resolve_tensor_view", lambda _dataset: None)
    slow_state, slow_loss, _ = train_local(model, dataset, config, torch.device("cpu"), rng_seed=5)
    assert n == len(dataset)
    assert fast_loss == slow_loss
    assert all(torch.equal(fast_state[k], slow_state[k]) for k in fast_state)

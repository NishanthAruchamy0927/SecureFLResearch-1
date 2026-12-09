"""Regression tests for defects found during the 2026-12-09 release audit.

R-1  Pair reconciliation resolved a relative dataset root against the *current*
     working directory, so every pair produced in the frozen experiment worktree
     was reported as ``completed_but_artifacts_changed`` from the main checkout.
R-2  The m=6 pilot manifest stores CRLF hashes while git checks the YAML files
     out as LF; the runner must accept exactly those two encodings and nothing else.
R-3  Characterisation of non-finite client updates (documented limitation): Krum
     and Multi-Krum exclude a minority NaN/inf update; FedAvg has no guard.
"""
from __future__ import annotations

import hashlib
import importlib.util
import math
import os
from pathlib import Path

import pytest
import torch

from securefl.aggregators.aggregation import fedavg, krum
from securefl.counterfactual_pair import dataset_root_matches

ROOT = Path(__file__).resolve().parents[1]


# R-1 -------------------------------------------------------------------------
def _abs(*parts: str) -> str:
    anchor = "C:\\" if os.name == "nt" else "/"
    return str(Path(anchor, *parts))


def test_relative_root_matches_recorded_root_from_another_checkout():
    assert dataset_root_matches(_abs("SecureFLResearch-exp", "data", "raw"), "data/raw")
    assert dataset_root_matches(_abs("elsewhere", "repo", "data", "raw"), "./data/raw")


def test_relative_root_rejects_different_tail():
    assert not dataset_root_matches(_abs("repo", "data", "other"), "data/raw")
    assert not dataset_root_matches(_abs("repo", "raw"), "data/raw")


def test_absolute_configured_root_requires_exact_match():
    root = _abs("datasets", "mnist")
    assert dataset_root_matches(root, root)
    assert not dataset_root_matches(_abs("other", "mnist"), root)


@pytest.mark.parametrize("recorded", [None, "", 3, "data/raw"])
def test_missing_or_relative_recorded_root_is_rejected(recorded):
    assert not dataset_root_matches(recorded, "data/raw")


def test_frozen_campaign_pairs_reconcile_from_main_checkout():
    manifests = sorted((ROOT / "results_v2_pairs" / "manifests").glob("*.json"))
    if not manifests:
        pytest.skip("protocol-v2 pair artefacts not present")
    from securefl.counterfactual_pair import reconcile_pair_manifest

    cwd = os.getcwd()
    try:
        os.chdir(ROOT)
        result = reconcile_pair_manifest(manifests[0])
    finally:
        os.chdir(cwd)
    assert result["classification"] == "completed", result["reasons"]


# R-2 -------------------------------------------------------------------------
def _load_runner():
    spec = importlib.util.spec_from_file_location("run_pilot_mk_m6", ROOT / "scripts" / "run_pilot_mk_m6.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_manifest_match_accepts_lf_and_crlf_only(tmp_path):
    runner = _load_runner()
    text = b"run:\n  seed: 43\n"
    path = tmp_path / "c.yaml"
    path.write_bytes(text)
    assert runner.manifest_match(path, hashlib.sha256(text).hexdigest()) == "raw"
    assert runner.manifest_match(path, hashlib.sha256(text.replace(b"\n", b"\r\n")).hexdigest()) == "crlf"
    assert runner.manifest_match(path, hashlib.sha256(b"run:\n  seed: 44\n").hexdigest()) is None


def test_all_m6_pilot_configs_match_their_manifest():
    runner = _load_runner()
    import json

    manifest = json.loads((ROOT / "configs" / "pilot_mk_m6" / "manifest.json").read_text(encoding="utf-8"))
    for entry in manifest["configs"]:
        assert runner.manifest_match(ROOT / "configs" / "pilot_mk_m6" / entry["file"], entry["sha256"]) is not None


# Label flipping acts on a client-local view only -------------------------------
def test_label_flipped_view_flips_only_source_and_leaves_base_data_untouched():
    from torch.utils.data import TensorDataset

    from securefl.attacks.attacks import LabelFlippedDataset

    labels = torch.tensor([0, 1, 1, 7, 3, 1])
    base = TensorDataset(torch.arange(6, dtype=torch.float32).unsqueeze(1), labels.clone())
    view = LabelFlippedDataset(base, source=1, target=7)
    assert len(view) == len(base)
    assert [view[i][1] for i in range(len(view))] == [0, 7, 7, 7, 3, 7]
    assert [torch.equal(view[i][0], base[i][0]) for i in range(len(view))] == [True] * 6
    # The underlying dataset (shared with evaluation code) is never mutated.
    assert torch.equal(base.tensors[1], labels)


# R-3 -------------------------------------------------------------------------
def _states(values):
    return [{"w": torch.tensor(v, dtype=torch.float32)} for v in values]


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -float("inf")])
def test_krum_never_selects_single_nonfinite_update(bad):
    global_state = {"w": torch.zeros(3)}
    honest = [[0.10, 0.10, 0.10], [0.11, 0.09, 0.10], [0.09, 0.11, 0.10], [0.10, 0.12, 0.09],
              [0.12, 0.10, 0.11], [0.10, 0.10, 0.12]]
    clients = _states(honest + [[bad, 0.0, 0.0]])
    aggregated, chosen = krum(global_state, clients, f=1)
    assert chosen[0] != 6
    assert torch.isfinite(aggregated["w"]).all()
    aggregated, chosen = krum(global_state, clients, f=1, multi=True, m=3)
    assert 6 not in chosen
    assert torch.isfinite(aggregated["w"]).all()


def test_fedavg_propagates_nonfinite_update_documented_limitation():
    """FedAvg has no tensor-value guard; a NaN update poisons the average.

    This is intentional characterisation, not desired behaviour: the hashed
    experiment source is kept byte-identical to the campaign revision, and every
    protocol-v2 run was checked to contain only finite updates (verify_final_results V11).
    """
    out = fedavg(_states([[1.0], [float("nan")]]), [1, 1])
    assert math.isnan(float(out["w"][0]))

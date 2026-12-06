"""Unit tests for the protocol-v2 statistics in scripts/analyze_protocol_v2.py."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

_SPEC = importlib.util.spec_from_file_location(
    "analyze_protocol_v2", Path(__file__).resolve().parents[1] / "scripts" / "analyze_protocol_v2.py"
)
analysis = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(analysis)


def test_exact_sign_flip_p_matches_hand_computation():
    # All 5 differences positive: only the all-plus and all-minus assignments are as extreme.
    assert analysis.exact_sign_flip_p(np.array([1.0, 2.0, 3.0, 4.0, 5.0])) == pytest.approx(2 / 32)
    # Ten same-sign differences: the smallest attainable p is 2/1024.
    assert analysis.exact_sign_flip_p(np.arange(1.0, 11.0)) == pytest.approx(2 / 1024)
    # All-zero differences: every assignment ties, so p = 1.
    assert analysis.exact_sign_flip_p(np.zeros(4)) == 1.0


def test_exact_sign_flip_p_counts_ties_in_mixed_case():
    diffs = np.array([1.0, -1.0, 2.0])
    signs = [np.array(s) for s in np.array(np.meshgrid(*[[1, -1]] * 3)).T.reshape(-1, 3)]
    expected = sum(abs((diffs * s).mean()) >= abs(diffs.mean()) - 1e-12 for s in signs) / 8
    assert analysis.exact_sign_flip_p(diffs) == pytest.approx(expected)


def test_holm_adjustment_is_monotone_and_capped():
    adjusted = analysis.holm([0.01, 0.04, 0.03, 0.5])
    # Sorted: 0.01*4=0.04, 0.03*3=0.09, 0.04*2=0.08 -> max(0.09, 0.08)=0.09, 0.5*1=0.5
    assert adjusted == pytest.approx([0.04, 0.09, 0.09, 0.5])
    assert analysis.holm([0.9, 0.8]) == pytest.approx([1.0, 1.0])


def test_bootstrap_ci_is_deterministic_and_brackets_mean():
    diffs = np.array([1.0, 2.0, 3.0, 4.0, 10.0])
    first = analysis.bootstrap_ci(diffs)
    assert first == analysis.bootstrap_ci(diffs)
    assert first[0] <= diffs.mean() <= first[1]


def test_paired_contrast_aligns_by_seed_and_reports_effects():
    frame = pd.DataFrame({
        "seed": [1, 2, 3, 1, 2, 3, 4],
        "aggregator": ["krum"] * 3 + ["fedavg"] * 4,
        "attack": ["scale"] * 7,
        "accuracy": [0.90, 0.92, 0.91, 0.50, 0.40, 0.45, 0.99],
    })
    result = analysis.paired(frame, {"aggregator": "krum"}, {"aggregator": "fedavg"}, "accuracy")
    assert result["n"] == 3 and result["seeds"] == "1 2 3"  # seed 4 has no partner
    assert result["mean_diff_pp"] == pytest.approx(((0.40 + 0.52 + 0.46) / 3) * 100)
    assert result["n_positive"] == 3
    assert result["p_exact_permutation"] == pytest.approx(2 / 8)
    sd = np.std([40.0, 52.0, 46.0], ddof=1)
    assert result["cohens_dz"] == pytest.approx(result["mean_diff_pp"] / sd)


def test_confirmatory_family_has_twelve_rows_and_holm_only_on_valid_tests():
    rows = []
    for seed in range(43, 46):
        for agg, acc in (("fedavg", 0.5), ("krum", 0.9), ("multi_krum", 0.95)):
            for attack in ("none", "scale", "sign_flip", "label_flip"):
                rows.append({"seed": seed, "aggregator": agg, "attack": attack,
                             "accuracy": acc + seed * 1e-3 * (agg == "krum")})
    table = analysis.confirmatory(pd.DataFrame(rows))
    assert len(table) == 12
    assert table["p_holm"].notna().all()
    assert (table["p_holm"] >= table["p_exact_permutation"]).all()


def test_confirmatory_handles_no_data():
    table = analysis.confirmatory(pd.DataFrame())
    assert len(table) == 12
    assert table["p_holm"].isna().all()
    assert not table["significant_holm_0.05"].any()


def test_t_interval_requires_two_values():
    assert all(np.isnan(analysis.t_interval(np.array([1.0]))))
    low, high = analysis.t_interval(np.array([1.0, 3.0]))
    assert low < 2.0 < high

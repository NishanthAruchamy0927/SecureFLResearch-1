"""Krum / Multi-Krum feasibility tests.

Krum requires  n > 2f + 2.
Multi-Krum additionally requires  1 <= m <= n - f - 2  (default m = n - f - 2).

An infeasible configuration must fail loudly with an informative error. It must
never silently reduce f, clamp m, or change the algorithm.
"""
from __future__ import annotations

import pytest
import torch

from securefl.aggregators.aggregation import (
    KrumFeasibilityError,
    check_krum_feasibility,
    krum,
)


def _updates(n: int) -> tuple[dict, list[dict]]:
    """n distinct 1-D updates at positions 0, 1, 2, ... around a zero global model."""
    global_state = {"w": torch.tensor([0.0])}
    return global_state, [{"w": torch.tensor([float(i)])} for i in range(n)]


# --------------------------------------------------------------------------
# check_krum_feasibility: boundaries
# --------------------------------------------------------------------------
@pytest.mark.parametrize("f", [0, 1, 2, 3, 5])
def test_krum_boundary_n_equals_two_f_plus_two_is_rejected(f):
    n = 2 * f + 2
    with pytest.raises(KrumFeasibilityError, match=r"n > 2f \+ 2") as info:
        check_krum_feasibility(n, f)
    assert (info.value.n, info.value.f) == (n, f)
    assert info.value.condition == "n > 2f + 2"


@pytest.mark.parametrize("f", [0, 1, 2, 3, 5])
def test_krum_boundary_n_equals_two_f_plus_three_is_accepted(f):
    assert check_krum_feasibility(2 * f + 3, f) == 1


@pytest.mark.parametrize("n,f", [(1, 0), (2, 0), (3, 1), (4, 1), (6, 2), (2, 5)])
def test_krum_rejects_small_n(n, f):
    with pytest.raises(KrumFeasibilityError):
        check_krum_feasibility(n, f)


@pytest.mark.parametrize("bad_f", [-1, 1.0, 1.5, "1", None, True, False])
def test_krum_rejects_invalid_f_type_or_sign(bad_f):
    with pytest.raises(ValueError, match="non-negative integer"):
        check_krum_feasibility(10, bad_f)


def test_krum_error_message_reports_n_f_and_required_n():
    with pytest.raises(KrumFeasibilityError) as info:
        check_krum_feasibility(4, 1)
    message = str(info.value)
    assert "n=4" in message and "f=1" in message and "n >= 5" in message


def test_feasibility_error_is_a_value_error():
    # Backward compatibility: callers that catch ValueError keep working.
    assert issubclass(KrumFeasibilityError, ValueError)


# --------------------------------------------------------------------------
# Multi-Krum m bounds
# --------------------------------------------------------------------------
@pytest.mark.parametrize("n,f", [(5, 1), (7, 1), (9, 2), (3, 0), (10, 0), (11, 3)])
def test_multi_krum_default_m_is_n_minus_f_minus_two(n, f):
    assert check_krum_feasibility(n, f, multi=True) == n - f - 2
    assert check_krum_feasibility(n, f, multi=True, m=None) == n - f - 2


@pytest.mark.parametrize("n,f", [(5, 1), (7, 1), (9, 2), (11, 3)])
def test_multi_krum_accepts_every_m_in_range(n, f):
    for m in range(1, n - f - 2 + 1):
        assert check_krum_feasibility(n, f, multi=True, m=m) == m


@pytest.mark.parametrize("n,f", [(5, 1), (7, 1), (9, 2)])
def test_multi_krum_rejects_m_zero_negative_and_above_maximum(n, f):
    upper = n - f - 2
    for bad_m in (0, -1, -100, upper + 1, upper + 10):
        with pytest.raises(KrumFeasibilityError, match=r"1 <= m <= n-f-2") as info:
            check_krum_feasibility(n, f, multi=True, m=bad_m)
        err = info.value
        assert (err.n, err.f, err.m) == (n, f, bad_m)
        assert err.condition == "1 <= m <= n-f-2"
        assert f"m={bad_m}" in str(err)
        assert f"1 <= m <= {upper}" in str(err)


@pytest.mark.parametrize("bad_m", [1.0, 2.5, "2", True, False, [1]])
def test_multi_krum_rejects_non_integer_m(bad_m):
    with pytest.raises(ValueError, match="m must be an integer"):
        check_krum_feasibility(9, 1, multi=True, m=bad_m)


def test_plain_krum_ignores_m_and_selects_one():
    assert check_krum_feasibility(9, 1, multi=False, m=3) == 1


def test_multi_krum_still_requires_n_greater_than_two_f_plus_two():
    with pytest.raises(KrumFeasibilityError, match=r"n > 2f \+ 2"):
        check_krum_feasibility(4, 1, multi=True, m=1)


# --------------------------------------------------------------------------
# krum(): the same checks are enforced at the point of use, before any work
# --------------------------------------------------------------------------
def test_krum_function_raises_feasibility_error_on_equality():
    global_state, updates = _updates(4)
    with pytest.raises(KrumFeasibilityError, match=r"n > 2f \+ 2"):
        krum(global_state, updates, f=1)


def test_krum_function_does_not_silently_reduce_f():
    # n=4 would be feasible for f=0 but is infeasible for f=1: must raise,
    # not fall back to f=0.
    global_state, updates = _updates(4)
    assert krum(global_state, updates, f=0)[1]  # feasible with f=0
    with pytest.raises(KrumFeasibilityError):
        krum(global_state, updates, f=1)


def test_multi_krum_function_does_not_silently_clamp_m():
    global_state, updates = _updates(7)  # f=1 -> max m = 4
    _, chosen = krum(global_state, updates, f=1, multi=True, m=4)
    assert len(chosen) == 4
    with pytest.raises(KrumFeasibilityError, match=r"1 <= m <= n-f-2"):
        krum(global_state, updates, f=1, multi=True, m=5)


def test_multi_krum_function_default_selects_n_minus_f_minus_two():
    global_state, updates = _updates(8)  # f=2 -> default m = 4
    _, chosen = krum(global_state, updates, f=2, multi=True)
    assert len(chosen) == 4


def test_primary_multi_krum_parameter_n10_f2_selects_six_updates():
    global_state, updates = _updates(10)

    assert check_krum_feasibility(10, 2, multi=True, m=6) == 6
    result, chosen = krum(global_state, updates, f=2, multi=True, m=6)

    assert len(chosen) == 6
    assert torch.allclose(
        result["w"],
        torch.stack([updates[index]["w"] for index in chosen]).mean(dim=0),
    )


@pytest.mark.parametrize("bad_m", [0, 7, 8])
def test_primary_multi_krum_n10_f2_rejects_m_outside_approved_bound(bad_m):
    with pytest.raises(KrumFeasibilityError, match=r"1 <= m <= n-f-2"):
        check_krum_feasibility(10, 2, multi=True, m=bad_m)


def test_multi_krum_score_neighbors_are_distinct_from_selection_count(monkeypatch):
    global_state, updates = _updates(10)
    original_topk = torch.topk
    requested_neighbors = []

    def recording_topk(input, k, *args, **kwargs):
        requested_neighbors.append(k)
        return original_topk(input, k, *args, **kwargs)

    monkeypatch.setattr(torch, "topk", recording_topk)
    _, chosen = krum(global_state, updates, f=2, multi=True, m=5)

    assert requested_neighbors == [6] * 10
    assert len(chosen) == 5


def test_primary_multi_krum_selection_is_deterministic_for_fixed_updates():
    global_state, updates = _updates(10)

    first_result, first_chosen = krum(global_state, updates, f=2, multi=True, m=6)
    second_result, second_chosen = krum(global_state, updates, f=2, multi=True, m=6)

    assert first_chosen == second_chosen
    assert torch.equal(first_result["w"], second_result["w"])


def test_krum_function_returns_positions_relative_to_the_input_list():
    # Documented contract: krum() returns indices into client_states, not IDs.
    global_state = {"w": torch.tensor([0.0])}
    positions = [100.0, 1.0, 2.0, 3.5, 50.0]
    updates = [{"w": torch.tensor([p])} for p in positions]
    _, chosen = krum(global_state, updates, f=1)
    assert chosen == [2]

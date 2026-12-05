"""FedAvg sample-weight validation tests.

FedAvg must reject every weight that is not a finite, strictly positive real
number, and the total weight must also be finite and strictly positive.
"""
from __future__ import annotations

from decimal import Decimal
from fractions import Fraction

import numpy as np
import pytest
import torch

from securefl.aggregators.aggregation import fedavg


def _states(n: int = 2) -> list[dict]:
    return [{"w": torch.tensor([float(i + 1)])} for i in range(n)]


# --------------------------------------------------------------------------
# Rejected weights
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "bad_weight",
    [
        float("nan"),
        np.float32("nan"),
        np.float64("nan"),
        float("inf"),
        float("-inf"),
        np.float32("inf"),
        np.float64("-inf"),
    ],
    ids=["nan", "np32-nan", "np64-nan", "+inf", "-inf", "np32+inf", "np64-inf"],
)
@pytest.mark.parametrize("position", [0, 1])
def test_fedavg_rejects_nan_and_infinite_weights(bad_weight, position):
    weights = [1, 1]
    weights[position] = bad_weight
    with pytest.raises(ValueError, match="finite"):
        fedavg(_states(), weights)


@pytest.mark.parametrize(
    "bad_weight",
    [0, 0.0, -1, -0.5, np.int64(0), np.float32(-2.0), Fraction(-1, 3), -(10**30)],
    ids=["int0", "float0", "int-1", "float-0.5", "np-int0", "np32-2", "frac-neg", "bigneg"],
)
@pytest.mark.parametrize("position", [0, 1])
def test_fedavg_rejects_zero_and_negative_weights(bad_weight, position):
    weights = [1, 1]
    weights[position] = bad_weight
    with pytest.raises(ValueError, match="strictly positive"):
        fedavg(_states(), weights)


@pytest.mark.parametrize(
    "bad_weight",
    [True, False, np.bool_(True), np.bool_(False)],
    ids=["True", "False", "np-True", "np-False"],
)
def test_fedavg_rejects_boolean_weights(bad_weight):
    # bool is a subclass of int in Python, so it must be rejected explicitly.
    with pytest.raises(ValueError, match="real number"):
        fedavg(_states(), [bad_weight, 1])


@pytest.mark.parametrize(
    "bad_weight",
    ["3", b"3", None, [1], (1,), {"n": 1}, 1 + 0j, Decimal(2), torch.tensor(2.0), object()],
    ids=["str", "bytes", "None", "list", "tuple", "dict", "complex", "Decimal", "tensor", "object"],
)
def test_fedavg_rejects_non_numeric_weights(bad_weight):
    with pytest.raises(ValueError, match="real number"):
        fedavg(_states(), [1, bad_weight])


def test_fedavg_rejects_integer_too_large_for_a_float():
    with pytest.raises(ValueError, match="finite"):
        fedavg(_states(), [1, 10**400])


def test_fedavg_rejects_non_finite_total_even_if_each_weight_is_finite():
    # Each weight is finite and positive, but their sum overflows to +inf.
    with pytest.raises(ValueError, match="total sample weight must be finite"):
        fedavg(_states(), [1.0e308, 1.0e308])


def test_fedavg_error_identifies_the_offending_weight():
    with pytest.raises(ValueError, match=r"index 2"):
        fedavg(_states(3), [1, 1, float("nan")])


def test_fedavg_validation_happens_before_aggregation_output():
    # A rejected call must not return a partial/NaN-contaminated result.
    with pytest.raises(ValueError):
        fedavg(_states(), [float("nan"), 1])


# --------------------------------------------------------------------------
# Accepted weights (regression: validation must not reject legitimate input)
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "weights",
    [
        [1, 3],
        [1.0, 3.0],
        [np.int64(1), np.int64(3)],
        [np.float32(1.0), np.float32(3.0)],
        [np.float64(1.0), np.float64(3.0)],
        [Fraction(1), Fraction(3)],
        (1, 3),
        [1e-300, 3e-300],
    ],
    ids=["int", "float", "np-int64", "np-float32", "np-float64", "Fraction", "tuple", "tiny"],
)
def test_fedavg_accepts_finite_positive_real_weights(weights):
    a = {"w": torch.tensor([1.0])}
    b = {"w": torch.tensor([3.0])}
    out = fedavg([a, b], weights)
    assert torch.allclose(out["w"], torch.tensor([2.5]))
    assert torch.isfinite(out["w"]).all()


def test_fedavg_accepts_large_but_finite_weights():
    out = fedavg(_states(), [1.0e300, 1.0e300])
    assert torch.allclose(out["w"], torch.tensor([1.5]))


def test_fedavg_still_rejects_length_mismatch_and_empty():
    with pytest.raises(ValueError, match="must match"):
        fedavg(_states(2), [1])
    with pytest.raises(ValueError, match="nonempty"):
        fedavg([], [])

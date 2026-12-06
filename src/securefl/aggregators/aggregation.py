from __future__ import annotations

import math
from numbers import Real

import torch


def _validate_sample_weights(weights) -> None:
    """Require every FedAvg weight to be a finite, strictly positive real number.

    Rejected (``ValueError``): ``bool`` (including ``numpy.bool_``), any non-real
    type, NaN, +/-infinity, integers too large for a float, zero and negatives.
    The message names the offending index and value.
    """
    for index, weight in enumerate(weights):
        where = f"weight at index {index} is {weight!r}"
        if isinstance(weight, bool) or not isinstance(weight, Real):
            raise ValueError(
                "Each sample weight must be a real number (bool and non-numeric types "
                f"are rejected); {where}")
        try:
            finite = math.isfinite(weight)
        except OverflowError:  # e.g. an int too large to convert to float
            finite = False
        if not finite:
            raise ValueError(f"Each sample weight must be finite (no NaN/inf); {where}")
        if weight <= 0:
            raise ValueError(f"Each sample weight must be strictly positive; {where}")


def fedavg(state_dicts: list[dict], weights: list[int]) -> dict:
    """Sample-count-weighted FedAvg state-dictionary aggregation.

    Floating-point tensors are weighted by ``weights``. Integer tensors and other
    non-floating tensor buffers are copied from the first state dictionary rather
    than numerically averaged.

    Every weight must be a finite, strictly positive real number (see
    ``_validate_sample_weights``) and the total weight must also be finite and
    strictly positive; otherwise ``ValueError`` is raised before any aggregation.
    """
    if not state_dicts:
        raise ValueError("state_dicts must be nonempty")
    if len(state_dicts) != len(weights):
        raise ValueError("The number of state dictionaries must match the number of weights")
    _validate_sample_weights(weights)

    reference_keys = set(state_dicts[0].keys())
    for index, state in enumerate(state_dicts):
        if set(state.keys()) != reference_keys:
            raise ValueError("All state dictionaries must have identical key sets")
        for key, value in state.items():
            if not isinstance(value, torch.Tensor):
                raise ValueError(f"State value for key '{key}' must be a torch.Tensor")
            reference = state_dicts[0][key]
            if not isinstance(reference, torch.Tensor):
                raise ValueError(f"Reference state value for key '{key}' must be a torch.Tensor")
            if value.shape != reference.shape:
                raise ValueError(f"Tensor shape mismatch for state key '{key}'")
            if value.dtype != reference.dtype:
                raise ValueError(f"Tensor dtype mismatch for state key '{key}'")

    try:
        total = float(sum(weights))
    except OverflowError:
        total = math.inf
    if not math.isfinite(total) or total <= 0:
        raise ValueError(
            f"The total sample weight must be finite and strictly positive; got {total!r}")

    result = {}
    for key in state_dicts[0]:
        if torch.is_floating_point(state_dicts[0][key]):
            result[key] = sum(sd[key] * (w / total) for sd, w in zip(state_dicts, weights))
        else:
            result[key] = state_dicts[0][key].clone()
    return result


def _flatten_update(global_state: dict, client_state: dict) -> torch.Tensor:
    """Flatten the difference for floating-point state-dictionary entries.

    Supplied models contain trainable floating tensors only, so this is equivalent
    to flattening their parameters. If a future model adds floating buffers, those
    entries are intentionally included because this implementation operates on the
    floating-point state dictionary, not only ``model.parameters()``.
    """
    return torch.cat([(client_state[k] - global_state[k]).reshape(-1).float()
                      for k in global_state if torch.is_floating_point(global_state[k])])


class KrumFeasibilityError(ValueError):
    """Raised when (n, f[, m]) violates the Krum / Multi-Krum requirements.

    Subclasses ``ValueError`` so existing ``except ValueError`` handlers still work.
    Attributes: ``n`` (updates), ``f`` (assumed Byzantine), ``m`` (Multi-Krum
    selection size as requested, or ``None``) and ``condition`` (the violated
    inequality, ``"n > 2f + 2"`` or ``"1 <= m <= n-f-2"``).
    """

    def __init__(self, message: str, *, n: int, f: int, m: int | None, condition: str):
        super().__init__(message)
        self.n, self.f, self.m, self.condition = n, f, m, condition


def check_krum_feasibility(n: int, f: int, multi: bool = False, m: int | None = None) -> int:
    """Validate Krum / Multi-Krum parameters and return how many updates are selected.

    * Krum requires ``n > 2f + 2`` (``f >= 0``); it selects exactly one update.
    * Multi-Krum additionally requires ``1 <= m <= n - f - 2``; ``m=None`` means the
      default ``m = n - f - 2``. ``m`` is ignored when ``multi`` is false.

    Infeasible parameters raise :class:`KrumFeasibilityError`. Nothing is clamped,
    ``f`` is never reduced and no fallback algorithm is used.
    """
    if isinstance(f, bool) or not isinstance(f, int) or f < 0:
        raise ValueError("f must be a non-negative integer")
    if n <= 2 * f + 2:
        raise KrumFeasibilityError(
            f"Krum requires n > 2f + 2 and f >= 0, but n={n}, f={f} "
            f"(need n >= {2 * f + 3} for f={f})",
            n=n, f=f, m=m if multi else None, condition="n > 2f + 2")
    if not multi:
        return 1
    max_m = n - f - 2
    selected_count = max_m if m is None else m
    if isinstance(selected_count, bool) or not isinstance(selected_count, int):
        raise ValueError("m must be an integer")
    if selected_count < 1 or selected_count > max_m:
        raise KrumFeasibilityError(
            f"Multi-Krum requires 1 <= m <= n-f-2, but m={selected_count} with n={n}, "
            f"f={f} (allowed: 1 <= m <= {max_m})",
            n=n, f=f, m=selected_count, condition="1 <= m <= n-f-2")
    return selected_count


def krum_scores(global_state: dict, client_states: list[dict], f: int) -> torch.Tensor:
    """Return the Krum score of every update (lower is more central).

    ``score(i) = sum of squared L2 distances from update i to its n - f - 2 nearest
    other updates`` (Blanchard et al., 2017). The computation is unchanged from the
    historical implementation (float32 ``torch.cdist``) so that historical and new
    selections remain comparable.
    """
    n = len(client_states)
    updates = torch.stack([_flatten_update(global_state, s) for s in client_states])
    distances = torch.cdist(updates, updates, p=2).pow(2)
    neighbours = n - f - 2
    scores = []
    for i in range(n):
        vals = torch.cat([distances[i, :i], distances[i, i + 1:]])
        scores.append(torch.topk(vals, k=neighbours, largest=False).values.sum())
    return torch.stack(scores)


def krum(global_state: dict, client_states: list[dict], f: int = 0,
         multi: bool = False, m: int | None = None, *, return_scores: bool = False):
    """Krum / Multi-Krum selection followed by uniform averaging of the selected updates.

    Returns ``(aggregated_state, chosen)`` where ``chosen`` holds POSITIONS in
    ``client_states`` (0-based), best score first -- not client IDs. Callers that
    pass a subset of clients must translate positions to IDs themselves.
    With ``return_scores=True`` a third element, the list of per-position Krum scores,
    is returned. Ties are broken by position (stable sort), so selection is
    deterministic. Feasibility is enforced up front by :func:`check_krum_feasibility`.
    """
    n = len(client_states)
    selected_count = check_krum_feasibility(n, f, multi=multi, m=m)

    scores = krum_scores(global_state, client_states, f)
    chosen = torch.argsort(scores, stable=True)[:selected_count].tolist()
    selected = [client_states[i] for i in chosen]
    aggregated = fedavg(selected, [1] * len(selected))
    if return_scores:
        return aggregated, chosen, [float(value) for value in scores]
    return aggregated, chosen

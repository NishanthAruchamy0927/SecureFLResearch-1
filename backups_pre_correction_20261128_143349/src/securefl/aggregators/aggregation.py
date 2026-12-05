from __future__ import annotations

from numbers import Real

import torch


def fedavg(state_dicts: list[dict], weights: list[int]) -> dict:
    """Sample-count-weighted FedAvg state-dictionary aggregation.

    Floating-point tensors are weighted by ``weights``. Integer tensors and other
    non-floating tensor buffers are copied from the first state dictionary rather
    than numerically averaged.
    """
    if not state_dicts:
        raise ValueError("state_dicts must be nonempty")
    if len(state_dicts) != len(weights):
        raise ValueError("The number of state dictionaries must match the number of weights")
    if any(isinstance(weight, bool) or not isinstance(weight, Real) or weight <= 0
           for weight in weights):
        raise ValueError("Each sample weight must be strictly positive")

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

    total = float(sum(weights))
    if total <= 0:
        raise ValueError("The total sample weight must be strictly positive")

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


def krum(global_state: dict, client_states: list[dict], f: int = 0,
         multi: bool = False, m: int | None = None):
    n = len(client_states)
    if isinstance(f, bool) or not isinstance(f, int) or f < 0:
        raise ValueError("f must be a non-negative integer")
    if n <= 2 * f + 2:
        raise ValueError("Krum requires n > 2f + 2 and f >= 0")

    updates = torch.stack([_flatten_update(global_state, s) for s in client_states])
    distances = torch.cdist(updates, updates, p=2).pow(2)
    scores = []
    neighbours = n - f - 2
    for i in range(n):
        vals = torch.cat([distances[i, :i], distances[i, i+1:]])
        scores.append(torch.topk(vals, k=neighbours, largest=False).values.sum())

    if multi:
        selected_count = n - f - 2 if m is None else m
        if isinstance(selected_count, bool) or not isinstance(selected_count, int):
            raise ValueError("m must be an integer")
        if selected_count < 1 or selected_count > n - f - 2:
            raise ValueError("Multi-Krum requires 1 <= m <= n-f-2")
    else:
        selected_count = 1

    chosen = torch.argsort(torch.stack(scores))[:selected_count].tolist()
    selected = [client_states[i] for i in chosen]
    return fedavg(selected, [1] * len(selected)), chosen

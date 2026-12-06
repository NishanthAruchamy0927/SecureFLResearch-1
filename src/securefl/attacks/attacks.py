from __future__ import annotations
import copy
import math
import torch
from torch.utils.data import Dataset

"""Attack transformations.

Notation: ``w_t`` is the round-start global state, ``w_i`` the honestly trained local
state of client ``i`` and ``delta_i = w_i - w_t`` its update. Model-update attacks
replace the submitted state; data-poisoning attacks change what the client trains on.

* scale (model replacement / boosting):  submitted = w_t + lambda * delta_i
* sign_flip:                              submitted = w_t - delta_i
* scaled_sign_flip:                       submitted = w_t - lambda * delta_i
* label_flip (targeted data poisoning):   train on labels with y == source -> target
* identity (bookkeeping control):         submitted = w_i
"""


def label_flip(labels: torch.Tensor, source: int = 1, target: int = 7) -> torch.Tensor:
    out = labels.clone()
    out[out == source] = target
    return out

def scale_update(global_state: dict, client_state: dict, factor: float) -> dict:
    """Return ``w_t + factor * (w_i - w_t)`` for floating tensors; others are copied."""
    out = copy.deepcopy(client_state)
    for key in global_state:
        if torch.is_floating_point(global_state[key]):
            out[key] = global_state[key] + factor * (client_state[key] - global_state[key])
    return out

def sign_flip_update(global_state: dict, client_state: dict) -> dict:
    """Historical sign-flip: reverse the full update direction (factor -1)."""
    return scale_update(global_state, client_state, -1.0)


def scaled_sign_flip_update(global_state: dict, client_state: dict,
                            factor: float) -> dict:
    """Reverse and scale a local update: ``w_t - factor * (w_i - w_t)``.

    ``factor`` must be finite and strictly positive; it is the magnitude of the
    reversed update relative to the honest update (``factor=1`` equals ``sign_flip``).
    """
    if isinstance(factor, bool) or not isinstance(factor, (int, float)):
        raise ValueError("scale factor must be a real number")
    if not math.isfinite(float(factor)) or float(factor) <= 0:
        raise ValueError("scale factor must be finite and strictly positive")
    return scale_update(global_state, client_state, -float(factor))


def identity_update(global_state: dict, client_state: dict) -> dict:
    """Identity/no-op attack control: submit the unchanged local update."""
    del global_state
    return copy.deepcopy(client_state)


def _flatten_update(global_state: dict, client_state: dict) -> torch.Tensor:
    tensors = [(client_state[key] - global_state[key]).reshape(-1).float()
               for key in global_state
               if torch.is_floating_point(global_state[key])]
    if not tensors:
        return torch.empty(0)
    return torch.cat(tensors)


def alie_update(global_state: dict, benign_states: list[dict], z: float = 1.0) -> dict:
    """Construct a coordinate-wise ALIE-style update from benign model updates.

    Formula: for each floating tensor coordinate, use
    ``u_coordinate = mean_coordinate - z * std_coordinate``.
    This implementation requires benign states and is not an omniscient server-side
    advantage beyond the explicit supplied benign-state set.
    """
    if isinstance(z, bool) or not isinstance(z, (int, float)):
        raise ValueError("z must be a real number")
    z = float(z)
    if not math.isfinite(z):
        raise ValueError("z must be finite")
    if not benign_states:
        raise ValueError("benign_states must be nonempty")

    reference = set(global_state)
    updates = []
    for state in benign_states:
        if set(state) != reference:
            raise ValueError("All benign states must have identical key sets")
        updates.append(_flatten_update(global_state, state))
    stacked = torch.stack(updates)
    mean = stacked.mean(dim=0)
    std = stacked.std(dim=0, unbiased=False)
    malicious_flat = mean - z * std

    result = copy.deepcopy(global_state)
    offset = 0
    for key in global_state:
        tensor = global_state[key]
        if torch.is_floating_point(tensor):
            count = tensor.numel()
            result[key] = (global_state[key] + malicious_flat[offset:offset + count]
                           .reshape_as(tensor)).to(tensor.dtype)
            offset += count
    return result


def ipm_update(global_state: dict, benign_states: list[dict], epsilon: float = 0.1) -> dict:
    """Construct an IPM update with ``global - epsilon * benign_mean_direction``.

    ``epsilon`` is a positive finite scaling parameter. The attacker requires the
    benign aggregate/trajectory supplied explicitly by ``benign_states``.
    """
    if isinstance(epsilon, bool) or not isinstance(epsilon, (int, float)):
        raise ValueError("epsilon must be a real number")
    epsilon = float(epsilon)
    if not math.isfinite(epsilon) or epsilon <= 0:
        raise ValueError("epsilon must be finite and strictly positive")
    if not benign_states:
        raise ValueError("benign_states must be nonempty")

    benign_mean = {}
    reference = set(global_state)
    for state in benign_states:
        if set(state) != reference:
            raise ValueError("All benign states must have identical key sets")
    for key in global_state:
        if torch.is_floating_point(global_state[key]):
            benign_mean[key] = torch.stack([state[key] - global_state[key]
                                            for state in benign_states]).mean(dim=0)

    result = copy.deepcopy(global_state)
    for key, direction in benign_mean.items():
        result[key] = (global_state[key] - epsilon * direction).to(global_state[key].dtype)
    return result


def choose_malicious_clients(num_clients: int, fraction: float, seed: int = 42) -> set[int]:
    if not 0 <= fraction < 1:
        raise ValueError("malicious_fraction must be in [0, 1)")
    import numpy as np
    rng = np.random.default_rng(seed)
    count = int(num_clients * fraction)
    return set(rng.choice(num_clients, size=count, replace=False).tolist()) if count else set()


class LabelFlippedDataset(Dataset):
    """Client-local dataset view that flips one source class to a target class."""
    def __init__(self, dataset, source: int = 1, target: int = 7):
        self.dataset = dataset
        self.source = int(source)
        self.target = int(target)
        self.indices = list(range(len(dataset)))
    def __len__(self):
        return len(self.dataset)
    def __getitem__(self, index):
        x, y = self.dataset[index]
        y = int(y)
        if y == self.source:
            y = self.target
        return x, y

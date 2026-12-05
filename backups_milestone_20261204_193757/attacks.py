from __future__ import annotations
import copy
import torch
from torch.utils.data import Dataset

def label_flip(labels: torch.Tensor, source: int = 1, target: int = 7) -> torch.Tensor:
    out = labels.clone()
    out[out == source] = target
    return out

def scale_update(global_state: dict, client_state: dict, factor: float) -> dict:
    out = copy.deepcopy(client_state)
    for key in global_state:
        if torch.is_floating_point(global_state[key]):
            out[key] = global_state[key] + factor * (client_state[key] - global_state[key])
    return out

def sign_flip_update(global_state: dict, client_state: dict) -> dict:
    return scale_update(global_state, client_state, -1.0)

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

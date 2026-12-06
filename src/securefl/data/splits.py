"""Fixed train/validation hold-out split for the protocol-v2 experiments.

The official MNIST training file (60,000 images) is split once into a 55,000-image
training pool, which is partitioned among clients, and a 5,000-image server-side
validation set. The official 10,000-image test file is never split, partitioned or
used for any decision; it is only evaluated and reported.

The split is a pure function of ``(training-set size, validation_size, validation_seed)``
so that every run, aggregator and attack sees the *same* validation set and the *same*
client training pool. It is deliberately independent of the run seed.
"""

from __future__ import annotations

import hashlib
import json

import numpy as np
from torch.utils.data import Dataset

SPLIT_ALGORITHM = "securefl.data.splits.holdout_split/v1"


class IndexedSubset(Dataset):
    """A ``Subset`` that also exposes ``targets`` (needed by the partitioners)."""

    def __init__(self, dataset, indices):
        self.dataset = dataset
        self.indices = [int(index) for index in indices]
        base_targets = getattr(dataset, "targets", None)
        if base_targets is None:
            base_targets = getattr(dataset, "labels", None)
        if base_targets is None:
            self.targets = None
        else:
            base = np.asarray(base_targets, dtype=np.int64)
            self.targets = base[np.asarray(self.indices, dtype=np.int64)]

    def __len__(self) -> int:
        return len(self.indices)

    def __getitem__(self, index):
        return self.dataset[self.indices[index]]


def holdout_indices(num_samples: int, validation_size: int, validation_seed: int):
    """Return ``(train_indices, validation_indices)`` as sorted Python lists.

    A permutation from ``numpy.random.default_rng(validation_seed)`` is drawn and the
    first ``validation_size`` positions form the validation set.
    """
    if isinstance(validation_size, bool) or not isinstance(validation_size, int):
        raise ValueError("validation_size must be an integer")
    if isinstance(validation_seed, bool) or not isinstance(validation_seed, int):
        raise ValueError("validation_seed must be an integer")
    if validation_size < 0 or validation_size >= num_samples:
        raise ValueError(
            f"validation_size must satisfy 0 <= validation_size < {num_samples}; "
            f"got {validation_size}"
        )
    permutation = np.random.default_rng(validation_seed).permutation(num_samples)
    validation = sorted(int(i) for i in permutation[:validation_size])
    train = sorted(int(i) for i in permutation[validation_size:])
    return train, validation


def split_train_validation(dataset, validation_size: int, validation_seed: int):
    """Split ``dataset`` into a training pool and a disjoint validation set.

    Returns ``(train_pool, validation_set, identity)``. ``identity`` fingerprints the
    exact index sets so that leakage and drift can be checked from saved artifacts.
    """
    train_idx, val_idx = holdout_indices(len(dataset), validation_size, validation_seed)
    if set(train_idx) & set(val_idx):  # defensive: must be impossible by construction
        raise RuntimeError("Train/validation index sets overlap")
    canonical = json.dumps(
        {
            "algorithm": SPLIT_ALGORITHM,
            "source_samples": len(dataset),
            "validation_seed": validation_seed,
            "validation_indices": val_idx,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    identity = {
        "algorithm": SPLIT_ALGORITHM,
        "source_samples": len(dataset),
        "training_pool_samples": len(train_idx),
        "validation_samples": len(val_idx),
        "validation_seed": validation_seed,
        "validation_indices_sha256": hashlib.sha256(canonical).hexdigest(),
    }
    return IndexedSubset(dataset, train_idx), IndexedSubset(dataset, val_idx), identity

from __future__ import annotations

import hashlib
import json

import numpy as np
from torch.utils.data import Subset


def _labels(dataset) -> np.ndarray:
    if hasattr(dataset, "targets"):
        return np.asarray(dataset.targets, dtype=np.int64)
    if hasattr(dataset, "labels"):
        return np.asarray(dataset.labels, dtype=np.int64)
    raise ValueError("Dataset must expose targets or labels")


def iid_partition(dataset, num_clients: int, seed: int = 42) -> dict[int, Subset]:
    if num_clients < 1:
        raise ValueError("num_clients must be >= 1")
    rng = np.random.default_rng(seed)
    indices = rng.permutation(len(dataset))
    splits = np.array_split(indices, num_clients)
    return {i: Subset(dataset, split.tolist()) for i, split in enumerate(splits)}


def dirichlet_partition(
    dataset,
    num_clients: int,
    alpha: float,
    seed: int = 42,
    min_samples_per_client: int = 1,
    max_attempts: int = 10_000,
) -> dict[int, Subset]:
    if num_clients < 1 or alpha <= 0 or min_samples_per_client < 0:
        raise ValueError("Invalid partition parameters")
    labels = _labels(dataset)
    classes = np.unique(labels)
    rng = np.random.default_rng(seed)
    for _ in range(max_attempts):
        client_indices = [[] for _ in range(num_clients)]
        for cls in classes:
            cls_idx = np.where(labels == cls)[0]
            rng.shuffle(cls_idx)
            proportions = rng.dirichlet(np.repeat(alpha, num_clients))
            # Balance by current client size to avoid severe total-size imbalance.
            proportions = proportions * np.asarray([1.0 / (len(x) + 1) for x in client_indices])
            proportions = proportions / proportions.sum()
            cuts = (np.cumsum(proportions)[:-1] * len(cls_idx)).astype(int)
            for client, chunk in enumerate(np.split(cls_idx, cuts)):
                client_indices[client].extend(chunk.tolist())
        if min(map(len, client_indices)) >= min_samples_per_client:
            return {i: Subset(dataset, sorted(idx)) for i, idx in enumerate(client_indices)}
    raise RuntimeError("Could not satisfy min_samples_per_client; lower it or increase alpha")


def partition_dataset(
    dataset,
    num_clients: int,
    mode: str,
    alpha: float = 0.5,
    seed: int = 42,
    min_samples_per_client: int = 1,
):
    if mode == "iid":
        return iid_partition(dataset, num_clients, seed)
    if mode == "dirichlet":
        return dirichlet_partition(dataset, num_clients, alpha, seed, min_samples_per_client)
    raise ValueError(f"Unknown partition mode: {mode}")


def build_partition_identity(
    dataset,
    clients: dict[int, Subset],
    mode: str,
    seed: int,
    alpha: float = 0.5,
    min_samples_per_client: int = 1,
) -> dict:
    """Fingerprint a complete client assignment and its deterministic generation inputs."""
    normalized_mode = mode.lower()
    if normalized_mode not in {"iid", "dirichlet"}:
        raise ValueError(f"Unknown partition mode: {mode}")
    expected_client_ids = list(range(len(clients)))
    if sorted(clients) != expected_client_ids:
        raise ValueError("Client partition IDs must be contiguous integers starting at zero")

    client_indices: dict[str, list[int]] = {}
    seen: set[int] = set()
    sample_count = len(dataset)
    for client_id in expected_client_ids:
        partition = clients[client_id]
        indices = getattr(partition, "indices", None)
        if indices is None:
            raise ValueError(f"Client {client_id} partition does not expose sample indices")
        normalized_indices = [int(index) for index in indices]
        if any(index < 0 or index >= sample_count for index in normalized_indices):
            raise ValueError(f"Client {client_id} partition contains an out-of-range index")
        if len(normalized_indices) != len(set(normalized_indices)):
            raise ValueError(f"Client {client_id} partition contains duplicate sample indices")
        overlap = seen.intersection(normalized_indices)
        if overlap:
            raise ValueError(f"Client partitions overlap at sample indices: {sorted(overlap)[:10]}")
        seen.update(normalized_indices)
        client_indices[str(client_id)] = normalized_indices

    expected_indices = set(range(sample_count))
    if seen != expected_indices:
        missing = sorted(expected_indices - seen)
        extra = sorted(seen - expected_indices)
        raise ValueError(
            "Client partitions must cover the training dataset exactly once "
            f"(missing={missing[:10]}, extra={extra[:10]})"
        )

    partition_input = {
        "schema_version": 1,
        "algorithm": f"securefl.data.partition.{normalized_mode}_partition/v1",
        "numpy_version": np.__version__,
        "mode": normalized_mode,
        "seed": int(seed),
        "num_clients": len(clients),
        "training_samples": sample_count,
        "dirichlet_alpha": float(alpha) if normalized_mode == "dirichlet" else None,
        "min_samples_per_client": (
            int(min_samples_per_client) if normalized_mode == "dirichlet" else None
        ),
        "client_indices": client_indices,
    }
    canonical = json.dumps(partition_input, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {
        "schema_version": partition_input["schema_version"],
        "algorithm": partition_input["algorithm"],
        "numpy_version": partition_input["numpy_version"],
        "mode": normalized_mode,
        "seed": int(seed),
        "num_clients": len(clients),
        "training_samples": sample_count,
        "validation_samples": 0,
        "dirichlet_alpha": partition_input["dirichlet_alpha"],
        "min_samples_per_client": partition_input["min_samples_per_client"],
        "client_sample_counts": {
            client_id: len(indices) for client_id, indices in client_indices.items()
        },
        "assignments_sha256": hashlib.sha256(canonical).hexdigest(),
    }

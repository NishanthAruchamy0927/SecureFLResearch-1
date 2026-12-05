from __future__ import annotations

import copy
import hashlib
import random
from dataclasses import asdict, dataclass

import numpy as np
import torch


@dataclass(frozen=True)
class ReplayRecord:
    stage: str
    round_index: int
    client_id: int
    actual_update_sha256: str
    honest_update_sha256: str
    shadow_aggregate_sha256: str


def derive_stream_seed(seed: int, namespace: str, round_index: int, client_id: int) -> int:
    """Derive a stable 64-bit seed from an explicit simulation coordinate."""
    if isinstance(seed, bool) or not isinstance(seed, (int, np.integer)):
        raise ValueError("seed must be an integer")
    if not isinstance(namespace, str) or not namespace:
        raise ValueError("namespace must be a nonempty string")
    if isinstance(round_index, bool) or not isinstance(round_index, (int, np.integer)):
        raise ValueError("round_index must be an integer")
    if round_index < 1:
        raise ValueError("round_index must be positive")
    if isinstance(client_id, bool) or not isinstance(client_id, (int, np.integer)):
        raise ValueError("client_id must be an integer")
    payload = f"{int(seed)}:{namespace}:{int(round_index)}:{int(client_id)}".encode()
    return int.from_bytes(hashlib.sha256(payload).digest()[:8], "big")


def stream_identifier(seed: int, namespace: str, round_index: int, client_id: int) -> str:
    derive_stream_seed(seed, namespace, round_index, client_id)
    payload = f"{int(seed)}:{namespace}:{int(round_index)}:{int(client_id)}".encode()
    return hashlib.sha256(payload).hexdigest()


def state_sha256(state: dict) -> str:
    digest = hashlib.sha256()
    for key in sorted(state):
        value = state[key]
        if not isinstance(value, torch.Tensor):
            raise TypeError("State values must be torch tensors")
        digest.update(key.encode("utf-8"))
        digest.update(str(tuple(value.shape)).encode("ascii"))
        digest.update(str(value.dtype).encode("ascii"))
        raw = value.detach().cpu().contiguous().view(torch.uint8).numpy().tobytes()
        digest.update(raw)
    return digest.hexdigest()


def update_sha256(global_state: dict, client_state: dict) -> str:
    """Hash a local model update as tensor-wise state deltas from the round model."""
    if set(global_state) != set(client_state):
        raise ValueError("Global and client states must have identical key sets")
    deltas = {}
    for key, global_tensor in global_state.items():
        client_tensor = client_state[key]
        if not isinstance(global_tensor, torch.Tensor) or not isinstance(
            client_tensor, torch.Tensor
        ):
            raise TypeError("Global and client state values must be torch tensors")
        if global_tensor.shape != client_tensor.shape or global_tensor.dtype != client_tensor.dtype:
            raise ValueError(f"Global and client state mismatch for key {key!r}")
        if torch.is_floating_point(global_tensor):
            deltas[key] = client_tensor.detach().cpu() - global_tensor.detach().cpu()
        else:
            deltas[key] = client_tensor.detach().cpu()
    return state_sha256(deltas)


def deterministic_stream(
    seed: int, namespace: str, round_index: int, client_id: int
) -> np.random.Generator:
    """Create an independent deterministic stream for a client and round."""
    return np.random.default_rng(derive_stream_seed(seed, namespace, round_index, client_id))


def isolated_training_rng(seed: int, device: torch.device):
    """Temporarily seed stochastic training operations without consuming global RNGs."""
    from contextlib import contextmanager

    @contextmanager
    def _isolated():
        python_state = random.getstate()
        numpy_state = np.random.get_state()
        cuda_devices = []
        if device.type == "cuda":
            cuda_devices = [
                device.index if device.index is not None else torch.cuda.current_device()
            ]
        try:
            with torch.random.fork_rng(devices=cuda_devices):
                random.seed(seed)
                np.random.seed(seed % (2**32))
                torch.random.default_generator.manual_seed(seed)
                if device.type == "cuda":
                    with torch.cuda.device(device):
                        torch.cuda.manual_seed(seed)
                yield
        finally:
            random.setstate(python_state)
            np.random.set_state(numpy_state)

    return _isolated()


def replay_honest_update(actual_malicious_update: dict, honest_local_update: dict) -> dict:
    """Return an unchanged honest replay update for C2 shadow analysis."""
    if set(actual_malicious_update) != set(honest_local_update):
        raise ValueError("Actual and honest updates must have identical key sets")
    for key, actual_value in actual_malicious_update.items():
        if actual_value.shape != honest_local_update[key].shape:
            raise ValueError("Actual and honest updates must have identical shapes")
    return copy.deepcopy(honest_local_update)


def shadow_aggregate(
    global_state: dict,
    actual_updates: dict[int, dict],
    weights: dict[int, int],
    honest_replay: dict[int, dict],
    aggregator: str,
    *,
    f_assumed: int = 0,
    multi_krum_m: int | None = None,
) -> tuple[dict, dict]:
    """Compute C2 shadow aggregate without mutating C1 state or trajectory.

    ``actual_updates`` contains C1 updates for all participants. ``honest_replay``
    replaces only designated malicious client IDs with honest replay updates.
    """
    if not actual_updates:
        raise ValueError("actual_updates must be nonempty")
    participants = sorted(actual_updates)
    replay_updates = []
    replay_weights = []
    for client_id in participants:
        replay_updates.append(honest_replay.get(client_id, actual_updates[client_id]))
        replay_weights.append(weights[client_id])

    from securefl.aggregators.aggregation import fedavg, krum

    method = aggregator.lower()
    if method in ("fedavg", "fedprox"):
        return fedavg(replay_updates, replay_weights), {
            "aggregator": method,
            "participants": participants,
        }
    if method in ("krum", "multi_krum"):
        aggregated, chosen = krum(
            global_state,
            replay_updates,
            f=f_assumed,
            multi=(method == "multi_krum"),
            m=multi_krum_m,
        )
        return aggregated, {
            "aggregator": method,
            "participants": participants,
            "chosen_positions": chosen,
            "chosen_client_ids": [participants[index] for index in chosen],
        }
    raise ValueError(f"Unsupported counterfactual aggregator: {aggregator}")


def make_replay_record(
    stage: str,
    round_index: int,
    client_id: int,
    actual_update: dict,
    honest_update: dict,
    shadow_state: dict,
    *,
    global_state: dict | None = None,
    random_stream_id: str | None = None,
) -> dict:
    global_state = {} if global_state is None else global_state
    record = ReplayRecord(
        stage=stage,
        round_index=round_index,
        client_id=client_id,
        actual_update_sha256=(
            update_sha256(global_state, actual_update)
            if global_state
            else state_sha256(actual_update)
        ),
        honest_update_sha256=(
            update_sha256(global_state, honest_update)
            if global_state
            else state_sha256(honest_update)
        ),
        shadow_aggregate_sha256=state_sha256(shadow_state),
    )
    result = asdict(record)
    result["random_stream_id"] = random_stream_id
    return result


def c3_honest_client_ids(all_client_ids: list[int], removed_ids: set[int]) -> list[int]:
    """Return C3 client IDs, preserving sorted identity order."""
    unknown = removed_ids.difference(set(all_client_ids))
    if unknown:
        raise ValueError(f"Removed client IDs are not in the federation: {sorted(unknown)}")
    return [client_id for client_id in sorted(all_client_ids) if client_id not in removed_ids]

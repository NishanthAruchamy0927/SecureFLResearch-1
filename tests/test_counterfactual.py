import random

import numpy as np
import pytest
import torch

from securefl.attacks.attacks import identity_update
from securefl.clients.train import train_local
from securefl.counterfactual import (
    c3_honest_client_ids,
    derive_stream_seed,
    deterministic_stream,
    replay_honest_update,
    shadow_aggregate,
    state_sha256,
    stream_identifier,
    update_sha256,
)


def test_identity_attack_is_exactly_equivalent_to_no_attack():
    global_state = {"w": torch.tensor([1.0])}
    local_state = {"w": torch.tensor([2.0])}
    assert torch.equal(identity_update(global_state, local_state)["w"], local_state["w"])


def test_deterministic_stream_is_reproducible_and_client_specific():
    first = deterministic_stream(42, "partition", 1, 3)
    second = deterministic_stream(42, "partition", 1, 3)
    other = deterministic_stream(42, "partition", 1, 4)
    assert np.array_equal(first.normal(size=5), second.normal(size=5))
    assert not np.array_equal(first.normal(size=5), other.normal(size=5))


def test_deterministic_stream_rejects_invalid_arguments():
    with pytest.raises(ValueError):
        deterministic_stream(True, "partition", 1, 1)
    with pytest.raises(ValueError):
        deterministic_stream(42, "partition", 0, 1)


def test_stream_seed_is_stable_order_independent_and_client_specific():
    first = derive_stream_seed(42, "local_training", 1, 3)
    other_client = derive_stream_seed(42, "local_training", 1, 4)
    other_round = derive_stream_seed(42, "local_training", 2, 3)
    assert first == derive_stream_seed(42, "local_training", 1, 3)
    assert len({first, other_client, other_round}) == 3
    assert stream_identifier(42, "local_training", 1, 3) == stream_identifier(
        42, "local_training", 1, 3
    )
    with pytest.raises(ValueError):
        derive_stream_seed(42, "", 1, 3)


def test_replay_honest_update_is_copy_of_honest_update():
    actual = {"w": torch.tensor([10.0])}
    honest = {"w": torch.tensor([2.0])}
    replay = replay_honest_update(actual, honest)
    assert torch.equal(replay["w"], torch.tensor([2.0]))
    replay["w"].fill_(99)
    assert torch.equal(honest["w"], torch.tensor([2.0]))


def test_replay_rejects_shape_or_key_mismatch():
    with pytest.raises(ValueError):
        replay_honest_update({"w": torch.tensor([1.0])}, {"b": torch.tensor([1.0])})
    with pytest.raises(ValueError):
        replay_honest_update({"w": torch.tensor([1.0])}, {"w": torch.tensor([1.0, 2.0])})


def test_shadow_aggregate_replaces_only_honest_replay_client():
    global_state = {"w": torch.tensor([0.0])}
    actual = {
        0: {"w": torch.tensor([0.0])},
        1: {"w": torch.tensor([100.0])},
    }
    honest_replay = {1: {"w": torch.tensor([2.0])}}
    weights = {0: 1, 1: 1}
    aggregate, metadata = shadow_aggregate(global_state, actual, weights, honest_replay, "fedavg")
    assert torch.allclose(aggregate["w"], torch.tensor([1.0]))
    assert metadata["participants"] == [0, 1]


def test_shadow_aggregate_does_not_mutate_c1_states():
    global_state = {"w": torch.tensor([0.0])}
    actual = {0: {"w": torch.tensor([1.0])}, 1: {"w": torch.tensor([10.0])}}
    before = state_sha256(actual[1])
    shadow_aggregate(global_state, actual, {0: 1, 1: 1}, {1: {"w": torch.tensor([2.0])}}, "fedavg")
    assert state_sha256(actual[1]) == before


def test_c3_removes_only_designated_malicious_clients():
    assert c3_honest_client_ids([0, 1, 2, 3, 4, 5, 6, 7, 8, 9], {4, 6}) == [0, 1, 2, 3, 5, 7, 8, 9]


def test_c3_rejects_unknown_removed_ids():
    with pytest.raises(ValueError):
        c3_honest_client_ids([0, 1, 2], {9})


def test_update_hash_is_consistent_and_detects_changed_update():
    global_state = {"w": torch.tensor([1.0, 2.0])}
    update = {"w": torch.tensor([1.5, 2.5])}
    changed = {"w": torch.tensor([1.5, 2.6])}
    assert update_sha256(global_state, update) == update_sha256(
        global_state, {key: value.clone() for key, value in update.items()}
    )
    assert update_sha256(global_state, update) != update_sha256(global_state, changed)


class TinyDataset(torch.utils.data.Dataset):
    def __len__(self):
        return 6

    def __getitem__(self, index):
        features = torch.tensor([float(index), 1.0])
        return features, index % 2


def _tiny_model():
    torch.manual_seed(100)
    return torch.nn.Linear(2, 2)


def test_train_local_rng_is_reproducible_independent_and_restores_global_state():
    dataset = TinyDataset()
    model = _tiny_model()
    config = {"batch_size": 2, "learning_rate": 0.01, "local_epochs": 2, "momentum": 0.0}
    torch.manual_seed(777)
    global_state_before = torch.random.get_rng_state().clone()
    python_state_before = random.getstate()
    numpy_state_before = np.random.get_state()
    first, _, _ = train_local(
        model,
        dataset,
        config,
        torch.device("cpu"),
        rng_seed=derive_stream_seed(42, "local_training", 1, 3),
    )
    global_state_after = torch.random.get_rng_state().clone()
    python_state_after = random.getstate()
    numpy_state_after = np.random.get_state()
    independent, _, _ = train_local(
        model,
        dataset,
        config,
        torch.device("cpu"),
        rng_seed=derive_stream_seed(42, "local_training", 1, 4),
    )
    repeated, _, _ = train_local(
        model,
        dataset,
        config,
        torch.device("cpu"),
        rng_seed=derive_stream_seed(42, "local_training", 1, 3),
    )
    assert state_sha256(first) == state_sha256(repeated)
    assert state_sha256(first) != state_sha256(independent)
    assert torch.equal(global_state_before, global_state_after)
    assert python_state_before == python_state_after
    assert numpy_state_before[0] == numpy_state_after[0]
    assert np.array_equal(numpy_state_before[1], numpy_state_after[1])
    assert numpy_state_before[2:] == numpy_state_after[2:]

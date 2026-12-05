import torch
import pytest

from securefl.aggregators.aggregation import fedavg, krum
from securefl.clients.train import _fedprox_loss
from securefl.server.simulation import (
    _malicious_participants,
    _select_participating_clients,
)


def test_fedavg_weighted():
    a = {"w": torch.tensor([1.0])}
    b = {"w": torch.tensor([3.0])}
    out = fedavg([a, b], [1, 3])
    assert torch.allclose(out["w"], torch.tensor([2.5]))


def test_fedavg_multidimensional_unequal_weights():
    a = {"w": torch.tensor([1.0, 3.0])}
    b = {"w": torch.tensor([5.0, 7.0])}
    out = fedavg([a, b], [1, 3])
    assert torch.allclose(out["w"], torch.tensor([4.0, 6.0]))


def test_fedavg_negative_weight_raises():
    with pytest.raises(ValueError, match="strictly positive"):
        fedavg([{"w": torch.tensor([1.0])}], [-1])


def test_fedavg_missing_key_raises():
    with pytest.raises(ValueError, match="identical key sets"):
        fedavg([
            {"w": torch.tensor([1.0]), "b": torch.tensor([2.0])},
            {"w": torch.tensor([3.0])},
        ], [1, 1])


def test_fedavg_extra_key_raises():
    with pytest.raises(ValueError, match="identical key sets"):
        fedavg([
            {"w": torch.tensor([1.0])},
            {"w": torch.tensor([3.0]), "extra": torch.tensor([1.0])},
        ], [1, 1])


def test_fedavg_shape_mismatch_raises():
    with pytest.raises(ValueError, match="shape mismatch"):
        fedavg([
            {"w": torch.tensor([1.0])},
            {"w": torch.tensor([[3.0]])},
        ], [1, 1])


def test_fedavg_dtype_mismatch_raises():
    with pytest.raises(ValueError, match="dtype mismatch"):
        fedavg([
            {"w": torch.tensor([1.0])},
            {"w": torch.tensor([3], dtype=torch.int64)},
        ], [1, 1])


def test_fedavg_preserves_first_integer_buffer():
    first = {"counter": torch.tensor([4], dtype=torch.int64)}
    second = {"counter": torch.tensor([9], dtype=torch.int64)}
    out = fedavg([first, second], [1, 3])
    assert torch.equal(out["counter"], torch.tensor([4], dtype=torch.int64))


def test_krum_rejects_invalid_f():
    state = {"w": torch.tensor([0.0])}
    with pytest.raises(ValueError):
        krum(state, [state, state, state], f=1)


def test_krum_rejects_equality_n_two_f_plus_two():
    state = {"w": torch.tensor([0.0])}
    with pytest.raises(ValueError, match=r"n > 2f \+ 2"):
        krum(state, [state] * 4, f=1)


def test_krum_accepts_n_greater_than_two_f_plus_two():
    state = {"w": torch.tensor([0.0])}
    result, chosen = krum(state, [state] * 5, f=1)
    assert chosen == [0]
    assert torch.allclose(result["w"], torch.tensor([0.0]))


def test_krum_selects_one_lowest_scoring_update():
    global_state = {"w": torch.tensor([0.0])}
    values = [0.0, 1.0, 3.0, 10.0, 100.0]
    updates = [{"w": torch.tensor([value])} for value in values]

    result, chosen = krum(global_state, updates, f=1)

    assert chosen == [1]
    assert torch.allclose(result["w"], torch.tensor([1.0]))


def test_multi_krum_m_one_and_two_are_valid():
    global_state = {"w": torch.tensor([0.0])}
    updates = [{"w": torch.tensor([value])}
               for value in [0.0, 1.0, 3.0, 10.0, 100.0]]

    _, chosen_m1 = krum(global_state, updates, f=1, multi=True, m=1)
    _, chosen_m2 = krum(global_state, updates, f=1, multi=True, m=2)

    assert chosen_m1 == [1]
    assert chosen_m2 == [1, 0]


def test_multi_krum_rejects_m_zero():
    global_state = {"w": torch.tensor([0.0])}
    updates = [{"w": torch.tensor([value])}
               for value in [0.0, 1.0, 3.0, 10.0, 100.0]]
    with pytest.raises(ValueError, match=r"1 <= m <= n-f-2"):
        krum(global_state, updates, f=1, multi=True, m=0)


def test_multi_krum_rejects_negative_m():
    global_state = {"w": torch.tensor([0.0])}
    updates = [{"w": torch.tensor([value])}
               for value in [0.0, 1.0, 3.0, 10.0, 100.0]]
    with pytest.raises(ValueError, match=r"1 <= m <= n-f-2"):
        krum(global_state, updates, f=1, multi=True, m=-1)


def test_multi_krum_rejects_m_above_classical_maximum():
    global_state = {"w": torch.tensor([0.0])}
    updates = [{"w": torch.tensor([value])}
               for value in [0.0, 1.0, 3.0, 10.0, 100.0]]
    with pytest.raises(ValueError, match=r"1 <= m <= n-f-2"):
        krum(global_state, updates, f=1, multi=True, m=3)


def test_multi_krum_selects_and_uniformly_averages_m_updates():
    global_state = {"w": torch.tensor([0.0])}
    updates = [{"w": torch.tensor([value])}
               for value in [0.0, 1.0, 3.0, 10.0, 100.0]]

    result, chosen = krum(global_state, updates, f=1, multi=True, m=2)

    assert chosen == [1, 0]
    assert torch.allclose(result["w"], torch.tensor([0.5]))


def test_fedprox_reference_distance_and_update():
    model = torch.nn.Linear(1, 1, bias=False)
    with torch.no_grad():
        model.weight.fill_(3.0)
    global_params = [torch.tensor([[2.0]])]

    loss = _fedprox_loss(model, global_params, mu=0.5,
                         data_loss=model.weight.sum() * 0.0)
    optimizer = torch.optim.SGD(model.parameters(), lr=0.1)
    optimizer.zero_grad()
    loss.backward()
    optimizer.step()

    assert torch.allclose(model.weight, torch.tensor([[2.95]]), atol=1e-6)


def test_partial_participation_selects_three_of_ten():
    selected = _select_participating_clients(range(10), 3, seed=42, round_index=1)
    assert len(selected) == 3
    assert len(set(selected)) == 3
    assert set(selected).issubset(set(range(10)))


def test_partial_participation_selection_is_reproducible():
    first = _select_participating_clients(range(10), 3, seed=42, round_index=1)
    second = _select_participating_clients(range(10), 3, seed=42, round_index=1)
    assert first == second


def test_only_participating_malicious_clients_contribute_to_f():
    malicious = {1, 8}
    participants = [0, 1, 3]
    assert _malicious_participants(malicious, participants) == {1}


def test_full_participation_preserves_all_clients():
    selected = _select_participating_clients(range(10), 10, seed=42, round_index=5)
    assert selected == list(range(10))

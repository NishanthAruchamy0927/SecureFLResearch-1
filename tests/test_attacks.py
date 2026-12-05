import pytest
import torch
from securefl.attacks.attacks import (
    alie_update, identity_update, ipm_update, label_flip,
    scaled_sign_flip_update, scale_update, sign_flip_update,
)

def test_label_flip():
    y = torch.tensor([1, 2, 1, 7])
    assert label_flip(y, 1, 7).tolist() == [7, 2, 7, 7]

def test_scale_and_sign_flip():
    g = {"w": torch.tensor([1.0])}
    c = {"w": torch.tensor([2.0])}
    assert torch.allclose(scale_update(g, c, 3)["w"], torch.tensor([4.0]))
    assert torch.allclose(sign_flip_update(g, c)["w"], torch.tensor([0.0]))


def test_scaled_sign_flip_is_distinct_from_historical_sign_flip():
    g = {"w": torch.tensor([1.0])}
    c = {"w": torch.tensor([2.0])}
    assert torch.allclose(scaled_sign_flip_update(g, c, 10)["w"], torch.tensor([-9.0]))
    assert torch.allclose(sign_flip_update(g, c)["w"], torch.tensor([0.0]))


def test_identity_attack_returns_unchanged_local_update():
    g = {"w": torch.tensor([1.0])}
    c = {"w": torch.tensor([2.0])}
    out = identity_update(g, c)
    assert torch.equal(out["w"], c["w"])
    c["w"].fill_(99)
    assert torch.equal(out["w"], torch.tensor([2.0]))


def test_alie_update_uses_benign_mean_and_standard_deviation():
    g = {"w": torch.tensor([0.0])}
    benign = [{"w": torch.tensor([1.0])}, {"w": torch.tensor([3.0])}]
    out_z0 = alie_update(g, benign, z=0.0)
    out_z1 = alie_update(g, benign, z=1.0)
    assert torch.allclose(out_z0["w"], torch.tensor([2.0]))
    assert torch.allclose(out_z1["w"], torch.tensor([1.0]))


def test_ipm_update_has_negative_inner_product_direction():
    g = {"w": torch.tensor([0.0])}
    benign = [{"w": torch.tensor([2.0])}, {"w": torch.tensor([4.0])}]
    out = ipm_update(g, benign, epsilon=0.5)
    assert torch.allclose(out["w"], torch.tensor([-1.5]))


@pytest.mark.parametrize("factor", [0, -1, float("inf") , float("nan")])
def test_scaled_sign_flip_rejects_invalid_factors(factor):
    g = {"w": torch.tensor([1.0])}
    c = {"w": torch.tensor([2.0])}
    with pytest.raises(ValueError):
        scaled_sign_flip_update(g, c, factor)

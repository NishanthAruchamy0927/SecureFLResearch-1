from __future__ import annotations

import copy

import torch
from torch import nn
from torch.utils.data import DataLoader

from securefl.counterfactual import isolated_training_rng


def _fedprox_loss(
    model: nn.Module, global_params: list[torch.Tensor], mu: float, data_loss: torch.Tensor
) -> torch.Tensor:
    """Return cross-entropy loss plus the FedProx proximal term."""
    prox = sum(
        torch.sum((parameter - global_parameter) ** 2)
        for parameter, global_parameter in zip(model.parameters(), global_params)
    )
    return data_loss + (mu / 2.0) * prox


def train_local(
    global_model,
    dataset,
    config: dict,
    device: torch.device,
    method: str = "fedavg",
    *,
    rng_seed: int | None = None,
) -> tuple[dict, float, int]:
    model = copy.deepcopy(global_model).to(device)
    model.train()
    if rng_seed is not None and (isinstance(rng_seed, bool) or not isinstance(rng_seed, int)):
        raise ValueError("rng_seed must be an integer or None")

    def _train() -> tuple[dict, float, int]:
        generator = None
        if rng_seed is not None:
            generator = torch.Generator(device="cpu")
            generator.manual_seed(rng_seed)
        loader = DataLoader(
            dataset, batch_size=int(config["batch_size"]), shuffle=True, generator=generator
        )
        optimizer = torch.optim.SGD(
            model.parameters(),
            lr=float(config["learning_rate"]),
            momentum=float(config.get("momentum", 0.0)),
        )
        criterion = nn.CrossEntropyLoss()
        global_params = [p.detach().clone() for p in global_model.parameters()]
        total_loss, seen = 0.0, 0
        for _ in range(int(config["local_epochs"])):
            for x, y in loader:
                x, y = x.to(device), y.to(device)
                optimizer.zero_grad()
                loss = criterion(model(x), y)
                if method == "fedprox":
                    mu = float(config.get("mu", 0.01))
                    loss = _fedprox_loss(model, global_params, mu, loss)
                loss.backward()
                optimizer.step()
                total_loss += float(loss.item()) * len(y)
                seen += len(y)
        state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        return state, total_loss / max(seen, 1), len(dataset)

    if rng_seed is None:
        return _train()
    with isolated_training_rng(rng_seed, device):
        return _train()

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


def _resolve_tensor_view(dataset):
    """Map a (possibly nested) subset of an in-memory dataset to base tensors.

    Returns ``(inputs, targets, index_tensor, flip)`` where ``flip`` is ``None`` or a
    ``(source, target)`` label-flip pair, or ``None`` when the dataset is not backed by
    a ``MaterializedDataset`` (then the standard ``DataLoader`` path is used).
    """
    from securefl.attacks.attacks import LabelFlippedDataset

    flip = None
    current = dataset
    if isinstance(current, LabelFlippedDataset):
        flip = (current.source, current.target)
        current = current.dataset
    index = None
    while True:
        if hasattr(current, "inputs") and hasattr(current, "targets") and not hasattr(
            current, "indices"
        ):
            break  # MaterializedDataset
        if hasattr(current, "dataset") and hasattr(current, "indices"):
            local = torch.as_tensor(list(current.indices), dtype=torch.int64)
            index = local if index is None else local[index]
            current = current.dataset
            continue
        return None
    if not isinstance(getattr(current, "inputs", None), torch.Tensor):
        return None
    if index is None:
        index = torch.arange(len(current.targets), dtype=torch.int64)
    return current.inputs, current.targets, index, flip


class _TensorBatchLoader:
    """Batch iterator equivalent to ``DataLoader(shuffle=True, generator=g)``.

    Per epoch the single-process ``DataLoader`` iterator first draws an int64
    ``_base_seed`` from the generator; ``RandomSampler`` then yields
    ``torch.randperm(n, generator)`` and evaluates one further (empty-sliced)
    ``randperm`` at the end of the epoch. All three draws are replicated so that the
    sample order and generator state match the standard loader exactly;
    ``tests/test_protocol_v2_units.py`` checks this on the installed torch version.
    """

    def __init__(self, resolved, batch_size: int, generator: torch.Generator):
        self.inputs, self.targets, self.index, self.flip = resolved
        self.batch_size = batch_size
        self.generator = generator

    def __iter__(self):
        n = len(self.index)
        torch.empty((), dtype=torch.int64).random_(generator=self.generator)  # _base_seed
        order = torch.randperm(n, generator=self.generator)
        for start in range(0, n, self.batch_size):
            rows = self.index[order[start:start + self.batch_size]]
            y = self.targets[rows].clone()
            if self.flip is not None:
                y[y == self.flip[0]] = self.flip[1]
            yield self.inputs[rows], y
        torch.randperm(n, generator=self.generator)  # mirror RandomSampler's tail draw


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
        batch_size = int(config["batch_size"])
        resolved = _resolve_tensor_view(dataset) if generator is not None else None
        if resolved is None:
            loader = DataLoader(dataset, batch_size=batch_size, shuffle=True, generator=generator)
        else:
            loader = _TensorBatchLoader(resolved, batch_size, generator)
        optimizer = torch.optim.SGD(
            model.parameters(),
            lr=float(config["learning_rate"]),
            momentum=float(config.get("momentum", 0.0)),
        )
        criterion = nn.CrossEntropyLoss()
        global_params = [p.detach().clone() for p in global_model.parameters()]
        # Accumulate on the device in float64 to avoid a host sync per step. Each float32
        # loss converts exactly to float64 and is added in the same order as the former
        # Python-float accumulation, so the reported mean loss is unchanged.
        total_loss = torch.zeros((), dtype=torch.float64, device=device)
        seen = 0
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
                total_loss += loss.detach().double() * len(y)
                seen += len(y)
        state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        return state, float(total_loss.item()) / max(seen, 1), len(dataset)

    if rng_seed is None:
        return _train()
    with isolated_training_rng(rng_seed, device):
        return _train()

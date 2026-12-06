from __future__ import annotations

import torch
import torch.nn.functional as F
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score
from torch.utils.data import DataLoader

NUM_CLASSES = 10


def _sequential_batches(dataset, batch_size: int):
    """Yield the same batches as ``DataLoader(shuffle=False)``.

    In-memory datasets are sliced directly (identical sample order and values);
    anything else uses the standard ``DataLoader``.
    """
    from securefl.clients.train import _resolve_tensor_view

    resolved = _resolve_tensor_view(dataset)
    if resolved is None:
        yield from DataLoader(dataset, batch_size=batch_size, shuffle=False)
        return
    inputs, targets, index, flip = resolved
    for start in range(0, len(index), batch_size):
        rows = index[start:start + batch_size]
        y = targets[rows].clone()
        if flip is not None:
            y[y == flip[0]] = flip[1]
        yield inputs[rows], y


@torch.no_grad()
def evaluate(model, dataset, device, batch_size: int = 256) -> dict:
    """Evaluate a classifier.

    Returns ``accuracy``, ``macro_f1``, mean cross-entropy ``loss`` and a
    ``confusion_matrix`` (rows: true class, columns: predicted class, labels 0-9).
    """
    model.eval()
    ys, preds = [], []
    total_loss, seen = 0.0, 0
    for x, y in _sequential_batches(dataset, batch_size):
        y = torch.as_tensor(y)
        logits = model(x.to(device))
        total_loss += float(F.cross_entropy(logits, y.to(device), reduction="sum"))
        seen += len(y)
        preds.extend(logits.argmax(1).cpu().tolist())
        ys.extend(y.tolist())
    return {
        "accuracy": float(accuracy_score(ys, preds)),
        "macro_f1": float(f1_score(ys, preds, average="macro", zero_division=0)),
        "loss": total_loss / max(seen, 1),
        "confusion_matrix": confusion_matrix(
            ys, preds, labels=list(range(NUM_CLASSES))
        ).tolist(),
    }


def targeted_flip_rate(confusion: list[list[int]], source: int, target: int) -> float | None:
    """Fraction of true ``source`` samples predicted as ``target`` (label-flip success)."""
    if confusion is None or not 0 <= source < len(confusion) or not 0 <= target < len(confusion):
        return None
    row = confusion[source]
    total = sum(row)
    return float(row[target]) / total if total else None


def source_class_recall(confusion: list[list[int]], source: int) -> float | None:
    if confusion is None or not 0 <= source < len(confusion):
        return None
    row = confusion[source]
    total = sum(row)
    return float(row[source]) / total if total else None

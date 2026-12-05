import torch
from torch.utils.data import DataLoader
from sklearn.metrics import accuracy_score, f1_score

@torch.no_grad()
def evaluate(model, dataset, device, batch_size: int = 256) -> dict:
    model.eval()
    ys, preds = [], []
    for x, y in DataLoader(dataset, batch_size=batch_size, shuffle=False):
        logits = model(x.to(device))
        preds.extend(logits.argmax(1).cpu().tolist())
        ys.extend(y.tolist())
    return {
        "accuracy": float(accuracy_score(ys, preds)),
        "macro_f1": float(f1_score(ys, preds, average="macro", zero_division=0))
    }

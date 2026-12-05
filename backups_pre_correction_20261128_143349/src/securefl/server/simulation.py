from __future__ import annotations
import copy, json
from pathlib import Path
import numpy as np
import pandas as pd
import torch
from securefl.clients.models import build_model
from securefl.clients.train import train_local
from securefl.aggregators.aggregation import fedavg, krum
from securefl.attacks.attacks import (choose_malicious_clients, scale_update, sign_flip_update, LabelFlippedDataset)
from securefl.evaluation.metrics import evaluate
from securefl.utils import resolve_device


def _select_participating_clients(client_ids, count: int, seed: int, round_index: int) -> list[int]:
    """Select exactly ``count`` client IDs without replacement, reproducibly."""
    ids = sorted(client_ids)
    if isinstance(count, bool) or not isinstance(count, int):
        raise ValueError("clients_per_round must be an integer")
    if count < 1 or count > len(ids):
        raise ValueError("clients_per_round must be between 1 and num_clients")
    if count == len(ids):
        return ids
    rng = np.random.default_rng(seed + round_index)
    return rng.choice(ids, size=count, replace=False).tolist()


def _malicious_participants(malicious: set[int], participants: list[int]) -> set[int]:
    return malicious.intersection(participants)


def run_experiment(cfg: dict) -> Path:
    from securefl.data.datasets import load_dataset
    from securefl.data.partition import partition_dataset
    from securefl.utils import set_seed
    seed = int(cfg["run"]["seed"])
    set_seed(seed)
    device = resolve_device(cfg["run"].get("device", "auto"))
    train_data, test_data = load_dataset(cfg["data"]["name"], cfg["data"]["root"],
                                         bool(cfg["data"].get("download", True)))
    clients = partition_dataset(
        train_data, int(cfg["data"]["num_clients"]), cfg["data"]["partition"],
        float(cfg["data"].get("dirichlet_alpha", 0.5)), seed,
        int(cfg["data"].get("min_samples_per_client", 1))
    )
    model = build_model(cfg["model"]["name"]).to(device)
    malicious = choose_malicious_clients(len(clients),
        float(cfg["attack"].get("malicious_fraction", 0.0)), seed)
    rows = []
    method = cfg["federation"].get("aggregator", "fedavg").lower()
    local_method = "fedprox" if method == "fedprox" else "fedavg"
    num_clients = int(cfg["data"]["num_clients"])
    clients_per_round = int(cfg["federation"].get("clients_per_round", num_clients))
    multi_krum_m = cfg["federation"].get("m")
    for rnd in range(1, int(cfg["training"]["rounds"]) + 1):
        global_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        updates, weights = [], []
        participants = _select_participating_clients(
            clients.keys(), clients_per_round, seed, rnd)
        participating_malicious = _malicious_participants(malicious, participants)
        for cid in participants:
            subset = clients[cid]
            attack = cfg["attack"].get("type", "none")
            local_data = subset
            if cid in malicious and attack == "label_flip":
                local_data = LabelFlippedDataset(
                    subset, int(cfg["attack"].get("flip_source", 1)),
                    int(cfg["attack"].get("flip_target", 7))
                )
            local_state, _, n = train_local(model, local_data, cfg["training"], device, local_method)
            if cid in participating_malicious:
                if attack == "scale":
                    local_state = scale_update(global_state, local_state,
                                               float(cfg["attack"].get("scale_factor", 10.0)))
                elif attack == "sign_flip":
                    local_state = sign_flip_update(global_state, local_state)
                # Label flipping is applied to local data in a future isolated client wrapper;
                # the utility is included and unit-tested, but not silently misrepresented here.
            updates.append(local_state)
            weights.append(n)
        if method == "krum" or method == "multi_krum":
            f = len(participating_malicious)
            aggregated, chosen = krum(
                global_state, updates, f=f,
                multi=(method == "multi_krum"), m=multi_krum_m)
            rows.append({"round": rnd, "krum_selected_clients": json.dumps(chosen)})
        else:
            aggregated = fedavg(updates, weights)
        model.load_state_dict(aggregated)
        metrics = evaluate(model, test_data, device)
        rows.append({"round": rnd, **metrics, "num_malicious": len(participating_malicious)})
        print(f"Round {rnd}: accuracy={metrics['accuracy']:.4f}, macro_f1={metrics['macro_f1']:.4f}")
    run_dir = Path(cfg["run"].get("output_dir", "results")) / cfg["run"]["name"]
    run_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(run_dir / "metrics.csv", index=False)
    summary = {"run_name": cfg["run"]["name"], "seed": seed, "dataset": cfg["data"]["name"],
               "partition": cfg["data"]["partition"], "aggregator": method,
               "malicious_clients": sorted(malicious), "device": str(device)}
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return run_dir

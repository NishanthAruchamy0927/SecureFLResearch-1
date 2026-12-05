from __future__ import annotations
import copy, json
from pathlib import Path
import numpy as np
import pandas as pd
import torch
from securefl.clients.models import build_model
from securefl.clients.train import train_local
from securefl.aggregators.aggregation import (
    KrumFeasibilityError, check_krum_feasibility, fedavg, krum)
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


class InfeasibleKrumRoundError(KrumFeasibilityError):
    """A round's participants make Krum / Multi-Krum infeasible.

    Raised, by design, instead of silently reducing ``f``, clamping ``m``, resampling
    participants or switching algorithm. Attributes (besides those of the base class):
    ``round_index`` (1-based), ``aggregator`` and ``clients_per_round``.
    """

    def __init__(self, cause: KrumFeasibilityError, *, round_index: int, aggregator: str,
                 clients_per_round: int):
        message = (
            f"Infeasible {aggregator} configuration in round {round_index}: "
            f"{cause.n} participating clients, {cause.f} malicious participant(s) "
            f"(aggregator={aggregator!r}, clients_per_round={clients_per_round}). "
            f"{cause} [violated: {cause.condition}]. "
            "f was not reduced, participants were not resampled and the algorithm was "
            "not changed; the run was aborted before any training. Adjust "
            "clients_per_round, the malicious fraction or m.")
        super().__init__(message, n=cause.n, f=cause.f, m=cause.m, condition=cause.condition)
        self.round_index = round_index
        self.aggregator = aggregator
        self.clients_per_round = clients_per_round


def _map_selected_indices_to_client_ids(participants, chosen) -> list[int]:
    """Translate positions returned by ``krum`` into the actual client IDs.

    ``krum`` returns indices into the list of updates it was given, which is ordered
    like ``participants``; with partial participation these are NOT client IDs.
    """
    return [int(participants[i]) for i in chosen]


def _check_krum_round(method: str, round_index: int, participants, participating_malicious,
                      m, clients_per_round: int) -> None:
    """Raise :class:`InfeasibleKrumRoundError` if this round cannot run Krum/Multi-Krum."""
    try:
        check_krum_feasibility(len(participants), len(participating_malicious),
                               multi=(method == "multi_krum"), m=m)
    except KrumFeasibilityError as exc:
        raise InfeasibleKrumRoundError(
            exc, round_index=round_index, aggregator=method,
            clients_per_round=clients_per_round) from exc


def _preflight_krum_feasibility(method: str, rounds: int, client_ids, clients_per_round: int,
                                malicious: set[int], seed: int, m) -> None:
    """Check every round's feasibility before any training starts (fail fast).

    Participant selection is a pure function of ``(seed, round)``, so the schedule can
    be computed up front. This only changes WHEN an infeasible configuration is
    reported (before training instead of mid-run); it never alters selection.
    """
    for rnd in range(1, rounds + 1):
        participants = _select_participating_clients(client_ids, clients_per_round, seed, rnd)
        _check_krum_round(method, rnd, participants,
                          _malicious_participants(malicious, participants), m,
                          clients_per_round)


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
    total_rounds = int(cfg["training"]["rounds"])
    if method in ("krum", "multi_krum"):
        _preflight_krum_feasibility(method, total_rounds, list(clients.keys()),
                                    clients_per_round, malicious, seed, multi_krum_m)
    for rnd in range(1, total_rounds + 1):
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
                # Label flipping needs no post-training change to the update: it is applied
                # earlier, by wrapping the client's local dataset in LabelFlippedDataset
                # before train_local (see above), so the update already reflects it.
            updates.append(local_state)
            weights.append(n)
        if method == "krum" or method == "multi_krum":
            f = len(participating_malicious)
            aggregated, chosen = krum(
                global_state, updates, f=f,
                multi=(method == "multi_krum"), m=multi_krum_m)
            # ``chosen`` are positions in ``updates`` (== order of ``participants``);
            # persist the real client IDs, not the array positions.
            selected_client_ids = _map_selected_indices_to_client_ids(participants, chosen)
            rows.append({"round": rnd,
                         "krum_selected_clients": json.dumps(selected_client_ids)})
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

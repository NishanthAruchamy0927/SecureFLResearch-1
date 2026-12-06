from __future__ import annotations

import copy
import hashlib
import json
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from securefl.aggregators.aggregation import (
    KrumFeasibilityError,
    check_krum_feasibility,
    fedavg,
    krum,
)
from securefl.attacks.attacks import (
    LabelFlippedDataset,
    alie_update,
    choose_malicious_clients,
    identity_update,
    ipm_update,
    scale_update,
    scaled_sign_flip_update,
    sign_flip_update,
)
from securefl.clients.models import build_model
from securefl.clients.train import train_local
from securefl.counterfactual import (
    c3_honest_client_ids,
    derive_stream_seed,
    make_replay_record,
    replay_honest_update,
    shadow_aggregate,
    state_sha256,
    stream_identifier,
    update_sha256,
)
from securefl.evaluation.metrics import evaluate, source_class_recall, targeted_flip_rate
from securefl.utils import resolve_device
from securefl.validation import validate_config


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

    def __init__(
        self,
        cause: KrumFeasibilityError,
        *,
        round_index: int,
        aggregator: str,
        clients_per_round: int,
    ):
        message = (
            f"Infeasible {aggregator} configuration in round {round_index}: "
            f"{cause.n} participating clients, {cause.f} malicious participant(s) "
            f"(aggregator={aggregator!r}, clients_per_round={clients_per_round}). "
            f"{cause} [violated: {cause.condition}]. "
            "f was not reduced, participants were not resampled and the algorithm was "
            "not changed; the run was aborted before any training. Adjust "
            "clients_per_round, the malicious fraction or m."
        )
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


def _check_krum_round(
    method: str,
    round_index: int,
    participants,
    participating_malicious,
    m,
    clients_per_round: int,
    f_assumed: int | None = None,
) -> None:
    """Raise :class:`InfeasibleKrumRoundError` if this round cannot run Krum/Multi-Krum."""
    try:
        assumed_count = len(participating_malicious) if f_assumed is None else f_assumed
        check_krum_feasibility(
            len(participants), assumed_count, multi=(method == "multi_krum"), m=m
        )
    except KrumFeasibilityError as exc:
        raise InfeasibleKrumRoundError(
            exc, round_index=round_index, aggregator=method, clients_per_round=clients_per_round
        ) from exc


def _preflight_krum_feasibility(
    method: str,
    rounds: int,
    client_ids,
    clients_per_round: int,
    malicious: set[int],
    seed: int,
    m,
    f_assumed: int | None = None,
) -> None:
    """Check every round's feasibility before any training starts (fail fast).

    Participant selection is a pure function of ``(seed, round)``, so the schedule can
    be computed up front. This only changes WHEN an infeasible configuration is
    reported (before training instead of mid-run); it never alters selection.
    """
    for rnd in range(1, rounds + 1):
        participants = _select_participating_clients(client_ids, clients_per_round, seed, rnd)
        _check_krum_round(
            method,
            rnd,
            participants,
            _malicious_participants(malicious, participants),
            m,
            clients_per_round,
            f_assumed,
        )


RNG_SCHEME_PER_CLIENT = (
    "sha256(seed:namespace:round:client_id)->64-bit seed; isolated Python/NumPy/Torch RNGs"
)


def _update_norm(global_state: dict, client_state: dict) -> float:
    total = 0.0
    for key, value in global_state.items():
        if torch.is_floating_point(value):
            total += float((client_state[key].float() - value.float()).pow(2).sum())
    return total ** 0.5


def _weighted_mean(values: list[float], weights: list[int]) -> float | None:
    pairs = [(v, w) for v, w in zip(values, weights) if v is not None]
    total = sum(w for _, w in pairs)
    return sum(v * w for v, w in pairs) / total if total else None


def run_experiment(cfg: dict, *, execution_id: str | None = None) -> Path:
    """Run one federated simulation and persist its artifacts in a new directory.

    ``execution_id`` (optional) is an opaque token written into ``run_status.json``,
    ``summary.json`` and the diagnostics so that a caller (e.g. the C1/C2 pair runner)
    can prove that the artifacts it validates were produced by its own invocation.
    """
    cfg = validate_config(cfg)
    from securefl.data.datasets import load_dataset, verify_dataset_identity, write_manifest
    from securefl.data.partition import build_partition_identity, partition_dataset
    from securefl.provenance import verify_source_manifest
    from securefl.utils import set_seed

    started_at = datetime.now(timezone.utc)
    started_monotonic = time.monotonic()
    seed = int(cfg["run"]["seed"])
    counterfactual = cfg.get("counterfactual")
    condition = counterfactual["condition"] if counterfactual else None
    pair_id = counterfactual.get("pair_id") if counterfactual else None
    per_client_streams = (
        condition is not None or cfg["run"].get("rng_scheme") == "per_client_stream"
    )
    validation_size = int(cfg["data"].get("validation_size", 0) or 0)
    validation_seed = int(cfg["data"].get("validation_seed", 0) or 0)
    flip_source = int(cfg["attack"].get("flip_source", 1))
    flip_target = int(cfg["attack"].get("flip_target", 7))
    run_dir = Path(cfg["run"].get("output_dir", "results")) / cfg["run"]["name"]
    if run_dir.exists():
        raise FileExistsError(f"Refusing to overwrite existing run directory: {run_dir}")
    project_root = Path(__file__).resolve().parents[3]
    source_manifest_result = verify_source_manifest(project_root)
    if not source_manifest_result["valid"]:
        raise RuntimeError(
            "Source revision manifest is missing or stale; refusing to run without verified "
            "source identity: " + "; ".join(source_manifest_result["errors"])
        )
    set_seed(seed)
    device = resolve_device(cfg["run"].get("device", "auto"))
    load_kwargs = {"in_memory": True} if cfg["data"].get("in_memory") else {}
    full_train_data, test_data = load_dataset(
        cfg["data"]["name"],
        cfg["data"]["root"],
        bool(cfg["data"].get("download", True)),
        **load_kwargs,
    )
    validation_data = None
    validation_identity = None
    train_data = full_train_data
    if validation_size > 0:
        from securefl.data.splits import split_train_validation

        train_data, validation_data, validation_identity = split_train_validation(
            full_train_data, validation_size, validation_seed
        )
    data_root = Path(cfg["data"]["root"]).resolve(strict=False)
    dataset_manifest_path = write_manifest(cfg["data"]["name"], data_root)
    dataset_identity_result = verify_dataset_identity(dataset_manifest_path, data_root)
    if not dataset_identity_result["valid"]:
        raise RuntimeError(
            "Dataset identity verification failed; refusing to run: "
            + "; ".join(dataset_identity_result["errors"])
        )
    dataset_manifest_sha256 = dataset_identity_result["manifest_sha256"]
    dataset_identity = dataset_identity_result["identity"]
    clients = partition_dataset(
        train_data,
        int(cfg["data"]["num_clients"]),
        cfg["data"]["partition"],
        float(cfg["data"].get("dirichlet_alpha", 0.5)),
        seed,
        int(cfg["data"].get("min_samples_per_client", 1)),
    )
    partition_identity = build_partition_identity(
        train_data,
        clients,
        cfg["data"]["partition"],
        seed,
        float(cfg["data"].get("dirichlet_alpha", 0.5)),
        int(cfg["data"].get("min_samples_per_client", 1)),
    )
    model = build_model(cfg["model"]["name"]).to(device)
    designated_malicious = choose_malicious_clients(
        len(clients), float(cfg["attack"].get("malicious_fraction", 0.0)), seed
    )
    if condition == "C0":
        designated_malicious = set()
    active_client_ids = sorted(clients)
    removed_client_ids: list[int] = []
    if condition == "C3":
        active_client_ids = c3_honest_client_ids(active_client_ids, designated_malicious)
        removed_client_ids = sorted(designated_malicious)
    active_malicious = set() if condition == "C3" else set(designated_malicious)
    rows = []
    method = cfg["federation"].get("aggregator", "fedavg").lower()
    local_method = "fedprox" if method == "fedprox" else "fedavg"
    num_clients = int(cfg["data"]["num_clients"])
    clients_per_round = int(cfg["federation"].get("clients_per_round", num_clients))
    multi_krum_m = cfg["federation"].get("m")
    f_assumed = cfg["federation"].get("f_assumed")
    if f_assumed is not None:
        f_assumed = int(f_assumed)
        if f_assumed < 0:
            raise ValueError("f_assumed must be a non-negative integer")
    total_rounds = int(cfg["training"]["rounds"])
    if method in ("krum", "multi_krum"):
        _preflight_krum_feasibility(
            method,
            total_rounds,
            active_client_ids,
            clients_per_round,
            active_malicious,
            seed,
            multi_krum_m,
            f_assumed,
        )
    run_dir.mkdir(parents=True, exist_ok=False)
    status_path = run_dir / "run_status.json"
    (run_dir / "config.json").write_text(json.dumps(cfg, indent=2, sort_keys=True), encoding="utf-8")
    status_path.write_text(
        json.dumps(
            {
                "status": "running",
                "run_name": cfg["run"]["name"],
                "seed": seed,
                "counterfactual_condition": condition,
                "pair_id": pair_id,
                "execution_id": execution_id,
                "config_file": "config.json",
                "started_at_utc": started_at.isoformat(),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    diagnostic_records = []
    round_diagnostics: list[dict] = []
    try:
        for rnd in range(1, total_rounds + 1):
            round_started = time.monotonic()
            global_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
            global_before_hash = state_sha256(global_state)
            updates, weights, participant_ids = [], [], []
            train_losses: dict[int, float] = {}
            raw_updates: dict[int, dict] = {}
            stream_ids: dict[int, str] = {}
            benign_states = []
            participants = _select_participating_clients(
                active_client_ids, clients_per_round, seed, rnd
            )
            participating_malicious = _malicious_participants(active_malicious, participants)
            attack = cfg["attack"].get("type", "none")
            honest_replays: dict[int, dict] = {}
            replay_stream_ids: dict[int, str] = {}
            for cid in participants:
                subset = clients[cid]
                local_data = subset
                if cid in participating_malicious and attack == "label_flip":
                    local_data = LabelFlippedDataset(
                        subset,
                        int(cfg["attack"].get("flip_source", 1)),
                        int(cfg["attack"].get("flip_target", 7)),
                    )
                rng_seed = None
                if per_client_streams:
                    rng_seed = derive_stream_seed(seed, "local_training", rnd, cid)
                    stream_ids[cid] = stream_identifier(seed, "local_training", rnd, cid)
                if rng_seed is None:
                    local_state, local_loss, n = train_local(
                        model, local_data, cfg["training"], device, local_method
                    )
                else:
                    local_state, local_loss, n = train_local(
                        model, local_data, cfg["training"], device, local_method, rng_seed=rng_seed
                    )
                train_losses[cid] = float(local_loss)
                raw_updates[cid] = local_state
                participant_ids.append(cid)
                updates.append(local_state)
                weights.append(n)
                if cid not in participating_malicious:
                    benign_states.append(local_state)

            if condition == "C2":
                for cid in sorted(participating_malicious):
                    replay_seed = derive_stream_seed(seed, "local_training", rnd, cid)
                    replay_state, _, _ = train_local(
                        model,
                        clients[cid],
                        cfg["training"],
                        device,
                        local_method,
                        rng_seed=replay_seed,
                    )
                    honest_replays[cid] = replay_honest_update(raw_updates[cid], replay_state)
                    replay_stream_ids[cid] = stream_identifier(seed, "local_training", rnd, cid)

            # Keep raw local states for C2 replay; model-update attacks only
            # transform the submitted copy, never the replay source.
            submitted_updates = [copy.deepcopy(state) for state in updates]
            for position, cid in enumerate(participant_ids):
                if cid not in participating_malicious:
                    continue
                if attack == "scale":
                    submitted_updates[position] = scale_update(
                        global_state,
                        submitted_updates[position],
                        float(cfg["attack"].get("scale_factor", 10.0)),
                    )
                elif attack == "sign_flip":
                    submitted_updates[position] = sign_flip_update(
                        global_state, submitted_updates[position]
                    )
                elif attack == "scaled_sign_flip":
                    submitted_updates[position] = scaled_sign_flip_update(
                        global_state,
                        submitted_updates[position],
                        float(cfg["attack"].get("scale_factor", 10.0)),
                    )
                elif attack == "identity":
                    submitted_updates[position] = identity_update(
                        global_state, submitted_updates[position]
                    )
                elif attack == "alie":
                    submitted_updates[position] = alie_update(
                        global_state, benign_states, float(cfg["attack"].get("z", 1.0))
                    )
                elif attack == "ipm":
                    submitted_updates[position] = ipm_update(
                        global_state, benign_states, float(cfg["attack"].get("epsilon", 0.1))
                    )

            actual_updates = dict(zip(participant_ids, submitted_updates))
            actual_weights = dict(zip(participant_ids, weights))
            effective_f = len(participating_malicious) if f_assumed is None else f_assumed
            for cid in participant_ids:
                actual_state = raw_updates[cid]
                submitted_state = actual_updates[cid]
                diagnostic_records.append(
                    {
                        "record_type": "client_update",
                        "condition": condition or "legacy",
                        "pair_id": pair_id,
                        "stage": "actual_submission",
                        "seed": seed,
                        "round_index": rnd,
                        "aggregator": method,
                        "f_assumed": f_assumed,
                        "effective_f": effective_f,
                        "client_id": cid,
                        "client_role": (
                            "malicious" if cid in participating_malicious else "honest"
                        ),
                        "attack_type": attack,
                        "attack_applied": cid in participating_malicious and condition != "C3",
                        "random_stream_id": stream_ids.get(cid),
                        "random_stream_seed": (
                            derive_stream_seed(seed, "local_training", rnd, cid)
                            if per_client_streams
                            else None
                        ),
                        "execution_id": execution_id,
                        "global_state_sha256": global_before_hash,
                        "local_model_state_sha256": state_sha256(actual_state),
                        "client_update_sha256": update_sha256(global_state, actual_state),
                        "submitted_model_state_sha256": state_sha256(submitted_state),
                        "submitted_update_sha256": update_sha256(global_state, submitted_state),
                    }
                )

            selected_client_ids = None
            krum_score_by_client = None
            if method in ("krum", "multi_krum"):
                krum_result = krum(
                    global_state,
                    submitted_updates,
                    f=effective_f,
                    multi=(method == "multi_krum"),
                    m=multi_krum_m,
                    return_scores=True,
                )
                aggregated, chosen = krum_result[0], krum_result[1]
                krum_scores_list = krum_result[2] if len(krum_result) > 2 else None
                selected_client_ids = _map_selected_indices_to_client_ids(participants, chosen)
                if krum_scores_list is not None:
                    krum_score_by_client = {
                        str(cid): krum_scores_list[pos] for pos, cid in enumerate(participant_ids)
                    }
            else:
                aggregated = fedavg(submitted_updates, weights)
            model.load_state_dict(aggregated)
            actual_global_hash = state_sha256(model.state_dict())

            if condition == "C2":
                shadow_state, shadow_metadata = shadow_aggregate(
                    global_state,
                    actual_updates,
                    actual_weights,
                    honest_replays,
                    method,
                    f_assumed=effective_f,
                    multi_krum_m=multi_krum_m,
                )
                trajectory_hash_before_shadow = state_sha256(model.state_dict())
                shadow_hash = state_sha256(shadow_state)
                trajectory_hash_after_shadow = state_sha256(model.state_dict())
                preserved = trajectory_hash_before_shadow == trajectory_hash_after_shadow
                if not preserved:
                    raise RuntimeError(f"C2 shadow replay mutated the C1 trajectory in round {rnd}")
                for cid in sorted(participating_malicious):
                    record = make_replay_record(
                        "C2_honest_replay",
                        rnd,
                        cid,
                        actual_updates[cid],
                        honest_replays[cid],
                        shadow_state,
                        global_state=global_state,
                        random_stream_id=replay_stream_ids[cid],
                    )
                    record.update(
                        {
                            "record_type": "shadow_replay",
                            "condition": "C2",
                            "pair_id": pair_id,
                            "execution_id": execution_id,
                            "seed": seed,
                            "client_id": cid,
                            "actual_random_stream_id": stream_ids[cid],
                            "honest_replay_random_stream_id": replay_stream_ids[cid],
                            "stream_match": stream_ids[cid] == replay_stream_ids[cid],
                            "round_global_state_before_sha256": global_before_hash,
                            "shadow_update_sha256": update_sha256(global_state, shadow_state),
                            "c1_global_state_sha256_before_shadow": trajectory_hash_before_shadow,
                            "c1_global_state_sha256_after_shadow": trajectory_hash_after_shadow,
                            "trajectory_preserved": preserved,
                            "shadow_aggregator_metadata": shadow_metadata,
                        }
                    )
                    diagnostic_records.append(record)

            metrics = dict(evaluate(model, test_data, device))
            test_confusion = metrics.pop("confusion_matrix", None)
            validation_metrics: dict = {}
            if validation_data is not None:
                validation_metrics = dict(evaluate(model, validation_data, device))
                validation_metrics.pop("confusion_matrix", None)
            round_record = {
                "record_type": "round_state",
                "condition": condition or "legacy",
                "pair_id": pair_id,
                "execution_id": execution_id,
                "seed": seed,
                "round_index": rnd,
                "aggregator": method,
                "participants": participants,
                "designated_malicious_clients": sorted(designated_malicious),
                "active_malicious_clients": sorted(participating_malicious),
                "actual_malicious_count": len(participating_malicious),
                "f_assumed": f_assumed,
                "effective_f": effective_f,
                "multi_krum_m": multi_krum_m if method == "multi_krum" else None,
                "removed_client_ids": removed_client_ids,
                "global_state_before_sha256": global_before_hash,
                "global_state_after_sha256": actual_global_hash,
                "trajectory_preserved": True if condition == "C2" else None,
                "random_stream_ids": {
                    str(cid): stream_ids[cid] for cid in participant_ids if cid in stream_ids
                },
            }
            if condition == "C2":
                round_record["shadow_aggregate_sha256"] = shadow_hash
                round_record["shadow_update_sha256"] = update_sha256(global_state, shadow_state)
                round_record["shadow_random_stream_ids"] = {
                    str(cid): replay_stream_ids[cid] for cid in replay_stream_ids
                }
            diagnostic_records.append(round_record)
            honest_ids = [cid for cid in participant_ids if cid not in participating_malicious]
            malicious_selected = (
                sorted(set(selected_client_ids) & participating_malicious)
                if selected_client_ids is not None
                else None
            )
            row = {
                "round": rnd,
                **({"krum_selected_clients": json.dumps(selected_client_ids)}
                   if selected_client_ids is not None else {}),
                "accuracy": metrics["accuracy"],
                "macro_f1": metrics["macro_f1"],
                "test_loss": metrics.get("loss"),
                "val_accuracy": validation_metrics.get("accuracy"),
                "val_macro_f1": validation_metrics.get("macro_f1"),
                "val_loss": validation_metrics.get("loss"),
                "train_loss": _weighted_mean(
                    [train_losses.get(cid) for cid in participant_ids], weights
                ),
                "train_loss_honest": _weighted_mean(
                    [train_losses.get(cid) for cid in honest_ids],
                    [actual_weights[cid] for cid in honest_ids],
                ),
                "num_malicious": len(participating_malicious),
                "num_selected": (
                    len(selected_client_ids) if selected_client_ids is not None else None
                ),
                "num_malicious_selected": (
                    len(malicious_selected) if malicious_selected is not None else None
                ),
                "targeted_flip_rate": (
                    targeted_flip_rate(test_confusion, flip_source, flip_target)
                    if test_confusion is not None
                    else None
                ),
                "source_class_recall": (
                    source_class_recall(test_confusion, flip_source)
                    if test_confusion is not None
                    else None
                ),
                "round_seconds": round(time.monotonic() - round_started, 3),
                "counterfactual_condition": condition,
            }
            rows.append(row)
            round_diagnostics.append(
                {
                    "round": rnd,
                    "participants": [int(cid) for cid in participant_ids],
                    "malicious_participants": sorted(int(c) for c in participating_malicious),
                    "honest_participants": [int(cid) for cid in honest_ids],
                    "aggregator": method,
                    "f_assumed": f_assumed,
                    "effective_f": effective_f,
                    "multi_krum_m": multi_krum_m if method == "multi_krum" else None,
                    "selected_clients": selected_client_ids,
                    "malicious_selected": malicious_selected,
                    "krum_scores": krum_score_by_client,
                    "aggregation_weights": {
                        str(cid): int(actual_weights[cid]) for cid in participant_ids
                    },
                    "client_train_loss": {str(cid): train_losses[cid] for cid in participant_ids},
                    "honest_update_l2": {
                        str(cid): _update_norm(global_state, raw_updates[cid])
                        for cid in participant_ids
                    },
                    "submitted_update_l2": {
                        str(cid): _update_norm(global_state, actual_updates[cid])
                        for cid in participant_ids
                    },
                    "global_update_l2": _update_norm(
                        global_state,
                        {k: v.detach().cpu() for k, v in model.state_dict().items()},
                    ),
                    "global_state_before_sha256": global_before_hash,
                    "global_state_after_sha256": actual_global_hash,
                    "random_stream_ids": {str(cid): stream_ids[cid] for cid in stream_ids},
                    "test": {
                        "accuracy": metrics["accuracy"],
                        "macro_f1": metrics["macro_f1"],
                        "loss": metrics.get("loss"),
                        "confusion_matrix": test_confusion,
                    },
                    "validation": validation_metrics or None,
                    "round_seconds": row["round_seconds"],
                }
            )
            print(
                f"Round {rnd}: accuracy={metrics['accuracy']:.4f}, "
                f"macro_f1={metrics['macro_f1']:.4f}",
                flush=True,
            )
    except BaseException as exc:
        interrupted = not isinstance(exc, Exception)
        with (run_dir / "counterfactual.jsonl").open("w", encoding="utf-8") as stream:
            for record in diagnostic_records:
                stream.write(json.dumps(record, sort_keys=True) + "\n")
            stream.write(
                json.dumps(
                    {
                        "record_type": "execution_failure",
                        "condition": condition or "legacy",
                        "pair_id": pair_id,
                        "seed": seed,
                        "error_type": type(exc).__name__,
                        "error": str(exc),
                        "failed_round": locals().get("rnd"),
                        "execution_id": execution_id,
                    },
                    sort_keys=True,
                )
                + "\n"
            )
        with (run_dir / "round_diagnostics.jsonl").open("w", encoding="utf-8") as stream:
            for record in round_diagnostics:
                stream.write(json.dumps(record, sort_keys=True) + "\n")
        status_path.write_text(
            json.dumps(
                {
                    "status": "interrupted" if interrupted else "failed",
                    "run_name": cfg["run"]["name"],
                    "seed": seed,
                    "counterfactual_condition": condition,
                    "pair_id": pair_id,
                    "execution_id": execution_id,
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                    "completed_rounds": len(round_diagnostics),
                    "failed_at_utc": datetime.now(timezone.utc).isoformat(),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        raise

    pd.DataFrame(rows).to_csv(run_dir / "metrics.csv", index=False)
    with (run_dir / "round_diagnostics.jsonl").open("w", encoding="utf-8") as stream:
        for record in round_diagnostics:
            stream.write(json.dumps(record, sort_keys=True) + "\n")
    if condition is not None:
        with (run_dir / "counterfactual.jsonl").open("w", encoding="utf-8") as stream:
            for record in diagnostic_records:
                stream.write(json.dumps(record, sort_keys=True) + "\n")
    runtime_seconds = round(time.monotonic() - started_monotonic, 3)
    cfg_bytes = json.dumps(cfg, sort_keys=True, separators=(",", ":")).encode("utf-8")
    source_paths = [
        Path(__file__),
        Path(__file__).parents[1] / "aggregators" / "aggregation.py",
        Path(__file__).parents[1] / "attacks" / "attacks.py",
        Path(__file__).parents[1] / "clients" / "train.py",
        Path(__file__).parents[1] / "counterfactual.py",
        Path(__file__).parents[1] / "validation.py",
        Path(__file__).parents[1] / "utils.py",
        Path(__file__).parents[1] / "evaluation" / "metrics.py",
        Path(__file__).parents[1] / "data" / "splits.py",
        Path(__file__).parents[1] / "data" / "partition.py",
        Path(__file__).parents[1] / "clients" / "models.py",
    ]
    source_hash = hashlib.sha256()
    for source_path in source_paths:
        if source_path.is_file():
            source_hash.update(source_path.name.encode("utf-8"))
            source_hash.update(source_path.read_bytes())
    summary = {
        "run_name": cfg["run"]["name"],
        "seed": seed,
        "dataset": cfg["data"]["name"],
        "dataset_root": str(data_root),
        "dataset_manifest_sha256": dataset_manifest_sha256,
        "dataset_identity": dataset_identity,
        "dataset_split_sha256": partition_identity["assignments_sha256"],
        "dataset_split": {
            **partition_identity,
            "validation_samples": len(validation_data) if validation_data is not None else 0,
            "test_samples": len(test_data),
            "validation_holdout": validation_identity,
            "train_test_boundary": {
                "training_samples": len(train_data),
                "validation_samples": (
                    len(validation_data) if validation_data is not None else 0
                ),
                "test_samples": len(test_data),
            },
            "source_training_file_samples": len(full_train_data),
            "test_source": "official test file; never partitioned or used for selection",
        },
        "partition": cfg["data"]["partition"],
        "model": cfg["model"]["name"],
        "aggregator": method,
        "malicious_clients": sorted(active_malicious),
        "device": str(device),
        "designated_malicious_clients": sorted(designated_malicious),
        "removed_client_ids": removed_client_ids,
        "active_client_ids": active_client_ids,
        "actual_malicious_fraction": (
            len(active_malicious) / len(active_client_ids)
            if condition is not None
            else float(cfg["attack"].get("malicious_fraction", 0.0))
        ),
        "configured_malicious_fraction": float(cfg["attack"].get("malicious_fraction", 0.0)),
        "designated_malicious_fraction": (len(designated_malicious) / num_clients),
        "assumed_byzantine_count": f_assumed,
        "attack_type": cfg["attack"].get("type", "none"),
        "attack_execution": (
            "not_applied"
            if condition in ("C0", "C3")
            else "applied_to_designated_clients"
            if condition in ("C1", "C2")
            else "legacy"
        ),
        "counterfactual_condition": condition,
        "pair_id": pair_id,
        "counterfactual_diagnostics": ("counterfactual.jsonl" if condition is not None else None),
        "shadow_aggregate_hashes": [
            record["shadow_aggregate_sha256"]
            for record in diagnostic_records
            if record["record_type"] == "round_state" and "shadow_aggregate_sha256" in record
        ],
        "random_stream_scheme": (
            RNG_SCHEME_PER_CLIENT if per_client_streams else "legacy_global_seed"
        ),
        "execution_id": execution_id,
        "multi_krum_m": multi_krum_m if method == "multi_krum" else None,
        "attack_parameters": {
            key: cfg["attack"].get(key)
            for key in ("scale_factor", "flip_source", "flip_target", "z", "epsilon")
            if key in cfg["attack"]
        },
        "training": {
            key: cfg["training"].get(key)
            for key in ("local_epochs", "batch_size", "learning_rate", "momentum", "mu")
            if key in cfg["training"]
        },
        "final_metrics": {
            key: rows[-1].get(key)
            for key in (
                "accuracy", "macro_f1", "test_loss", "val_accuracy", "val_macro_f1",
                "val_loss", "train_loss", "targeted_flip_rate",
            )
        } if rows else None,
        "round_diagnostics": "round_diagnostics.jsonl",
        "deterministic_algorithms": bool(torch.are_deterministic_algorithms_enabled()),
        "cuda_device": (
            torch.cuda.get_device_name(device) if device.type == "cuda" else None
        ),
        "clients_per_round": clients_per_round,
        "num_clients": num_clients,
        "rounds": total_rounds,
        "config_sha256": hashlib.sha256(cfg_bytes).hexdigest(),
        "source_sha256": source_hash.hexdigest(),
        "source_manifest_sha256": source_manifest_result["manifest_sha256"],
        "source_revision_sha256": source_manifest_result["source_revision_sha256"],
        "source_manifest_schema_version": 1,
        "source_manifest_verified": True,
        "started_at_utc": started_at.isoformat(),
        "finished_at_utc": datetime.now(timezone.utc).isoformat(),
        "runtime_seconds": runtime_seconds,
        "python": sys.version,
        "platform": platform.platform(),
        "torch_version": torch.__version__,
    }
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    status_path.write_text(
        json.dumps(
            {
                "status": "completed",
                "run_name": cfg["run"]["name"],
                "seed": seed,
                "counterfactual_condition": condition,
                "pair_id": pair_id,
                "execution_id": execution_id,
                "config_file": "config.json",
                "finished_at_utc": datetime.now(timezone.utc).isoformat(),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return run_dir

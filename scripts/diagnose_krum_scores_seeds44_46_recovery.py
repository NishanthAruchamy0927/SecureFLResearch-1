from __future__ import annotations

import csv
import sys
from pathlib import Path

import torch
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from securefl.server import simulation
from securefl.aggregators import aggregation
from securefl.attacks.attacks import choose_malicious_clients

OUT_ROOT = ROOT / "results_diagnostic_krum_scores_seeds44_46_recovery"
REPORT_PATH = ROOT / "reports" / "krum_scores_seeds44_46_recovery.csv"

AGGREGATORS = ("krum", "multi_krum")
CONDITIONS = ("clean", "signflip", "scale", "labelflip")
SEEDS = (44, 45, 46)

EXPECTED_ATTACK_TYPES = {
    "clean": "none",
    "signflip": "sign_flip",
    "scale": "scale",
    "labelflip": "label_flip",
}

captures = {}
current_key = None
current_participants = None
current_malicious = set()

original_krum = simulation.krum
original_select = simulation._select_participating_clients


def config_path_for(aggregator_name, condition, seed):
    suffix = "clean" if condition == "clean" else condition + "_20"
    return (
        ROOT / "configs" /
        f"mnist_{aggregator_name}_{suffix}_seed{seed}.yaml"
    )


def load_and_validate_configs():
    validated = {}

    for seed in SEEDS:
        for aggregator_name in AGGREGATORS:
            for condition in CONDITIONS:
                path = config_path_for(
                    aggregator_name, condition, seed
                )

                if not path.is_file():
                    raise FileNotFoundError(path)

                with path.open("r", encoding="utf-8") as handle:
                    cfg = yaml.safe_load(handle)

                if int(cfg["run"]["seed"]) != seed:
                    raise ValueError(f"Incorrect seed: {path}")

                if (
                    cfg["federation"]["aggregator"].lower()
                    != aggregator_name
                ):
                    raise ValueError(f"Incorrect aggregator: {path}")

                if int(cfg["data"]["num_clients"]) != 10:
                    raise ValueError(
                        f"Expected 10 clients: {path}"
                    )

                attack_type = cfg["attack"].get("type", "none")
                expected_type = EXPECTED_ATTACK_TYPES[condition]

                if attack_type != expected_type:
                    raise ValueError(
                        f"Incorrect attack type in {path}: "
                        f"{attack_type}, expected {expected_type}"
                    )

                fraction = float(
                    cfg["attack"].get("malicious_fraction", 0.0)
                )
                expected_fraction = (
                    0.0 if condition == "clean" else 0.2
                )

                if abs(fraction - expected_fraction) > 1e-12:
                    raise ValueError(
                        f"Incorrect malicious fraction in {path}: "
                        f"{fraction}"
                    )

                if condition == "scale":
                    if float(cfg["attack"].get("scale_factor", 10.0)) != 10.0:
                        raise ValueError(
                            f"Unexpected scale factor: {path}"
                        )

                if condition == "labelflip":
                    source = int(cfg["attack"].get("flip_source", 1))
                    target = int(cfg["attack"].get("flip_target", 7))
                    if (source, target) != (1, 7):
                        raise ValueError(
                            f"Unexpected label-flip mapping: {path}"
                        )

                malicious = choose_malicious_clients(
                    int(cfg["data"]["num_clients"]),
                    fraction,
                    seed,
                )

                if condition == "clean" and malicious:
                    raise RuntimeError(
                        f"Clean config has malicious clients: {path}"
                    )

                if condition != "clean" and len(malicious) != 2:
                    raise RuntimeError(
                        f"Expected two malicious clients: {path}"
                    )

                validated[(seed, aggregator_name, condition)] = (
                    cfg, path, malicious
                )

    return validated


def capture_select(*args, **kwargs):
    global current_participants

    participants = original_select(*args, **kwargs)
    current_participants = list(participants)
    return participants


def capture_krum(global_state, client_states, *args, **kwargs):
    if current_key is None or current_participants is None:
        raise RuntimeError(
            "Missing active diagnostic case or participants."
        )

    n = len(client_states)

    if n != 10 or len(current_participants) != n:
        raise RuntimeError(
            f"Expected 10 participants and updates; got "
            f"{len(current_participants)} and {n}"
        )

    f = int(kwargs.get("f", 0))
    multi = bool(kwargs.get("multi", False))
    m = kwargs.get("m", None)

    updates = torch.stack([
        aggregation._flatten_update(global_state, state)
        for state in client_states
    ])

    distances = torch.cdist(updates, updates, p=2).pow(2)
    neighbours = n - f - 2

    if neighbours < 1:
        raise RuntimeError(
            f"Invalid neighbour count: n={n}, f={f}, k={neighbours}"
        )

    score_tensors = []

    for index in range(n):
        values = torch.cat([
            distances[index, :index],
            distances[index, index + 1:]
        ])

        nearest = torch.topk(
            values, k=neighbours, largest=False
        ).values

        score_tensors.append(nearest.sum())

    score_tensor = torch.stack(score_tensors)
    ranking = torch.argsort(score_tensor).tolist()

    selected_count = aggregation.check_krum_feasibility(
        n, f, multi=multi, m=m
    )

    recomputed_chosen = ranking[:selected_count]

    aggregated, chosen = original_krum(
        global_state, client_states, *args, **kwargs
    )

    original_chosen = [int(index) for index in chosen]

    if recomputed_chosen != original_chosen:
        raise RuntimeError(
            "Recomputed selection differs from production: "
            f"recomputed={recomputed_chosen}, "
            f"production={original_chosen}"
        )

    round_number = len(captures[current_key]) // n + 1

    selected_clients = {
        current_participants[index]
        for index in original_chosen
    }

    rank_by_index = {
        client_index: rank
        for rank, client_index in enumerate(ranking, start=1)
    }

    for index, client_id in enumerate(current_participants):
        score = float(score_tensor[index].item())

        captures[current_key].append({
            "round": round_number,
            "client_id": int(client_id),
            "is_malicious": client_id in current_malicious,
            "krum_score": score,
            "rank": rank_by_index[index],
            "neighbours_used": neighbours,
            "nearest_neighbour_mean_score": score / neighbours,
            "selected": client_id in selected_clients,
            "f": f,
            "multi_krum": multi,
            "selected_count": selected_count,
        })

    return aggregated, chosen


def main():
    global current_key, current_participants, current_malicious

    if OUT_ROOT.exists() or REPORT_PATH.exists():
        raise FileExistsError(
            "Diagnostic output already exists; refusing to overwrite."
        )

    print("--- VALIDATING ALL CONFIGURATIONS ---")
    validated = load_and_validate_configs()

    if len(validated) != 24:
        raise RuntimeError(
            f"Expected 24 validated configs; got {len(validated)}"
        )

    print("Configurations validated:", len(validated))

    for seed in SEEDS:
        malicious = validated[(seed, "krum", "signflip")][2]
        print(f"Seed {seed} malicious clients: {sorted(malicious)}")

    simulation.krum = capture_krum
    simulation._select_participating_clients = capture_select

    try:
        for seed in SEEDS:
            for aggregator_name in AGGREGATORS:
                for condition in CONDITIONS:
                    cfg, path, malicious = validated[
                        (seed, aggregator_name, condition)
                    ]

                    cfg["run"]["name"] = (
                        f"diagnostic_krum_scores_"
                        f"{aggregator_name}_{condition}_seed{seed}"
                    )
                    cfg["run"]["output_dir"] = str(OUT_ROOT)
                    cfg["data"]["download"] = False

                    current_key = (
                        seed, aggregator_name, condition
                    )
                    current_participants = None
                    current_malicious = set(malicious)
                    captures[current_key] = []

                    print(
                        f"\nRunning seed={seed}, "
                        f"{aggregator_name}, {condition}"
                    )

                    result = simulation.run_experiment(cfg)
                    print("Run output:", result)

                    expected_rounds = int(
                        cfg["training"]["rounds"]
                    )
                    expected_rows = expected_rounds * 10

                    records = captures[current_key]

                    if len(records) != expected_rows:
                        raise RuntimeError(
                            f"{current_key}: expected "
                            f"{expected_rows} records, got {len(records)}"
                        )

                    for round_number in range(
                        1, expected_rounds + 1
                    ):
                        round_rows = [
                            row for row in records
                            if row["round"] == round_number
                        ]

                        if len(round_rows) != 10:
                            raise RuntimeError(
                                f"{current_key}, round {round_number}: "
                                f"expected 10 clients, got "
                                f"{len(round_rows)}"
                            )

                        ids = {
                            row["client_id"] for row in round_rows
                        }

                        ranks = {
                            row["rank"] for row in round_rows
                        }

                        if ids != set(range(10)):
                            raise RuntimeError(
                                f"Unexpected client IDs: {ids}"
                            )

                        if ranks != set(range(1, 11)):
                            raise RuntimeError(
                                f"Unexpected ranks: {ranks}"
                            )

    finally:
        simulation.krum = original_krum
        simulation._select_participating_clients = original_select

    fieldnames = [
        "seed",
        "aggregator",
        "condition",
        "round",
        "client_id",
        "is_malicious",
        "krum_score",
        "rank",
        "neighbours_used",
        "nearest_neighbour_mean_score",
        "selected",
        "f",
        "multi_krum",
        "selected_count",
    ]

    rows = []

    for (seed, aggregator_name, condition), records in captures.items():
        for record in records:
            rows.append({
                "seed": seed,
                "aggregator": aggregator_name,
                "condition": condition,
                **record,
            })

    rows.sort(key=lambda row: (
        row["seed"],
        row["aggregator"],
        row["condition"],
        row["round"],
        row["rank"],
    ))

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)

    with REPORT_PATH.open(
        "w", newline="", encoding="utf-8"
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    expected_total = sum(
        int(cfg["training"]["rounds"]) * 10
        for cfg, _, _ in validated.values()
    )

    if len(rows) != expected_total:
        raise RuntimeError(
            f"Expected {expected_total} total records, got {len(rows)}"
        )

    print("\n--- MULTI-SEED KRUM SCORE DIAGNOSTIC SUMMARY ---")
    print("Total client-round records:", len(rows))
    print("Expected client-round records:", expected_total)
    print("Configurations:", len(validated))
    print("All recomputed selections matched production: True")
    print("Report:", REPORT_PATH)
    print("Diagnostic output:", OUT_ROOT)

    for seed in SEEDS:
        for aggregator_name in AGGREGATORS:
            for condition in CONDITIONS:
                selected_by_round = {}

                for row in rows:
                    if (
                        row["seed"] == seed
                        and row["aggregator"] == aggregator_name
                        and row["condition"] == condition
                        and row["selected"]
                    ):
                        selected_by_round.setdefault(
                            row["round"], []
                        ).append(row["client_id"])

                print(
                    f"seed={seed} {aggregator_name:10s} "
                    f"{condition:10s} selected={selected_by_round}"
                )


if __name__ == "__main__":
    main()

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

OUT_ROOT = ROOT / "results_diagnostic_seed43_krum_scores"
REPORT_PATH = ROOT / "reports" / "seed43_krum_scores.csv"

AGGREGATORS = ("krum", "multi_krum")
CONDITIONS = ("clean", "signflip", "scale", "labelflip")
TARGET_CLIENTS = (4, 6)

captures = {}
current_key = None
current_participants = None

original_krum = simulation.krum
original_select = simulation._select_participating_clients


def capture_select(*args, **kwargs):
    global current_participants
    participants = original_select(*args, **kwargs)
    current_participants = list(participants)
    return participants


def capture_krum(global_state, client_states, *args, **kwargs):
    if current_key is None or current_participants is None:
        raise RuntimeError("Missing active diagnostic case or participants.")

    n = len(client_states)
    if len(current_participants) != n:
        raise RuntimeError("Participant/update count mismatch.")

    # The production simulation calls krum with these named arguments.
    f = int(kwargs.get("f", 0))
    multi = bool(kwargs.get("multi", False))
    m = kwargs.get("m", None)

    # Reproduce the exact score calculation from aggregation.py.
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

    # Call the original production function unchanged.
    aggregated, chosen = original_krum(
        global_state, client_states, *args, **kwargs
    )
    original_chosen = [int(index) for index in chosen]

    if recomputed_chosen != original_chosen:
        raise RuntimeError(
            "Recomputed Krum selection does not match production: "
            f"recomputed={recomputed_chosen}, "
            f"production={original_chosen}"
        )

    round_number = len(captures[current_key]) // n + 1
    selected_clients = {
        current_participants[index] for index in original_chosen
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
            "is_malicious": (
                current_key[1] != "clean"
                and client_id in TARGET_CLIENTS
            ),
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
    global current_key, current_participants

    if OUT_ROOT.exists() or REPORT_PATH.exists():
        raise FileExistsError(
            "Diagnostic output already exists; refusing to overwrite."
        )

    simulation.krum = capture_krum
    simulation._select_participating_clients = capture_select

    try:
        for aggregator_name in AGGREGATORS:
            for condition in CONDITIONS:
                suffix = (
                    "clean"
                    if condition == "clean"
                    else condition + "_20"
                )
                config_path = (
                    ROOT / "configs" /
                    f"mnist_{aggregator_name}_{suffix}_seed43.yaml"
                )

                if not config_path.is_file():
                    raise FileNotFoundError(config_path)

                with config_path.open("r", encoding="utf-8") as handle:
                    cfg = yaml.safe_load(handle)

                if int(cfg["run"]["seed"]) != 43:
                    raise ValueError(
                        f"Unexpected seed in {config_path}"
                    )

                if (
                    cfg["federation"]["aggregator"].lower()
                    != aggregator_name
                ):
                    raise ValueError(
                        f"Unexpected aggregator in {config_path}"
                    )

                cfg["run"]["name"] = (
                    f"diagnostic_krum_scores_"
                    f"{aggregator_name}_{condition}_seed43"
                )
                cfg["run"]["output_dir"] = str(OUT_ROOT)
                cfg["data"]["download"] = False

                current_key = (aggregator_name, condition)
                current_participants = None
                captures[current_key] = []

                print(
                    f"\nRunning {aggregator_name} / "
                    f"{condition} / seed 43"
                )
                result = simulation.run_experiment(cfg)
                print("Run output:", result)

                expected_rounds = int(cfg["training"]["rounds"])
                expected_rows = expected_rounds * 10

                if len(captures[current_key]) != expected_rows:
                    raise RuntimeError(
                        f"Expected {expected_rows} client-round records; "
                        f"got {len(captures[current_key])}"
                    )

                for round_number in range(1, expected_rounds + 1):
                    round_rows = [
                        row for row in captures[current_key]
                        if row["round"] == round_number
                    ]
                    if len(round_rows) != 10:
                        raise RuntimeError(
                            f"{current_key}, round {round_number}: "
                            f"expected 10 clients, got {len(round_rows)}"
                        )

    finally:
        simulation.krum = original_krum
        simulation._select_participating_clients = original_select

    fieldnames = [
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
    for (aggregator_name, condition), records in captures.items():
        for record in records:
            rows.append({
                "aggregator": aggregator_name,
                "condition": condition,
                **record,
            })

    rows.sort(key=lambda row: (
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

    print("\n--- KRUM SCORE DIAGNOSTIC SUMMARY ---")
    print("Total client-round records:", len(rows))
    print("Expected client-round records: 240")
    print("All recomputed selections matched production: True")
    print("Report:", REPORT_PATH)
    print("Diagnostic output:", OUT_ROOT)

    for aggregator_name in AGGREGATORS:
        for condition in CONDITIONS:
            selected_by_round = {}
            for row in rows:
                if (
                    row["aggregator"] == aggregator_name
                    and row["condition"] == condition
                ):
                    if row["selected"]:
                        selected_by_round.setdefault(
                            row["round"], []
                        ).append(row["client_id"])

            print(
                f"{aggregator_name:10s} {condition:10s} "
                f"selected={selected_by_round}"
            )


if __name__ == "__main__":
    main()


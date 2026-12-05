from __future__ import annotations

import csv
import sys
from pathlib import Path

import torch
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from securefl.server import simulation

OUT_ROOT = ROOT / "results_diagnostic_seed43_malicious"
REPORT_PATH = ROOT / "reports" / "seed43_malicious_update_comparison.csv"

AGGREGATORS = ("krum", "multi_krum")
CONDITIONS = ("clean", "signflip", "scale", "labelflip")
ATTACKED = ("signflip", "scale", "labelflip")
TARGET_CLIENTS = (4, 6)

captures = {}
current_key = None
current_participants = None

original_krum = simulation.krum
original_select = simulation._select_participating_clients


def clone_state(state):
    return {
        key: value.detach().cpu().clone()
        for key, value in state.items()
    }


def capture_select(*args, **kwargs):
    global current_participants
    participants = original_select(*args, **kwargs)
    current_participants = list(participants)
    return participants


def capture_krum(global_state, client_states, *args, **kwargs):
    if current_key is None or current_participants is None:
        raise RuntimeError("Missing active diagnostic case or participants.")
    if len(current_participants) != len(client_states):
        raise RuntimeError("Participant/update count mismatch.")

    aggregated, chosen = original_krum(
        global_state, client_states, *args, **kwargs
    )

    captures[current_key].append({
        "participants": list(current_participants),
        "global_state": clone_state(global_state),
        "updates": {
            cid: clone_state(client_states[pos])
            for pos, cid in enumerate(current_participants)
        },
        "selected_clients": [
            current_participants[int(index)] for index in chosen
        ],
    })
    return aggregated, chosen


def compare_states(left, right):
    if left.keys() != right.keys():
        return False, float("inf")

    exact = True
    max_difference = 0.0

    for key in left:
        a, b = left[key], right[key]
        if a.shape != b.shape:
            return False, float("inf")

        if torch.is_floating_point(a) and torch.is_floating_point(b):
            difference = (
                float((a - b).abs().max().item()) if a.numel() else 0.0
            )
            max_difference = max(max_difference, difference)
            if not torch.equal(a, b):
                exact = False
        elif not torch.equal(a, b):
            exact = False
            max_difference = float("inf")

    return exact, max_difference


def main():
    global current_key, current_participants

    if OUT_ROOT.exists() or REPORT_PATH.exists():
        raise FileExistsError("Diagnostic output already exists; refusing overwrite.")

    simulation.krum = capture_krum
    simulation._select_participating_clients = capture_select

    try:
        for aggregator in AGGREGATORS:
            for condition in CONDITIONS:
                suffix = "clean" if condition == "clean" else condition + "_20"
                config_path = (
                    ROOT / "configs" /
                    f"mnist_{aggregator}_{suffix}_seed43.yaml"
                )
                if not config_path.is_file():
                    raise FileNotFoundError(config_path)

                with config_path.open("r", encoding="utf-8") as handle:
                    cfg = yaml.safe_load(handle)

                if int(cfg["run"]["seed"]) != 43:
                    raise ValueError(f"Unexpected seed: {config_path}")
                if cfg["federation"]["aggregator"].lower() != aggregator:
                    raise ValueError(f"Unexpected aggregator: {config_path}")

                cfg["run"]["name"] = (
                    f"diagnostic_malicious_{aggregator}_{condition}_seed43"
                )
                cfg["run"]["output_dir"] = str(OUT_ROOT)
                cfg["data"]["download"] = False

                current_key = (aggregator, condition)
                current_participants = None
                captures[current_key] = []

                print(f"\nRunning {aggregator} / {condition} / seed 43")
                result = simulation.run_experiment(cfg)
                print("Run output:", result)

                expected_rounds = int(cfg["training"]["rounds"])
                if len(captures[current_key]) != expected_rounds:
                    raise RuntimeError(
                        f"Expected {expected_rounds} captured rounds; "
                        f"got {len(captures[current_key])}"
                    )
    finally:
        simulation.krum = original_krum
        simulation._select_participating_clients = original_select

    rows = []

    # Primary comparisons: attacked conditions against each other.
    for aggregator in AGGREGATORS:
        for comparison in ("scale", "labelflip"):
            for round_index, (reference, other) in enumerate(zip(
                captures[(aggregator, "signflip")],
                captures[(aggregator, comparison)],
            ), start=1):
                global_equal, global_diff = compare_states(
                    reference["global_state"], other["global_state"]
                )

                if reference["participants"] != other["participants"]:
                    raise RuntimeError("Participant IDs differ across attacks.")

                for cid in TARGET_CLIENTS:
                    exact, difference = compare_states(
                        reference["updates"][cid], other["updates"][cid]
                    )
                    rows.append({
                        "aggregator": aggregator,
                        "reference_condition": "signflip",
                        "comparison_condition": comparison,
                        "round": round_index,
                        "client_id": cid,
                        "comparison_scope": "attack_vs_attack",
                        "global_state_equal": global_equal,
                        "global_max_abs_difference": global_diff,
                        "update_exact_equal": exact,
                        "update_max_abs_difference": difference,
                        "reference_selected": cid in reference["selected_clients"],
                        "comparison_selected": cid in other["selected_clients"],
                    })

        # Clean reference comparisons. Round 1 shares the same initial model;
        # later rounds are reported with their global-state equality indicator.
        for attack in ATTACKED:
            for round_index, (clean, attacked) in enumerate(zip(
                captures[(aggregator, "clean")],
                captures[(aggregator, attack)],
            ), start=1):
                global_equal, global_diff = compare_states(
                    clean["global_state"], attacked["global_state"]
                )

                for cid in TARGET_CLIENTS:
                    exact, difference = compare_states(
                        clean["updates"][cid], attacked["updates"][cid]
                    )
                    rows.append({
                        "aggregator": aggregator,
                        "reference_condition": "clean",
                        "comparison_condition": attack,
                        "round": round_index,
                        "client_id": cid,
                        "comparison_scope": "clean_vs_attack",
                        "global_state_equal": global_equal,
                        "global_max_abs_difference": global_diff,
                        "update_exact_equal": exact,
                        "update_max_abs_difference": difference,
                        "reference_selected": cid in clean["selected_clients"],
                        "comparison_selected": cid in attacked["selected_clients"],
                    })

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with REPORT_PATH.open("w", newline="", encoding="utf-8") as handle:
        fields = [
            "aggregator", "reference_condition", "comparison_condition",
            "round", "client_id", "comparison_scope", "global_state_equal",
            "global_max_abs_difference", "update_exact_equal",
            "update_max_abs_difference", "reference_selected",
            "comparison_selected",
        ]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    print("\n===== ATTACK-TO-ATTACK MALICIOUS UPDATE SUMMARY =====")
    for aggregator in AGGREGATORS:
        for comparison in ("scale", "labelflip"):
            subset = [
                row for row in rows
                if row["aggregator"] == aggregator
                and row["comparison_condition"] == comparison
                and row["comparison_scope"] == "attack_vs_attack"
            ]
            equal = sum(row["update_exact_equal"] for row in subset)
            selected = sum(
                bool(row["reference_selected"]) or bool(row["comparison_selected"])
                for row in subset
            )
            print(
                f"{aggregator}: signflip vs {comparison}: "
                f"{equal}/{len(subset)} malicious updates exactly equal; "
                f"{selected} malicious selections across both conditions"
            )

    print("\nReport:", REPORT_PATH)
    print("Diagnostic outputs:", OUT_ROOT)


if __name__ == "__main__":
    main()

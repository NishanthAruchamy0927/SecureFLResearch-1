from __future__ import annotations

import csv
import sys
from pathlib import Path

import torch
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from securefl.server import simulation

OUT_ROOT = ROOT / "results_diagnostic_seed43"
REPORT_PATH = ROOT / "reports" / "seed43_update_capture_comparison.csv"

if OUT_ROOT.exists():
    raise FileExistsError(f"Refusing to reuse existing directory: {OUT_ROOT}")
if REPORT_PATH.exists():
    raise FileExistsError(f"Refusing to overwrite existing report: {REPORT_PATH}")

AGGREGATORS = ("krum", "multi_krum")
ATTACKS = ("signflip", "scale", "labelflip")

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
    if current_key is None:
        raise RuntimeError("Krum was called without an active diagnostic case.")
    if current_participants is None:
        raise RuntimeError("Participant IDs were not captured.")
    if len(current_participants) != len(client_states):
        raise RuntimeError("Participant/update count mismatch.")

    result = original_krum(global_state, client_states, *args, **kwargs)
    aggregated, chosen = result

    record = {
        "participants": list(current_participants),
        "global_state": clone_state(global_state),
        "updates": [clone_state(state) for state in client_states],
        "selected_clients": [
            current_participants[int(index)] for index in chosen
        ],
    }
    captures[current_key].append(record)
    return aggregated, chosen


def compare_states(left, right):
    if left.keys() != right.keys():
        return False, float("inf")

    exact = True
    max_difference = 0.0

    for key in left:
        a = left[key]
        b = right[key]

        if torch.is_floating_point(a) and torch.is_floating_point(b):
            difference = float((a - b).abs().max().item()) if a.numel() else 0.0
            max_difference = max(max_difference, difference)
            if not torch.equal(a, b):
                exact = False
        else:
            if not torch.equal(a, b):
                exact = False
                max_difference = float("inf")

    return exact, max_difference


def main():
    global current_key, current_participants

    # All ten clients participate in these seed-43 configurations.
    malicious_clients = simulation.choose_malicious_clients(10, 0.20, 43)
    print("Malicious client IDs:", sorted(malicious_clients))
    print("Diagnostic output:", OUT_ROOT)

    simulation.krum = capture_krum
    simulation._select_participating_clients = capture_select

    try:
        for aggregator in AGGREGATORS:
            for attack in ATTACKS:
                config_path = (
                    ROOT / "configs" /
                    f"mnist_{aggregator}_{attack}_20_seed43.yaml"
                )
                if not config_path.is_file():
                    raise FileNotFoundError(config_path)

                with config_path.open("r", encoding="utf-8") as handle:
                    cfg = yaml.safe_load(handle)

                if int(cfg["run"]["seed"]) != 43:
                    raise ValueError(f"Unexpected seed in {config_path}")
                if cfg["federation"]["aggregator"].lower() != aggregator:
                    raise ValueError(f"Unexpected aggregator in {config_path}")

                # Prevent the diagnostic from touching original result folders.
                cfg["run"]["name"] = f"diagnostic_{aggregator}_{attack}_seed43"
                cfg["run"]["output_dir"] = str(OUT_ROOT)
                cfg["data"]["download"] = False

                current_key = (aggregator, attack)
                current_participants = None
                captures[current_key] = []

                print(f"\nRunning {aggregator} / {attack} / seed 43")
                result_dir = simulation.run_experiment(cfg)
                print("Run output:", result_dir)

                if len(captures[current_key]) != int(cfg["training"]["rounds"]):
                    raise RuntimeError(
                        f"Expected {cfg['training']['rounds']} captured rounds; "
                        f"got {len(captures[current_key])}"
                    )

    finally:
        simulation.krum = original_krum
        simulation._select_participating_clients = original_select

    rows = []

    for aggregator in AGGREGATORS:
        reference_rounds = captures[(aggregator, "signflip")]

        for attack in ("scale", "labelflip"):
            comparison_rounds = captures[(aggregator, attack)]

            for round_index, (reference, comparison) in enumerate(
                zip(reference_rounds, comparison_rounds), start=1
            ):
                if reference["participants"] != comparison["participants"]:
                    raise RuntimeError(
                        f"Participant mismatch: {aggregator}, {attack}, "
                        f"round {round_index}"
                    )

                global_equal, global_max_diff = compare_states(
                    reference["global_state"], comparison["global_state"]
                )
                rows.append({
                    "aggregator": aggregator,
                    "reference_attack": "signflip",
                    "comparison_attack": attack,
                    "round": round_index,
                    "client_id": "GLOBAL_MODEL",
                    "client_role": "global",
                    "exact_equal": global_equal,
                    "max_abs_difference": global_max_diff,
                })

                for position, client_id in enumerate(reference["participants"]):
                    update_equal, update_max_diff = compare_states(
                        reference["updates"][position],
                        comparison["updates"][position],
                    )
                    rows.append({
                        "aggregator": aggregator,
                        "reference_attack": "signflip",
                        "comparison_attack": attack,
                        "round": round_index,
                        "client_id": client_id,
                        "client_role": (
                            "malicious" if client_id in malicious_clients
                            else "benign"
                        ),
                        "exact_equal": update_equal,
                        "max_abs_difference": update_max_diff,
                    })

                print(
                    f"{aggregator} round {round_index} vs {attack}: "
                    f"selected clients identical = "
                    f"{reference['selected_clients'] == comparison['selected_clients']}"
                )

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with REPORT_PATH.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "aggregator",
                "reference_attack",
                "comparison_attack",
                "round",
                "client_id",
                "client_role",
                "exact_equal",
                "max_abs_difference",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)

    print("\n===== UPDATE COMPARISON SUMMARY =====")
    for aggregator in AGGREGATORS:
        for attack in ("scale", "labelflip"):
            subset = [
                row for row in rows
                if row["aggregator"] == aggregator
                and row["comparison_attack"] == attack
                and row["client_role"] == "benign"
            ]
            equal_count = sum(row["exact_equal"] for row in subset)
            print(
                f"{aggregator} vs {attack}: "
                f"{equal_count}/{len(subset)} benign client-round updates "
                "are exactly equal to signflip"
            )

    print("\nComparison report:", REPORT_PATH)
    print("Diagnostic runs:", OUT_ROOT)


if __name__ == "__main__":
    main()

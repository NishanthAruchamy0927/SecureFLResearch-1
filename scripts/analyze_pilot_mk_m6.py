"""Summarise the Multi-Krum m=6 pilot and compare it with the historical pilot arms.

Reads results_pilot_mk_m6/ (this pilot) and results_pilot/ (the 26 historical pilot
runs with the same 3-round CPU settings) and writes reports/PILOT_MK_M6_RESULTS.csv.
Pilot data are feasibility evidence only and are never pooled with protocol v2.

Optional: --determinism-reference DIR compares one earlier execution of
pilot_mnist_multi_krum_m6_none_seed43 with the logged one (round hashes and metrics).
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PILOT = ROOT / "results_pilot_mk_m6"
HISTORICAL = ROOT / "results_pilot"
OUTPUT = ROOT / "reports" / "PILOT_MK_M6_RESULTS.csv"


def final_from_metrics(path: Path) -> tuple[float | None, float | None]:
    """Last non-empty accuracy/macro-F1 row (historical files split one round over two rows)."""
    accuracy = f1 = None
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("accuracy"):
                accuracy, f1 = float(row["accuracy"]), float(row["macro_f1"])
    return accuracy, f1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--determinism-reference", type=Path)
    args = parser.parse_args()

    rows = []
    for run in sorted(PILOT.iterdir()):
        summary = json.loads((run / "summary.json").read_text(encoding="utf-8"))
        status = json.loads((run / "run_status.json").read_text(encoding="utf-8"))
        rounds = [json.loads(line) for line in (run / "round_diagnostics.jsonl").read_text(encoding="utf-8").splitlines() if line]
        malicious_selected = sum(len(r.get("malicious_selected") or []) for r in rounds)
        selections = sum(len(r.get("selected_clients") or []) for r in rounds)
        condition, seed = summary["attack_type"], summary["seed"]
        row = {
            "run": run.name, "status": status.get("status"), "condition": condition, "seed": seed,
            "malicious_clients": " ".join(map(str, summary["malicious_clients"])),
            "f_assumed": summary["assumed_byzantine_count"], "m": summary["multi_krum_m"], "rounds": summary["rounds"],
            "multi_krum_accuracy": summary["final_metrics"]["accuracy"],
            "multi_krum_macro_f1": summary["final_metrics"]["macro_f1"],
            "malicious_selected": malicious_selected, "selections": selections,
            "source_sha256": summary["source_sha256"], "source_manifest_verified": summary["source_manifest_verified"],
        }
        for agg in ("fedavg", "krum"):
            hist = HISTORICAL / f"pilot_mnist_{agg}_{condition}_seed{seed}"
            acc = final_from_metrics(hist / "metrics.csv")[0] if (hist / "metrics.csv").is_file() else None
            row[f"historical_{agg}_accuracy"] = acc
        rows.append(row)
        print(f"{run.name}: acc={row['multi_krum_accuracy']:.4f} malicious_selected={malicious_selected}/{selections} "
              f"fedavg={row['historical_fedavg_accuracy']} krum={row['historical_krum_accuracy']}")

    with OUTPUT.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} runs -> {OUTPUT.relative_to(ROOT)}")

    if args.determinism_reference:
        name = "pilot_mnist_multi_krum_m6_none_seed43"
        def load(directory: Path) -> list[dict]:
            return [json.loads(line) for line in (directory / "round_diagnostics.jsonl").read_text(encoding="utf-8").splitlines() if line]
        a, b = load(args.determinism_reference), load(PILOT / name)
        same_hashes = [x["global_state_after_sha256"] for x in a] == [x["global_state_after_sha256"] for x in b]
        same_metrics = [x["test"] for x in a] == [x["test"] for x in b]
        print(f"determinism {name}: round hashes identical={same_hashes}, test metrics identical={same_metrics}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

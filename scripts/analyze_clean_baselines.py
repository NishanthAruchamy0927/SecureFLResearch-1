import csv
import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
REPORTS = ROOT / "reports"

AGGREGATORS = ["fedavg", "krum", "multi_krum"]
SEEDS = [43, 44, 45, 46]

round_records = []
final_records = []

for aggregator in AGGREGATORS:
    for seed in SEEDS:
        run_name = f"mnist_{aggregator}_clean_seed{seed}"
        run_dir = RESULTS / run_name

        summary_path = run_dir / "summary.json"
        metrics_path = run_dir / "metrics.csv"

        if not summary_path.exists() or not metrics_path.exists():
            raise FileNotFoundError(f"Missing result file in {run_name}")

        with summary_path.open(encoding="utf-8") as f:
            summary = json.load(f)

        expected = {
            "run_name": run_name,
            "seed": seed,
            "dataset": "mnist",
            "partition": "iid",
            "aggregator": aggregator,
        }

        for key, value in expected.items():
            if summary.get(key) != value:
                raise ValueError(
                    f"{run_name}: expected {key}={value}, "
                    f"found {summary.get(key)}"
                )

        if summary.get("malicious_clients") != []:
            raise ValueError(f"{run_name}: malicious clients are not empty")

        evaluations = []

        with metrics_path.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                # Krum/Multi-Krum also have client-selection rows.
                # Keep only rows containing evaluation accuracy.
                if not row.get("accuracy", "").strip():
                    continue

                record = {
                    "aggregator": aggregator,
                    "seed": seed,
                    "round": int(row["round"]),
                    "accuracy": float(row["accuracy"]),
                    "macro_f1": float(row["macro_f1"]),
                    "num_malicious": int(float(row["num_malicious"])),
                }

                if record["num_malicious"] != 0:
                    raise ValueError(f"{run_name}: malicious evaluation row")

                evaluations.append(record)

        evaluations.sort(key=lambda x: x["round"])

        if [r["round"] for r in evaluations] != [1, 2, 3]:
            raise ValueError(
                f"{run_name}: expected exactly rounds 1, 2, 3"
            )

        round_records.extend(evaluations)
        final_records.append(evaluations[-1])

if len(round_records) != 36 or len(final_records) != 12:
    raise ValueError("Unexpected total number of evaluation records")

round_output = REPORTS / "clean_baseline_round_metrics.csv"
summary_output = REPORTS / "clean_baseline_final_summary.csv"

if round_output.exists() or summary_output.exists():
    raise FileExistsError("Report output already exists; refusing to overwrite")

with round_output.open("w", newline="", encoding="utf-8-sig") as f:
    writer = csv.DictWriter(
        f,
        fieldnames=[
            "aggregator", "seed", "round",
            "accuracy", "macro_f1", "num_malicious"
        ],
    )
    writer.writeheader()
    writer.writerows(round_records)

summary_rows = []

for aggregator in AGGREGATORS:
    records = [r for r in final_records if r["aggregator"] == aggregator]
    accuracies = [r["accuracy"] for r in records]
    macro_f1s = [r["macro_f1"] for r in records]

    summary_rows.append({
        "aggregator": aggregator,
        "number_of_seeds": len(records),
        "mean_final_accuracy": statistics.mean(accuracies),
        "sample_sd_final_accuracy": statistics.stdev(accuracies),
        "mean_final_macro_f1": statistics.mean(macro_f1s),
        "sample_sd_final_macro_f1": statistics.stdev(macro_f1s),
    })

with summary_output.open("w", newline="", encoding="utf-8-sig") as f:
    writer = csv.DictWriter(f, fieldnames=list(summary_rows[0].keys()))
    writer.writeheader()
    writer.writerows(summary_rows)

print("CLEAN BASELINE ANALYSIS COMPLETED")
print(f"Validated runs: {len(final_records)}/12")
print(f"Evaluation records: {len(round_records)}/36")
print(f"Round-level report: {round_output}")
print(f"Final summary report: {summary_output}")
print("\nFINAL-ROUND MEAN AND SAMPLE STANDARD DEVIATION")

for row in summary_rows:
    print(
        f"{row['aggregator']:12s} "
        f"Accuracy={row['mean_final_accuracy']:.4f} "
        f"+/- {row['sample_sd_final_accuracy']:.4f} | "
        f"Macro-F1={row['mean_final_macro_f1']:.4f} "
        f"+/- {row['sample_sd_final_macro_f1']:.4f}"
    )

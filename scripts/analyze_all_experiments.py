import ast
import csv
import json
import statistics
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
CONFIGS = ROOT / "configs"
REPORTS = ROOT / "reports"

AGGREGATORS = ["fedavg", "krum", "multi_krum"]
SEEDS = [43, 44, 45, 46]
ATTACKS = {
    "signflip_20": "sign_flip",
    "scale_20": "scale",
    "labelflip_20": "label_flip",
}

OUTPUTS = {
    "rounds": REPORTS / "all_experiments_round_metrics.csv",
    "summary": REPORTS / "all_experiments_final_summary.csv",
    "matched": REPORTS / "matched_attack_comparison.csv",
    "selections": REPORTS / "client_selection_summary.csv",
}

# Refuse to overwrite any existing output.
existing = [str(path) for path in OUTPUTS.values() if path.exists()]
if existing:
    raise FileExistsError(
        "Refusing to overwrite existing reports:\n" + "\n".join(existing)
    )

round_records = []
final_records = []
selection_records = []
validated_runs = []

def require(condition, message):
    if not condition:
        raise ValueError(message)

def load_yaml(path):
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)

def validate_run(run_name, aggregator, seed, condition, expected_attack):
    run_dir = RESULTS / run_name
    summary_path = run_dir / "summary.json"
    metrics_path = run_dir / "metrics.csv"
    config_path = CONFIGS / f"{run_name}.yaml"

    for path in (summary_path, metrics_path, config_path):
        require(path.is_file(), f"{run_name}: missing file: {path}")

    with summary_path.open(encoding="utf-8") as f:
        summary = json.load(f)

    expected_summary = {
        "run_name": run_name,
        "seed": seed,
        "dataset": "mnist",
        "partition": "iid",
        "aggregator": aggregator,
    }

    for key, value in expected_summary.items():
        require(
            summary.get(key) == value,
            f"{run_name}: summary {key}: expected {value}, "
            f"found {summary.get(key)}"
        )

    malicious = summary.get("malicious_clients")
    require(isinstance(malicious, list), f"{run_name}: invalid malicious_clients")

    if condition == "clean":
        require(malicious == [], f"{run_name}: clean run has malicious clients")
    else:
        require(
            len(malicious) == 2 and len(set(malicious)) == 2,
            f"{run_name}: expected exactly two distinct malicious clients"
        )

    config = load_yaml(config_path)
    require(isinstance(config, dict), f"{run_name}: invalid YAML configuration")

    run_cfg = config.get("run", {})
    data_cfg = config.get("data", {})
    federation_cfg = config.get("federation", {})
    attack_cfg = config.get("attack", {})

    require(run_cfg.get("name") == run_name, f"{run_name}: YAML run.name mismatch")
    require(run_cfg.get("seed") == seed, f"{run_name}: YAML seed mismatch")
    require(data_cfg.get("name") == "mnist", f"{run_name}: YAML dataset mismatch")
    require(data_cfg.get("partition") == "iid", f"{run_name}: YAML partition mismatch")
    require(data_cfg.get("num_clients") == 10, f"{run_name}: expected 10 clients")
    require(
        federation_cfg.get("aggregator") == aggregator,
        f"{run_name}: YAML aggregator mismatch"
    )

    require(
        config.get("training", {}).get("rounds") == 3,
        f"{run_name}: expected 3 configured rounds"
    )

    if condition != "clean":
        require(
            attack_cfg.get("type") == expected_attack,
            f"{run_name}: expected attack type {expected_attack}, "
            f"found {attack_cfg.get('type')}"
        )
        require(
            float(attack_cfg.get("malicious_fraction", -1)) == 0.2,
            f"{run_name}: expected malicious_fraction 0.2"
        )
        if expected_attack == "scale":
            require(
                float(attack_cfg.get("scale_factor", -1)) == 10.0,
                f"{run_name}: expected scale_factor 10.0"
            )
        if expected_attack == "label_flip":
            require(
                attack_cfg.get("flip_source") == 1
                and attack_cfg.get("flip_target") == 7,
                f"{run_name}: unexpected label-flip source/target"
            )

    evaluations = []
    run_selections = []

    with metrics_path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames or []

        require("round" in fields, f"{run_name}: metrics missing round column")
        require("accuracy" in fields, f"{run_name}: metrics missing accuracy column")
        require("macro_f1" in fields, f"{run_name}: metrics missing macro_f1 column")

        for row in reader:
            round_number = int(row["round"])

            # Selection rows have a selected-client list but no evaluation metrics.
            selected_text = row.get("krum_selected_clients", "")
            if selected_text and selected_text.strip():
                selected = ast.literal_eval(selected_text)
                require(
                    isinstance(selected, list),
                    f"{run_name}: invalid selected-client list"
                )
                overlap = sorted(set(selected).intersection(malicious))

                run_selections.append({
                    "run_name": run_name,
                    "aggregator": aggregator,
                    "condition": condition,
                    "attack_type": expected_attack or "none",
                    "seed": seed,
                    "round": round_number,
                    "selected_clients": json.dumps(selected),
                    "number_selected": len(selected),
                    "malicious_clients": json.dumps(malicious),
                    "malicious_selected": json.dumps(overlap),
                    "number_malicious_selected": len(overlap),
                })

            # Only rows with both evaluation metrics count as evaluation records.
            if not row.get("accuracy", "").strip():
                continue

            require(
                row.get("macro_f1", "").strip(),
                f"{run_name}: evaluation row has no Macro-F1"
            )

            accuracy = float(row["accuracy"])
            macro_f1 = float(row["macro_f1"])
            num_malicious = int(float(row["num_malicious"]))

            require(0.0 <= accuracy <= 1.0, f"{run_name}: accuracy outside [0,1]")
            require(0.0 <= macro_f1 <= 1.0, f"{run_name}: Macro-F1 outside [0,1]")
            require(
                num_malicious == len(malicious),
                f"{run_name}: evaluation malicious-client count mismatch"
            )

            record = {
                "run_name": run_name,
                "aggregator": aggregator,
                "condition": condition,
                "attack_type": expected_attack or "none",
                "seed": seed,
                "round": round_number,
                "accuracy": accuracy,
                "macro_f1": macro_f1,
                "num_malicious": num_malicious,
            }
            evaluations.append(record)

    evaluations.sort(key=lambda r: r["round"])

    require(
        [r["round"] for r in evaluations] == [1, 2, 3],
        f"{run_name}: expected exactly one evaluation for rounds 1, 2, 3"
    )

    if aggregator == "fedavg":
        require(not run_selections, f"{run_name}: unexpected selection records")
    else:
        require(
            len(run_selections) == 3,
            f"{run_name}: expected one selection record per round"
        )
        require(
            sorted(r["round"] for r in run_selections) == [1, 2, 3],
            f"{run_name}: invalid selection rounds"
        )

    round_records.extend(evaluations)
    final_records.append(evaluations[-1])
    selection_records.extend(run_selections)
    validated_runs.append(run_name)


# Validate all 12 clean baselines.
for aggregator in AGGREGATORS:
    for seed in SEEDS:
        name = f"mnist_{aggregator}_clean_seed{seed}"
        validate_run(name, aggregator, seed, "clean", None)

# Validate all 36 attack runs.
for aggregator in AGGREGATORS:
    for seed in SEEDS:
        for suffix, attack_type in ATTACKS.items():
            name = f"mnist_{aggregator}_{suffix}_seed{seed}"
            validate_run(name, aggregator, seed, suffix, attack_type)

require(len(validated_runs) == 48, "Expected 48 validated runs")
require(len(round_records) == 144, "Expected 144 evaluation records")
require(len(final_records) == 48, "Expected 48 final-round records")

# Build final-round mean and sample SD for each aggregator/condition.
summary_rows = []
conditions = [("clean", "none")] + [
    (suffix, attack_type) for suffix, attack_type in ATTACKS.items()
]

for aggregator in AGGREGATORS:
    for condition, attack_type in conditions:
        records = [
            r for r in final_records
            if r["aggregator"] == aggregator
            and r["condition"] == condition
        ]
        require(len(records) == 4, f"{aggregator}/{condition}: expected 4 seeds")

        accuracies = [r["accuracy"] for r in records]
        macro_f1s = [r["macro_f1"] for r in records]

        summary_rows.append({
            "aggregator": aggregator,
            "condition": condition,
            "attack_type": attack_type,
            "number_of_seeds": len(records),
            "mean_final_accuracy": statistics.mean(accuracies),
            "sample_sd_final_accuracy": statistics.stdev(accuracies),
            "mean_final_macro_f1": statistics.mean(macro_f1s),
            "sample_sd_final_macro_f1": statistics.stdev(macro_f1s),
        })

# Matched-seed comparison: attacked final result minus same-seed clean result.
matched_rows = []

for aggregator in AGGREGATORS:
    for suffix, attack_type in ATTACKS.items():
        for seed in SEEDS:
            clean = next(
                r for r in final_records
                if r["aggregator"] == aggregator
                and r["condition"] == "clean"
                and r["seed"] == seed
            )
            attacked = next(
                r for r in final_records
                if r["aggregator"] == aggregator
                and r["condition"] == suffix
                and r["seed"] == seed
            )

            matched_rows.append({
                "aggregator": aggregator,
                "attack_condition": suffix,
                "attack_type": attack_type,
                "seed": seed,
                "clean_accuracy": clean["accuracy"],
                "attacked_accuracy": attacked["accuracy"],
                "accuracy_change": attacked["accuracy"] - clean["accuracy"],
                "accuracy_change_percentage_points":
                    (attacked["accuracy"] - clean["accuracy"]) * 100,
                "clean_macro_f1": clean["macro_f1"],
                "attacked_macro_f1": attacked["macro_f1"],
                "macro_f1_change": attacked["macro_f1"] - clean["macro_f1"],
            })

# Prepare all report contents in memory before writing any output.
def write_csv(path, rows, fieldnames):
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

round_fields = [
    "run_name", "aggregator", "condition", "attack_type",
    "seed", "round", "accuracy", "macro_f1", "num_malicious"
]
summary_fields = list(summary_rows[0].keys())
matched_fields = list(matched_rows[0].keys())
selection_fields = [
    "run_name", "aggregator", "condition", "attack_type", "seed",
    "round", "selected_clients", "number_selected",
    "malicious_clients", "malicious_selected", "number_malicious_selected"
]

# Recheck paths immediately before writing.
existing = [str(path) for path in OUTPUTS.values() if path.exists()]
if existing:
    raise FileExistsError(
        "Output appeared during analysis; refusing to overwrite:\n"
        + "\n".join(existing)
    )

REPORTS.mkdir(parents=True, exist_ok=True)

write_csv(OUTPUTS["rounds"], round_records, round_fields)
write_csv(OUTPUTS["summary"], summary_rows, summary_fields)
write_csv(OUTPUTS["matched"], matched_rows, matched_fields)
write_csv(OUTPUTS["selections"], selection_records, selection_fields)

print("COMBINED EXPERIMENT ANALYSIS COMPLETED")
print(f"Validated runs: {len(validated_runs)}/48")
print(f"Evaluation records: {len(round_records)}/144")
print(f"Matched comparisons: {len(matched_rows)}/36")
print(f"Client-selection records: {len(selection_records)}")

for key, path in OUTPUTS.items():
    print(f"{key.capitalize()} report: {path}")

print("\nFINAL-ROUND MEAN AND SAMPLE SD")
for row in summary_rows:
    print(
        f"{row['aggregator']:12s} "
        f"{row['condition']:14s} "
        f"Accuracy={row['mean_final_accuracy']:.4f} "
        f"+/- {row['sample_sd_final_accuracy']:.4f} | "
        f"Macro-F1={row['mean_final_macro_f1']:.4f} "
        f"+/- {row['sample_sd_final_macro_f1']:.4f}"
    )

print("\nNOTE: Accuracy changes are descriptive matched-seed comparisons.")
print("Four seeds do not establish statistical significance or universal robustness.")

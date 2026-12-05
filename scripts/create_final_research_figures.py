from pathlib import Path
import csv
import hashlib
import json
import math
import statistics
import sys

import matplotlib
matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import scipy
from scipy.stats import t

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"

METRICS_PATH = REPORTS / "final_verified_metrics_4seeds.csv"
SCORES_PATH = REPORTS / "final_verified_krum_scores_4seeds.csv"
OUT_DIR = REPORTS / "figures"

SEEDS = {43, 44, 45, 46}
AGGREGATORS = ["krum", "multi_krum"]
ATTACKS = ["signflip", "scale", "labelflip"]
ROUNDS = [1, 2, 3]
CLIENTS = set(range(10))
MALICIOUS_IDS = {
    43: {4, 6},
    44: {1, 6},
    45: {5, 8},
    46: {4, 9},
}

def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def require(condition, message):
    if not condition:
        raise ValueError("VALIDATION FAILED: " + message)

def as_bool(value):
    return str(value).strip().lower() in {"true", "1", "yes"}

for path in [METRICS_PATH, SCORES_PATH]:
    require(path.is_file(), f"Missing input: {path}")

require(not OUT_DIR.exists(), f"Refusing to overwrite: {OUT_DIR}")

metrics = pd.read_csv(METRICS_PATH)
scores = pd.read_csv(SCORES_PATH)

# ------------------------------------------------------------
# Input validation
# ------------------------------------------------------------

require(len(metrics) == 96, "Expected 96 metric records")
require(len(scores) == 960, "Expected 960 score records")

expected_metric_keys = {
    (seed, agg, condition, rnd)
    for seed in SEEDS
    for agg in AGGREGATORS
    for condition in ["clean"] + ATTACKS
    for rnd in ROUNDS
}

metric_keys = {
    (int(r.seed), r.aggregator, r.condition, int(r.round))
    for r in metrics.itertuples()
}
require(metric_keys == expected_metric_keys, "Metric coverage mismatch")

require(
    np.isfinite(metrics[["accuracy", "macro_f1"]].to_numpy()).all(),
    "Non-finite evaluation metric"
)

# Confirm attack conditions are identical at the seed level.
indexed = metrics.set_index(["seed", "aggregator", "condition", "round"])

for seed in SEEDS:
    for agg in AGGREGATORS:
        for rnd in ROUNDS:
            reference = indexed.loc[(seed, agg, "signflip", rnd)]
            for attack in ["scale", "labelflip"]:
                candidate = indexed.loc[(seed, agg, attack, rnd)]
                require(
                    float(reference["accuracy"]) == float(candidate["accuracy"])
                    and float(reference["macro_f1"]) == float(candidate["macro_f1"]),
                    f"Attack conditions differ: {seed}, {agg}, {rnd}, {attack}"
                )

# Validate score data and retain one representative attack condition.
score_keys = set()
for r in scores.itertuples():
    key = (
        int(r.seed), r.aggregator, r.condition,
        int(r.round), int(r.client_id)
    )
    require(key not in score_keys, f"Duplicate score key: {key}")
    score_keys.add(key)

    expected_malicious = (
        int(r.client_id) in MALICIOUS_IDS[int(r.seed)]
        if r.condition != "clean" else False
    )
    require(
        as_bool(r.is_malicious) == expected_malicious,
        f"Incorrect malicious label: {key}"
    )
    require(
        not (as_bool(r.is_malicious) and as_bool(r.selected)),
        f"Malicious client selected: {key}"
    )

diagnostic = scores[scores["condition"] == "signflip"].copy()
require(len(diagnostic) == 240, "Expected 240 representative diagnostic rows")

diagnostic["is_malicious"] = diagnostic["is_malicious"].map(as_bool)
diagnostic["selected"] = diagnostic["selected"].map(as_bool)
diagnostic["rank"] = diagnostic["rank"].astype(int)

# There should be 24 groups: 4 seeds x 2 aggregators x 3 rounds.
diag_groups = diagnostic.groupby(["seed", "aggregator", "round"])
require(len(diag_groups) == 24, "Unexpected diagnostic group count")

for key, group in diag_groups:
    require(
        set(group["client_id"].astype(int)) == CLIENTS,
        f"Client coverage problem in {key}"
    )
    require(
        int(group["is_malicious"].sum()) == 2,
        f"Expected two malicious clients in {key}"
    )

# ------------------------------------------------------------
# Shared figure styling
# ------------------------------------------------------------

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 10,
    "axes.titlesize": 11,
    "axes.labelsize": 10,
    "legend.fontsize": 9,
    "figure.titlesize": 14,
    "savefig.facecolor": "white",
    "figure.facecolor": "white",
})

OUT_DIR.mkdir(parents=True, exist_ok=False)

def save_figure(fig, stem):
    png = OUT_DIR / f"{stem}.png"
    pdf = OUT_DIR / f"{stem}.pdf"
    fig.savefig(png, dpi=300, bbox_inches="tight")
    fig.savefig(pdf, bbox_inches="tight")
    plt.close(fig)
    return [png, pdf]

outputs = []

# ------------------------------------------------------------
# Figure 1: Training performance
# ------------------------------------------------------------

fig, axes = plt.subplots(2, 2, figsize=(12, 8), sharex=True)
fig.suptitle(
    "Federated learning performance across communication rounds\n"
    "Mean ± sample SD across four random seeds",
    y=1.02
)

metric_specs = [
    ("accuracy", "Accuracy (%)"),
    ("macro_f1", "Macro-F1 (%)"),
]

for row_index, (metric, ylabel) in enumerate(metric_specs):
    for col_index, agg in enumerate(AGGREGATORS):
        ax = axes[row_index, col_index]

        for condition, label, marker in [
            ("clean", "Clean", "o"),
            ("signflip", "Attacked (representative)", "s"),
        ]:
            means = []
            deviations = []

            for rnd in ROUNDS:
                subset = metrics[
                    (metrics["aggregator"] == agg)
                    & (metrics["condition"] == condition)
                    & (metrics["round"] == rnd)
                ][metric].astype(float) * 100

                require(len(subset) == 4, "Unexpected seed count in figure 1")
                means.append(subset.mean())
                deviations.append(subset.std(ddof=1))

            ax.errorbar(
                ROUNDS, means, yerr=deviations,
                marker=marker, linewidth=2, capsize=4,
                label=label
            )

        ax.set_title(agg.replace("_", "-").title())
        ax.set_ylabel(ylabel)
        ax.set_xticks(ROUNDS)
        ax.set_xlabel("Communication round")
        ax.grid(True, alpha=0.25)
        ax.legend(frameon=False)

fig.tight_layout()
outputs += save_figure(fig, "figure1_training_performance")

# ------------------------------------------------------------
# Figure 2: Paired attack-minus-clean effects
# ------------------------------------------------------------

fig, axes = plt.subplots(2, 3, figsize=(14, 8), sharex="col")
fig.suptitle(
    "Paired attack effect relative to clean baseline\n"
    "Mean difference and 95% paired t-confidence interval (n=4 seeds)",
    y=1.02
)

for col_index, rnd in enumerate(ROUNDS):
    for row_index, (metric, metric_label) in enumerate(metric_specs):
        ax = axes[row_index, col_index]
        positions = [0, 1]

        for pos, agg in zip(positions, AGGREGATORS):
            differences = []

            for seed in sorted(SEEDS):
                clean = indexed.loc[(seed, agg, "clean", rnd)][metric]
                attacked = indexed.loc[(seed, agg, "signflip", rnd)][metric]
                differences.append((float(attacked) - float(clean)) * 100)

            mean_diff = statistics.mean(differences)
            sd = statistics.stdev(differences)
            se = sd / math.sqrt(len(differences))
            critical = float(t.ppf(0.975, df=3))
            margin = critical * se

            ax.errorbar(
                mean_diff, pos,
                xerr=margin,
                fmt="o", capsize=4, markersize=6
            )

        ax.axvline(0, linestyle="--", linewidth=1, alpha=0.7)
        ax.set_yticks(positions)
        ax.set_yticklabels(["Krum", "Multi-Krum"])
        ax.set_title(f"Round {rnd}")
        ax.set_xlabel("Attack − clean (percentage points)")
        ax.grid(True, axis="x", alpha=0.25)

        if col_index == 0:
            ax.set_ylabel(metric_label)

fig.tight_layout()
outputs += save_figure(fig, "figure2_paired_attack_effects")

# ------------------------------------------------------------
# Figure 3: Malicious-client selection and score ranks
# ------------------------------------------------------------

fig, axes = plt.subplots(1, 2, figsize=(12, 5))
fig.suptitle(
    "Krum-family diagnostic behaviour under representative attack",
    y=1.02
)

selection_rates = []
for agg in AGGREGATORS:
    subset = diagnostic[diagnostic["aggregator"] == agg]
    malicious = subset[subset["is_malicious"]]
    require(len(malicious) == 24, "Unexpected malicious diagnostic count")
    rate = malicious["selected"].mean() * 100
    selection_rates.append(rate)

axes[0].bar(["Krum", "Multi-Krum"], selection_rates)
axes[0].set_ylabel("Malicious-client selections (%)")
axes[0].set_title("Malicious-client selection frequency")
axes[0].set_ylim(0, 100)
axes[0].grid(True, axis="y", alpha=0.25)

for agg, label in zip(AGGREGATORS, ["Krum", "Multi-Krum"]):
    subset = diagnostic[diagnostic["aggregator"] == agg]
    malicious_ranks = subset.loc[
        subset["is_malicious"], "rank"
    ].to_numpy()
    benign_ranks = subset.loc[
        ~subset["is_malicious"], "rank"
    ].to_numpy()

    require(len(malicious_ranks) == 24, "Unexpected malicious rank count")
    require(len(benign_ranks) == 96, "Unexpected benign rank count")

    axes[1].hist(
        benign_ranks, bins=np.arange(0.5, 11.5, 1),
        density=True, histtype="step", linewidth=2,
        label=f"{label}: benign"
    )
    axes[1].hist(
        malicious_ranks, bins=np.arange(0.5, 11.5, 1),
        density=True, histtype="step", linewidth=2,
        linestyle="--", label=f"{label}: malicious"
    )

axes[1].set_xticks(range(1, 11))
axes[1].set_xlabel("Krum score rank (1 = best, 10 = worst)")
axes[1].set_ylabel("Normalized frequency")
axes[1].set_title("Client rank distributions")
axes[1].grid(True, alpha=0.25)
axes[1].legend(frameon=False)

fig.tight_layout()
outputs += save_figure(fig, "figure3_krum_diagnostics")

# ------------------------------------------------------------
# Figure manifest
# ------------------------------------------------------------

script_path = Path(__file__).resolve()

manifest = {
    "created_for": "SecureFL MNIST research figures",
    "input_files": {
        str(METRICS_PATH.relative_to(ROOT)): {
            "sha256": sha256(METRICS_PATH),
            "records": len(metrics),
        },
        str(SCORES_PATH.relative_to(ROOT)): {
            "sha256": sha256(SCORES_PATH),
            "records": len(scores),
        },
    },
    "script": {
        "path": str(script_path.relative_to(ROOT)),
        "sha256": sha256(script_path),
    },
    "environment": {
        "python": sys.version,
        "matplotlib": matplotlib.__version__,
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "scipy": scipy.__version__,
    },
    "methodology": {
        "seeds": sorted(SEEDS),
        "attack_condition_shown": "signflip",
        "other_attack_conditions": (
            "Verified identical evaluation metrics at seed level"
        ),
        "performance_error_bars": "Mean ± sample SD across four seeds",
        "paired_effect_intervals": "95% paired t interval, df=3",
        "diagnostic_attack_rows": (
            "One representative attack condition per seed, aggregator and round"
        ),
    },
    "outputs": [
        {
            "path": str(path.relative_to(ROOT)),
            "bytes": path.stat().st_size,
            "sha256": sha256(path),
        }
        for path in outputs
    ],
}

manifest_path = OUT_DIR / "figure_manifest.json"
manifest_path.write_text(
    json.dumps(manifest, indent=2),
    encoding="utf-8"
)

print("--- FIGURE GENERATION SUCCESS ---")
print("Metrics records:", len(metrics))
print("Score records:", len(scores))
print("Representative diagnostic records:", len(diagnostic))
print("Figures generated: 3")
print("Image/PDF files generated:", len(outputs))
print("Output directory:", OUT_DIR.resolve())

for path in outputs:
    print(
        f"{path.name}: {path.stat().st_size} bytes | "
        f"SHA-256 {sha256(path)}"
    )

print("Manifest:", manifest_path.resolve())
print("Manifest SHA-256:", sha256(manifest_path))
print("All input validation checks passed.")

from __future__ import annotations

import json
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
METRICS = REPORTS / "final_verified_metrics_4seeds.csv"
OUT_CSV = REPORTS / "verified_paired_statistics.csv"
OUT_MD = REPORTS / "STATISTICAL_ANALYSIS.md"


def bh_adjust(pvalues: list[float]) -> list[float]:
    values = np.asarray(pvalues, dtype=float)
    order = np.argsort(values)
    ranked = values[order]
    adjusted_ranked = ranked * len(ranked) / np.arange(1, len(ranked) + 1)
    adjusted_ranked = np.minimum.accumulate(adjusted_ranked[::-1])[::-1]
    adjusted = np.empty_like(adjusted_ranked)
    adjusted[order] = np.minimum(adjusted_ranked, 1.0)
    return adjusted.tolist()


def exact_sign_permutation(values: list[float]) -> float:
    """Two-sided exact sign-flip permutation test for paired differences."""
    observed = abs(float(np.mean(values)))
    n = len(values)
    extreme = 0
    total = 2 ** n
    for signs in product([-1, 1], repeat=n):
        permuted = float(np.mean([sign * value for sign, value in zip(signs, values)]))
        if abs(permuted) >= observed - 1e-12:
            extreme += 1
    return extreme / total


def cohen_dz(values: list[float]) -> float:
    deviations = np.asarray(values, dtype=float)
    sd = float(deviations.std(ddof=1))
    return float(deviations.mean() / sd) if sd > 0 else 0.0


def _markdown_table(frame: pd.DataFrame) -> str:
    headers = list(frame.columns)
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    for row in frame.itertuples(index=False):
        values = []
        for value in row:
            if isinstance(value, (float, np.floating)):
                values.append(f"{float(value):.6f}")
            else:
                values.append(str(value))
        lines.append("| " + " | ".join(values) + " |")
    return "\n".join(lines)


def main() -> None:
    if not METRICS.is_file():
        raise FileNotFoundError(METRICS)
    frame = pd.read_csv(METRICS)
    required = {"seed", "aggregator", "condition", "round", "accuracy", "macro_f1"}
    if not required.issubset(frame.columns):
        raise ValueError("Canonical metrics missing required columns")

    records = []
    for aggregator, rnd, metric in product(
        sorted(frame["aggregator"].unique()),
        sorted(frame["round"].unique()),
        ("accuracy", "macro_f1"),
    ):
        clean_rows = frame[(frame["aggregator"] == aggregator)
                           & (frame["condition"] == "clean")
                           & (frame["round"] == rnd)].set_index("seed")
        attack_rows = frame[(frame["aggregator"] == aggregator)
                            & (frame["condition"] == "signflip")
                            & (frame["round"] == rnd)].set_index("seed")
        seeds = sorted(set(clean_rows.index).intersection(attack_rows.index))
        differences = [float(attack_rows.loc[seed, metric] - clean_rows.loc[seed, metric])
                       for seed in seeds]
        values = np.asarray(differences, dtype=float)
        mean = float(values.mean())
        sd = float(values.std(ddof=1))
        ci = stats.t.interval(0.95, df=len(values) - 1,
                              loc=mean, scale=stats.sem(values))
        pvalue = exact_sign_permutation(differences)
        records.append({
            "aggregator": aggregator,
            "round": int(rnd),
            "metric": metric,
            "seeds": len(seeds),
            "mean_difference": mean,
            "mean_difference_pp": mean * 100,
            "sample_sd": sd,
            "median": float(np.median(values)),
            "iqr": float(stats.iqr(values)),
            "ci95_low_pp": ci[0] * 100,
            "ci95_high_pp": ci[1] * 100,
            "exact_sign_permutation_p": pvalue,
            "cohen_dz": cohen_dz(differences),
        })

    result = pd.DataFrame(records)
    result["bh_adjusted_p"] = bh_adjust(result["exact_sign_permutation_p"].tolist())
    result.to_csv(OUT_CSV, index=False)

    lines = [
        "# Statistical Analysis",
        "",
        "**Status:** Reproducible analysis of the existing verified canonical 4-seed dataset.",
        "",
        "This analysis does not create or interpolate experiments. Four independent seeds are exploratory unless the revised confirmatory protocol is rerun with the frozen seed set.",
        "",
        "## Method",
        "",
        "- Paired attack-minus-clean differences are matched within seed, aggregator, and round.",
        "- Mean, sample standard deviation, median, IQR, paired t 95% confidence intervals, exact sign-permutation p-values, and Cohen's dz are reported.",
        "- Benjamini-Hochberg adjustment is applied across all 12 reported family entries.",
        "- No claim of statistical significance is made from a single-seed or post hoc observation.",
        "",
        "## Results",
        "",
        _markdown_table(result),
        "",
        "## Limitations",
        "",
        "- n=4 seeds provides low power and only 16 possible sign assignments.",
        "- Only MNIST, full participation, 3 rounds, sign-flip representative data, and 4 historical seeds are analyzed.",
        "- The exact permutation p-values and confidence intervals are exploratory.",
        "- No multiple-comparison-adjusted confirmatory claim is supported.",
    ]
    OUT_MD.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()

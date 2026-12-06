"""Statistical analysis and figures for protocol v2.0 (see EXPERIMENTAL_PROTOCOL.md §10).

Reads only saved run artifacts; never fills in missing values. Usage:

    python scripts/analyze_protocol_v2.py [--root PATH]

``--root`` is the directory holding ``results_v2*`` (default: project root).
Outputs go to ``reports/protocol_v2/`` (CSV/JSON) and ``reports/figures/protocol_v2/``.
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

PROJECT = Path(__file__).resolve().parents[1]
OUT = PROJECT / "reports" / "protocol_v2"
FIG = PROJECT / "reports" / "figures" / "protocol_v2"

AGGREGATORS = ["fedavg", "krum", "multi_krum"]
AGG_LABEL = {"fedavg": "FedAvg", "krum": "Krum", "multi_krum": "Multi-Krum"}
ATTACKS = ["none", "scale", "sign_flip", "label_flip"]
ATTACK_LABEL = {"none": "Clean", "scale": "Scaling (×10)", "sign_flip": "Sign-flip",
                "label_flip": "Label-flip (1→7)"}
# Validated reference palette, slots 1-3 (dataviz skill; all-pairs PASS light & dark).
COLORS = {"fedavg": "#257de0", "krum": "#f47230", "multi_krum": "#00b894"}
MARKERS = {"fedavg": "o", "krum": "s", "multi_krum": "^"}
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"
BOOT_RESAMPLES = 10_000


# ---------------------------------------------------------------- loading
def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _experiment(run_name: str, root_label: str, summary: dict) -> str:
    if root_label == "results_v2_repro":
        return "repro"
    if root_label == "results_v2_pairs":
        return "E6_pairs"
    if root_label == "results_v2_sensitivity":
        return "E7b_m" if "_m2_" in run_name or "_m4_" in run_name else "E7a_fraction"
    return "E5_noniid" if summary.get("partition") == "dirichlet" else "E1-4_iid"


def load_runs(root: Path) -> tuple[pd.DataFrame, pd.DataFrame, list[dict]]:
    finals, rounds, diagnostics = [], [], []
    for root_label in ("results_v2", "results_v2_pairs", "results_v2_sensitivity", "results_v2_repro"):
        base = root / root_label
        if not base.is_dir():
            continue
        for run_dir in sorted(p for p in base.iterdir() if p.is_dir() and p.name != "manifests"):
            status_path = run_dir / "run_status.json"
            status = _read_json(status_path).get("status") if status_path.exists() else "missing"
            if status != "completed":
                finals.append({"run": run_dir.name, "root": root_label, "status": status})
                continue
            summary = _read_json(run_dir / "summary.json")
            config = _read_json(run_dir / "config.json")
            metrics = pd.read_csv(run_dir / "metrics.csv")
            diag = [json.loads(line) for line in
                    (run_dir / "round_diagnostics.jsonl").read_text(encoding="utf-8").splitlines()]
            experiment = _experiment(run_dir.name, root_label, summary)
            attack = config["attack"]["type"]
            key = {
                "run": run_dir.name, "root": root_label, "experiment": experiment,
                "status": status, "partition": summary["partition"],
                "aggregator": summary["aggregator"], "attack": attack, "seed": summary["seed"],
                "malicious_fraction": config["attack"]["malicious_fraction"],
                "f_assumed": config["federation"].get("f_assumed"),
                "m": config["federation"].get("m"),
                "condition": summary.get("counterfactual_condition"),
                "pair_id": summary.get("pair_id"),
            }
            last = metrics.iloc[-1]
            mal_sel = [r["malicious_selected"] for r in diag if r.get("selected_clients") is not None]
            sel_total = [len(r["selected_clients"]) for r in diag if r.get("selected_clients") is not None]
            finals.append({
                **key,
                "rounds": int(last["round"]),
                "accuracy": last["accuracy"], "macro_f1": last["macro_f1"],
                "test_loss": last["test_loss"], "val_accuracy": last["val_accuracy"],
                "val_macro_f1": last["val_macro_f1"], "val_loss": last["val_loss"],
                "train_loss": last["train_loss"], "train_loss_honest": last["train_loss_honest"],
                "targeted_flip_rate": last["targeted_flip_rate"],
                "source_class_recall": last["source_class_recall"],
                "malicious_selection_share": (
                    sum(len(x) for x in mal_sel) / sum(sel_total) if sel_total else np.nan),
                "rounds_with_malicious_selected": (
                    sum(1 for x in mal_sel if x) if sel_total else np.nan),
                "runtime_seconds": summary["runtime_seconds"],
                "config_sha256": summary["config_sha256"],
                "source_sha256": summary["source_sha256"],
                "source_revision_sha256": summary["source_revision_sha256"],
                "dataset_manifest_sha256": summary["dataset_manifest_sha256"],
                "dataset_split_sha256": summary["dataset_split_sha256"],
                "validation_indices_sha256": (summary["dataset_split"].get("validation_holdout")
                                              or {}).get("validation_indices_sha256"),
                "device": summary["device"], "cuda_device": summary.get("cuda_device"),
                "final_global_sha256": diag[-1]["global_state_after_sha256"],
            })
            for _, row in metrics.iterrows():
                rounds.append({**key, **{k: row[k] for k in metrics.columns if k in (
                    "round", "accuracy", "macro_f1", "test_loss", "val_accuracy", "val_macro_f1",
                    "val_loss", "train_loss", "train_loss_honest", "num_malicious_selected",
                    "num_selected", "targeted_flip_rate", "source_class_recall")}})
            for record in diag:
                diagnostics.append({**key, **record})
    return pd.DataFrame(finals), pd.DataFrame(rounds), diagnostics


# ---------------------------------------------------------------- statistics
def t_interval(values: np.ndarray) -> tuple[float, float]:
    n = len(values)
    if n < 2:
        return (np.nan, np.nan)
    half = stats.t.ppf(0.975, n - 1) * values.std(ddof=1) / math.sqrt(n)
    return (values.mean() - half, values.mean() + half)


def exact_sign_flip_p(diffs: np.ndarray) -> float:
    """Exact two-sided paired permutation p-value for the mean difference."""
    n = len(diffs)
    observed = abs(diffs.mean())
    count = 0
    for signs in itertools.product((1.0, -1.0), repeat=n):
        if abs((diffs * np.asarray(signs)).mean()) >= observed - 1e-12:
            count += 1
    return count / 2 ** n


def bootstrap_ci(diffs: np.ndarray, seed: int = 0) -> tuple[float, float]:
    rng = np.random.default_rng(seed)
    samples = rng.choice(diffs, size=(BOOT_RESAMPLES, len(diffs)), replace=True).mean(axis=1)
    return (float(np.percentile(samples, 2.5)), float(np.percentile(samples, 97.5)))


def holm(pvalues: list[float]) -> list[float]:
    order = np.argsort(pvalues)
    m = len(pvalues)
    adjusted = np.empty(m)
    running = 0.0
    for rank, index in enumerate(order):
        running = max(running, (m - rank) * pvalues[index])
        adjusted[index] = min(1.0, running)
    return adjusted.tolist()


def describe(df: pd.DataFrame, by: list[str], metrics: list[str]) -> pd.DataFrame:
    rows = []
    for key, group in df.groupby(by, dropna=False):
        key = key if isinstance(key, tuple) else (key,)
        row = dict(zip(by, key))
        row["n_seeds"] = group["seed"].nunique()
        for metric in metrics:
            values = group[metric].dropna().to_numpy(dtype=float)
            if len(values) == 0:
                continue
            low, high = t_interval(values)
            row.update({
                f"{metric}_mean": values.mean(),
                f"{metric}_sd": values.std(ddof=1) if len(values) > 1 else np.nan,
                f"{metric}_median": np.median(values),
                f"{metric}_min": values.min(), f"{metric}_max": values.max(),
                f"{metric}_ci95_low": low, f"{metric}_ci95_high": high,
            })
        rows.append(row)
    return pd.DataFrame(rows)


def paired(df: pd.DataFrame, a_filter: dict, b_filter: dict, metric: str) -> dict:
    def pick(filters):
        if df.empty:
            return pd.Series(dtype=float)
        sub = df
        for k, v in filters.items():
            sub = sub[sub[k] == v]
        return sub.set_index("seed")[metric]

    a, b = pick(a_filter), pick(b_filter)
    seeds = sorted(set(a.index) & set(b.index))
    diffs = (a.loc[seeds] - b.loc[seeds]).to_numpy(dtype=float) * 100.0  # percentage points
    result = {"n": len(seeds), "seeds": " ".join(str(int(seed)) for seed in seeds)}
    if len(seeds) < 2:
        return result
    sd = diffs.std(ddof=1)
    t_low, t_high = t_interval(diffs)
    boot_low, boot_high = bootstrap_ci(diffs)
    result.update({
        "mean_diff_pp": diffs.mean(), "sd_diff_pp": sd, "median_diff_pp": float(np.median(diffs)),
        "boot_ci95_low_pp": boot_low, "boot_ci95_high_pp": boot_high,
        "t_ci95_low_pp": t_low, "t_ci95_high_pp": t_high,
        "cohens_dz": diffs.mean() / sd if sd > 0 else np.nan,
        "n_positive": int((diffs > 0).sum()), "n_zero": int((diffs == 0).sum()),
        "p_exact_permutation": exact_sign_flip_p(diffs),
    })
    return result


def confirmatory(iid: pd.DataFrame) -> pd.DataFrame:
    contrasts = [("krum", "fedavg"), ("multi_krum", "fedavg"), ("multi_krum", "krum")]
    rows = []
    for attack in ["scale", "sign_flip", "label_flip", "none"]:
        for a, b in contrasts:
            res = paired(iid, {"aggregator": a, "attack": attack},
                         {"aggregator": b, "attack": attack}, "accuracy")
            rows.append({"attack": attack, "contrast": f"{AGG_LABEL[a]} − {AGG_LABEL[b]}", **res})
    table = pd.DataFrame(rows)
    if "p_exact_permutation" not in table:
        table["p_exact_permutation"] = np.nan
    table["p_holm"] = np.nan
    valid = table["p_exact_permutation"].notna()
    if valid.any():
        table.loc[valid, "p_holm"] = holm(table.loc[valid, "p_exact_permutation"].tolist())
    table["significant_holm_0.05"] = table["p_holm"] < 0.05
    return table


def attack_impact(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (experiment, partition, agg), group in df.groupby(["experiment", "partition", "aggregator"]):
        clean = group[group["attack"] == "none"].set_index("seed")
        for attack in ["scale", "sign_flip", "label_flip"]:
            attacked = group[group["attack"] == attack].set_index("seed")
            seeds = sorted(set(clean.index) & set(attacked.index))
            if len(seeds) < 2:
                continue
            for metric in ("accuracy", "macro_f1"):
                diffs = (clean.loc[seeds, metric] - attacked.loc[seeds, metric]).to_numpy(float) * 100
                low, high = t_interval(diffs)
                rows.append({"experiment": experiment, "partition": partition, "aggregator": agg,
                             "attack": attack, "metric": metric, "n": len(seeds),
                             "impact_mean_pp": diffs.mean(), "impact_sd_pp": diffs.std(ddof=1),
                             "impact_ci95_low_pp": low, "impact_ci95_high_pp": high,
                             "p_exact_permutation": exact_sign_flip_p(diffs)})
    return pd.DataFrame(rows)


def selection_tables(diagnostics: list[dict]) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows = []
    for record in diagnostics:
        if record.get("selected_clients") is None:
            continue
        malicious = set(record["malicious_participants"])
        scores = record.get("krum_scores") or {}
        honest_scores = [v for k, v in scores.items() if int(k) not in malicious]
        mal_scores = [v for k, v in scores.items() if int(k) in malicious]
        rows.append({
            "run": record["run"], "experiment": record["experiment"],
            "partition": record["partition"], "aggregator": record["aggregator"],
            "attack": record["attack"], "seed": record["seed"], "round": record["round"],
            "malicious_fraction": record["malicious_fraction"], "m": record["m"],
            "selected_clients": json.dumps(record["selected_clients"]),
            "n_selected": len(record["selected_clients"]),
            "n_malicious_selected": len(record["malicious_selected"]),
            "malicious_clients": json.dumps(sorted(malicious)),
            "min_malicious_score": min(mal_scores) if mal_scores else np.nan,
            "max_honest_score": max(honest_scores) if honest_scores else np.nan,
            "median_honest_score": float(np.median(honest_scores)) if honest_scores else np.nan,
            "malicious_score_rank_min": (
                sorted(scores.values()).index(min(mal_scores)) + 1 if mal_scores else np.nan),
            "mean_malicious_submitted_l2": (np.mean([record["submitted_update_l2"][str(c)]
                                                     for c in malicious]) if malicious else np.nan),
            "mean_honest_submitted_l2": np.mean([v for k, v in record["submitted_update_l2"].items()
                                                 if int(k) not in malicious]),
            "global_update_l2": record["global_update_l2"],
        })
    per_round = pd.DataFrame(rows)
    if per_round.empty:
        return per_round, per_round
    summary = (per_round.groupby(["experiment", "partition", "aggregator", "attack",
                                  "malicious_fraction", "m"], dropna=False)
               .agg(runs=("run", "nunique"), rounds=("round", "count"),
                    selections=("n_selected", "sum"),
                    malicious_selections=("n_malicious_selected", "sum"),
                    rounds_with_malicious_selected=("n_malicious_selected", lambda s: int((s > 0).sum())),
                    mean_malicious_submitted_l2=("mean_malicious_submitted_l2", "mean"),
                    mean_honest_submitted_l2=("mean_honest_submitted_l2", "mean"))
               .reset_index())
    summary["malicious_selection_share"] = summary["malicious_selections"] / summary["selections"]
    return per_round, summary


def identical_selection_check(per_round: pd.DataFrame, finals: pd.DataFrame) -> pd.DataFrame:
    """Do Krum/MK runs select the same clients and end in the same model across attacks?"""
    rows = []
    iid = finals[(finals["experiment"] == "E1-4_iid")]
    for (agg, seed), group in iid[iid["aggregator"].isin(["krum", "multi_krum"])].groupby(
            ["aggregator", "seed"]):
        by_attack = group.set_index("attack")
        sel = per_round[(per_round["experiment"] == "E1-4_iid") & (per_round["aggregator"] == agg)
                        & (per_round["seed"] == seed)]
        selections = {a: tuple(sel[sel["attack"] == a].sort_values("round")["selected_clients"])
                      for a in ATTACKS}
        for a, b in itertools.combinations([x for x in ATTACKS if x in by_attack.index], 2):
            rows.append({
                "aggregator": agg, "seed": seed, "condition_a": a, "condition_b": b,
                "same_selected_clients_every_round": selections.get(a) == selections.get(b),
                "same_final_model_hash": by_attack.loc[a, "final_global_sha256"]
                == by_attack.loc[b, "final_global_sha256"],
                "accuracy_a": by_attack.loc[a, "accuracy"],
                "accuracy_b": by_attack.loc[b, "accuracy"],
            })
    return pd.DataFrame(rows)


def pair_tables(root: Path, diagnostics: list[dict]) -> pd.DataFrame:
    """One-step influence of the attack in C1/C2 pairs (hash-based; see protocol §8)."""
    rows = []
    manifests = root / "results_v2_pairs" / "manifests"
    if not manifests.is_dir():
        return pd.DataFrame()
    for path in sorted(manifests.glob("*.json")):
        report = _read_json(path)
        status = report.get("pair_status")
        row = {"pair_id": report.get("pair_id"), "pair_status": status,
               "artifact_validation_valid": (report.get("artifact_validation", {})
                                             .get("validation", {}).get("valid"))}
        c2_dir = report.get("execution", {}).get("C2", {}).get("run_dir")
        if status == "completed" and c2_dir:
            name = Path(c2_dir).name
            records = [json.loads(line) for line in
                       (root / "results_v2_pairs" / name / "counterfactual.jsonl")
                       .read_text(encoding="utf-8").splitlines()]
            states = [r for r in records if r["record_type"] == "round_state"]
            replays = [r for r in records if r["record_type"] == "shadow_replay"]
            changed = [r["shadow_aggregate_sha256"] != r["global_state_after_sha256"] for r in states]
            actual_sel = {d["round"]: d["selected_clients"] for d in diagnostics
                          if d["run"] == name}
            shadow_sel = {}
            for r in replays:
                meta = r.get("shadow_aggregator_metadata", {})
                if "chosen_client_ids" in meta:
                    shadow_sel[r["round_index"]] = meta["chosen_client_ids"]
            selection_changed = [sorted(actual_sel.get(k) or []) != sorted(v)
                                 for k, v in shadow_sel.items()]
            agg = report["configurations"]["C1"]["run_name"].split("_pair_")[1]
            row.update({
                "aggregator": next(a for a in ("multi_krum", "krum", "fedavg") if agg.startswith(a)),
                "attack": next(full for short, full in (("scale", "scale"), ("signflip", "sign_flip"),
                                                         ("labelflip", "label_flip")) if short in name),
                "seed": states[0]["seed"], "rounds": len(states),
                "rounds_attack_changed_aggregate": sum(changed),
                "share_rounds_attack_changed_aggregate": sum(changed) / len(states),
                "rounds_selection_differs_from_shadow": (sum(selection_changed)
                                                         if shadow_sel else np.nan),
                "c1_c2_trajectories_identical": report["artifact_validation"]["validation"]["valid"],
            })
        rows.append(row)
    return pd.DataFrame(rows)


def repro_table(finals: pd.DataFrame, rounds_root: Path) -> pd.DataFrame:
    rows = []
    for _, run in finals[finals["experiment"] == "repro"].iterrows():
        original = finals[(finals["run"] == run["run"]) & (finals["root"] == "results_v2")]
        if original.empty:
            rows.append({"run": run["run"], "original_available": False})
            continue
        original = original.iloc[0]

        def hashes(root_label, name=run["run"]):
            path = rounds_root / root_label / name / "round_diagnostics.jsonl"
            return [json.loads(l)["global_state_after_sha256"]
                    for l in path.read_text(encoding="utf-8").splitlines()]

        def metrics_hash(root_label, name=run["run"]):
            frame = pd.read_csv(rounds_root / root_label / name / "metrics.csv")
            frame = frame.drop(columns=["round_seconds"])
            return hashlib.sha256(frame.to_csv(index=False).encode()).hexdigest()

        rows.append({
            "run": run["run"], "original_available": True,
            "all_round_hashes_identical": hashes("results_v2") == hashes("results_v2_repro"),
            "metrics_identical_excluding_timing": metrics_hash("results_v2") == metrics_hash(
                "results_v2_repro"),
            "accuracy_original": original["accuracy"], "accuracy_repeat": run["accuracy"],
            "abs_accuracy_difference": abs(original["accuracy"] - run["accuracy"]),
        })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- figures
def _style():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({
        "font.size": 9, "axes.edgecolor": GRID, "axes.labelcolor": TEXT2, "xtick.color": TEXT2,
        "ytick.color": TEXT2, "axes.titlecolor": TEXT, "axes.titlesize": 10,
        "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6, "axes.axisbelow": True,
        "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False,
        "figure.dpi": 150, "savefig.bbox": "tight", "lines.linewidth": 2,
    })
    return plt


def _save(fig, name: str, manifest: list):
    FIG.mkdir(parents=True, exist_ok=True)
    for ext in ("png", "pdf"):
        path = FIG / f"{name}.{ext}"
        fig.savefig(path, metadata={"CreationDate": None} if ext == "pdf" else None)
        manifest.append({"figure": path.relative_to(PROJECT).as_posix(),
                         "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})


def fig_grouped_metric(plt, df, metric, ylabel, name, title, manifest, scale=100.0):
    attacks = [a for a in ATTACKS if a in set(df["attack"])]
    fig, ax = plt.subplots(figsize=(7.2, 3.4))
    width = 0.26
    for i, agg in enumerate(AGGREGATORS):
        sub = df[df["aggregator"] == agg]
        for j, attack in enumerate(attacks):
            values = sub[sub["attack"] == attack][metric].dropna().to_numpy(float) * scale
            if len(values) == 0:
                continue
            x = j + (i - 1) * width
            low, high = t_interval(values)
            ax.bar(x, values.mean(), width - 0.03, color=COLORS[agg], zorder=2,
                   label=AGG_LABEL[agg] if j == 0 else None)
            ax.scatter(np.full(len(values), x), values, s=8, color=TEXT, alpha=0.55, zorder=3,
                       linewidths=0)
            if not np.isnan(low):
                ax.errorbar(x, values.mean(), yerr=[[values.mean() - low], [high - values.mean()]],
                            color=TEXT, capsize=2, linewidth=1, zorder=4)
            ax.text(x, values.max() + 0.6, f"{values.mean():.1f}", ha="center", fontsize=6.5,
                    color=TEXT2)
    ax.set_xticks(range(len(attacks)), [ATTACK_LABEL[a] for a in attacks])
    ax.set_ylabel(ylabel)
    lows = df[metric].dropna().to_numpy(float) * scale
    ax.set_ylim(max(0, np.floor(lows.min() / 5) * 5 - 5), min(100, lows.max() + 4))
    ax.set_title(title, loc="left", pad=8)
    ax.legend(ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.1), fontsize=8)
    _save(fig, name, manifest)
    plt.close(fig)


def fig_curves(plt, rounds, metric, ylabel, name, title, manifest, scale=1.0):
    attacks = [a for a in ATTACKS if a in set(rounds["attack"])]
    fig, axes = plt.subplots(1, len(attacks), figsize=(9.6, 2.8), sharey=True)
    axes = np.atleast_1d(axes)
    for ax, attack in zip(axes, attacks):
        for agg in AGGREGATORS:
            sub = rounds[(rounds["aggregator"] == agg) & (rounds["attack"] == attack)]
            if sub.empty:
                continue
            curve = sub.groupby("round")[metric].agg(["mean", "std"]) * scale
            ax.plot(curve.index, curve["mean"], color=COLORS[agg], marker=MARKERS[agg],
                    markersize=4, label=AGG_LABEL[agg])
            ax.fill_between(curve.index, curve["mean"] - curve["std"], curve["mean"] + curve["std"],
                            color=COLORS[agg], alpha=0.12, linewidth=0)
        ax.set_title(ATTACK_LABEL[attack], loc="left")
        ax.set_xlabel("Global round")
    axes[0].set_ylabel(ylabel)
    if metric == "train_loss":
        for ax in axes:
            ax.set_yscale("log")
    axes[0].legend(fontsize=7)
    fig.suptitle(title, x=0.01, ha="left", fontsize=10, color=TEXT)
    fig.tight_layout()
    _save(fig, name, manifest)
    plt.close(fig)


def fig_impact(plt, impact, name, manifest):
    sub = impact[(impact["experiment"] == "E1-4_iid") & (impact["metric"] == "accuracy")]
    if sub.empty:
        return
    attacks = ["scale", "sign_flip", "label_flip"]
    fig, ax = plt.subplots(figsize=(6.4, 3.0))
    width = 0.26
    for i, agg in enumerate(AGGREGATORS):
        for j, attack in enumerate(attacks):
            row = sub[(sub["aggregator"] == agg) & (sub["attack"] == attack)]
            if row.empty:
                continue
            row = row.iloc[0]
            x = j + (i - 1) * width
            ax.bar(x, row["impact_mean_pp"], width - 0.03, color=COLORS[agg], zorder=2,
                   label=AGG_LABEL[agg] if j == 0 else None)
            ax.errorbar(x, row["impact_mean_pp"],
                        yerr=[[row["impact_mean_pp"] - row["impact_ci95_low_pp"]],
                              [row["impact_ci95_high_pp"] - row["impact_mean_pp"]]],
                        color=TEXT, capsize=2, linewidth=1, zorder=3)
            ax.text(x, max(row["impact_mean_pp"], 0) + 0.8, f"{row['impact_mean_pp']:.1f}",
                    ha="center", fontsize=6.5, color=TEXT2)
    ax.axhline(0, color=TEXT2, linewidth=0.8)
    ax.set_xticks(range(3), [ATTACK_LABEL[a] for a in attacks])
    ax.set_ylabel("Accuracy drop vs clean (pp)")
    ax.set_title("Attack impact: clean − attacked final test accuracy (IID, paired by seed)",
                 loc="left", pad=8)
    ax.legend(ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.1), fontsize=8)
    _save(fig, name, manifest)
    plt.close(fig)


def fig_iid_vs_noniid(plt, finals, name, manifest):
    sub = finals[finals["experiment"].isin(["E1-4_iid", "E5_noniid"])]
    sub = sub[sub["seed"].isin(sub[sub["experiment"] == "E5_noniid"]["seed"].unique())]
    if sub[sub["experiment"] == "E5_noniid"].empty:
        return
    fig, axes = plt.subplots(1, 4, figsize=(9.6, 2.8), sharey=True)
    for ax, attack in zip(axes, ATTACKS):
        for i, agg in enumerate(AGGREGATORS):
            for k, (exp, label) in enumerate((("E1-4_iid", "IID"), ("E5_noniid", "Dir(0.5)"))):
                values = sub[(sub["experiment"] == exp) & (sub["aggregator"] == agg)
                             & (sub["attack"] == attack)]["accuracy"].to_numpy(float) * 100
                if len(values) == 0:
                    continue
                x = i + (k - 0.5) * 0.36
                ax.bar(x, values.mean(), 0.33, color=COLORS[agg], alpha=1.0 if k == 0 else 0.45,
                       hatch=None if k == 0 else "//", edgecolor="white", linewidth=0, zorder=2)
                ax.scatter(np.full(len(values), x), values, s=6, color=TEXT, alpha=0.5, zorder=3,
                           linewidths=0)
        ax.set_xticks(range(3), [AGG_LABEL[a] for a in AGGREGATORS], fontsize=7)
        ax.set_title(ATTACK_LABEL[attack], loc="left")
    axes[0].set_ylabel("Final test accuracy (%)")
    vals = sub["accuracy"].to_numpy(float) * 100
    axes[0].set_ylim(max(0, np.floor(vals.min() / 10) * 10 - 5), 100)
    from matplotlib.patches import Patch

    axes[-1].legend(handles=[Patch(color=TEXT2, label="IID (solid)"),
                             Patch(facecolor=TEXT2, alpha=0.45, hatch="//", label="Dirichlet α=0.5")],
                    fontsize=7, loc="lower right")
    fig.suptitle("Data heterogeneity: IID vs Dirichlet(0.5), same seeds (43–47)", x=0.01,
                 ha="left", fontsize=10, color=TEXT)
    fig.tight_layout()
    _save(fig, name, manifest)
    plt.close(fig)


def fig_selection(plt, per_round, name, manifest):
    sub = per_round[per_round["experiment"] == "E1-4_iid"]
    if sub.empty:
        return
    fig, axes = plt.subplots(1, 2, figsize=(8.4, 2.9), sharey=True)
    for ax, agg in zip(axes, ["krum", "multi_krum"]):
        for attack, style in (("scale", "-"), ("sign_flip", "--"), ("label_flip", ":")):
            data = sub[(sub["aggregator"] == agg) & (sub["attack"] == attack)]
            if data.empty:
                continue
            share = data.groupby("round").apply(
                lambda g: g["n_malicious_selected"].sum() / g["n_selected"].sum(),
                include_groups=False)
            kept, total = int(data["n_malicious_selected"].sum()), int(data["n_selected"].sum())
            ax.plot(share.index, share.values * 100, linestyle=style, color=COLORS[agg],
                    marker=MARKERS[agg], markersize=4,
                    label=f"{ATTACK_LABEL[attack]}: {kept}/{total} malicious")
        ax.axhline(20, color=TEXT2, linewidth=0.8, linestyle="-.")
        ax.text(1, 21, "malicious share of clients (20%)", fontsize=6.5, color=TEXT2)
        ax.set_title(f"{AGG_LABEL[agg]}: selections that were malicious", loc="left")
        ax.set_xlabel("Global round")
        ax.legend(fontsize=7)
    axes[0].set_ylabel("Malicious share of selected updates (%)")
    axes[0].set_ylim(-2, 60)
    fig.tight_layout()
    _save(fig, name, manifest)
    plt.close(fig)


def fig_influence(plt, finals, per_round, name, manifest):
    iid = finals[finals["experiment"] == "E1-4_iid"]
    fig, axes = plt.subplots(1, 2, figsize=(8.4, 2.9))
    ax = axes[0]
    for i, agg in enumerate(AGGREGATORS):
        for j, attack in enumerate(["none", "label_flip"]):
            values = iid[(iid["aggregator"] == agg) & (iid["attack"] == attack)][
                "targeted_flip_rate"].to_numpy(float) * 100
            if len(values) == 0:
                continue
            x = j + (i - 1) * 0.26
            ax.bar(x, values.mean(), 0.23, color=COLORS[agg], zorder=2,
                   label=AGG_LABEL[agg] if j == 0 else None)
            ax.scatter(np.full(len(values), x), values, s=7, color=TEXT, alpha=0.55, zorder=3,
                       linewidths=0)
            ax.text(x, values.max() + 0.05, f"{values.mean():.2f}", ha="center", fontsize=6.5,
                    color=TEXT2)
    ax.set_xticks([0, 1], ["Clean", "Label-flip (1→7)"])
    ax.set_ylabel("True-1 test images predicted 7 (%)")
    ax.set_title("Targeted effect of label flipping", loc="left")
    ax.legend(fontsize=7, loc="upper left")
    ax = axes[1]
    sub = per_round[(per_round["experiment"] == "E1-4_iid")
                    & (per_round["attack"].isin(["scale", "sign_flip", "label_flip"]))]
    for agg in ["krum", "multi_krum"]:
        for attack, offset in (("scale", -0.25), ("sign_flip", 0.0), ("label_flip", 0.25)):
            data = sub[(sub["aggregator"] == agg) & (sub["attack"] == attack)]
            if data.empty:
                continue
            ratio = (data["min_malicious_score"] / data["median_honest_score"]).to_numpy(float)
            x = (0 if agg == "krum" else 1) + offset
            ax.scatter(np.full(len(ratio), x), ratio, s=8, color=COLORS[agg], alpha=0.6,
                       marker=MARKERS[agg], linewidths=0)
            ax.text(x, np.nanmax(ratio) * 1.3, {"scale": "S", "sign_flip": "F",
                                                 "label_flip": "L"}[attack],
                    ha="center", fontsize=7, color=TEXT2)
    ax.axhline(1, color=TEXT2, linewidth=0.8)
    ax.set_yscale("log")
    ax.set_xticks([0, 1], ["Krum", "Multi-Krum"])
    ax.set_ylabel("Best malicious score / median honest score")
    ax.set_title("Krum score separation (S scale, F sign-flip, L label-flip)", loc="left",
                 fontsize=9)
    fig.tight_layout()
    _save(fig, name, manifest)
    plt.close(fig)


def fig_sensitivity(plt, finals, name, manifest):
    sens = finals[finals["experiment"] == "E7a_fraction"]
    main = finals[(finals["experiment"] == "E1-4_iid") & finals["seed"].isin([43, 44, 45])]
    if sens.empty:
        return
    combined = pd.concat([sens, main[main["attack"] != "none"]])
    fig, axes = plt.subplots(1, 3, figsize=(9.6, 2.8), sharey=True)
    for ax, attack in zip(axes, ["scale", "sign_flip", "label_flip"]):
        for agg in AGGREGATORS:
            data = combined[(combined["aggregator"] == agg) & (combined["attack"] == attack)]
            curve = data.groupby("malicious_fraction")["accuracy"].agg(["mean", "min", "max"]) * 100
            if curve.empty:
                continue
            ax.plot(curve.index * 100, curve["mean"], color=COLORS[agg], marker=MARKERS[agg],
                    markersize=5, label=AGG_LABEL[agg])
            ax.fill_between(curve.index * 100, curve["min"], curve["max"], color=COLORS[agg],
                            alpha=0.12, linewidth=0)
        ax.set_title(ATTACK_LABEL[attack], loc="left")
        ax.set_xlabel("Malicious clients (%)  [f_assumed = actual]")
        ax.set_xticks([10, 20, 30])
    axes[0].set_ylabel("Final test accuracy (%)")
    axes[0].legend(fontsize=7)
    fig.suptitle("Sensitivity to the malicious fraction (seeds 43–45; band = min–max)", x=0.01,
                 ha="left", fontsize=10, color=TEXT)
    fig.tight_layout()
    _save(fig, name, manifest)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=str(PROJECT))
    args = parser.parse_args()
    root = Path(args.root)
    OUT.mkdir(parents=True, exist_ok=True)
    finals, rounds, diagnostics = load_runs(root)
    if finals.empty:
        raise SystemExit("No protocol-v2 runs found")
    completed = finals[finals["status"] == "completed"].copy()
    completed["seed"] = completed["seed"].astype(int)
    incomplete = finals[finals["status"] != "completed"]
    completed.to_csv(OUT / "runs_final.csv", index=False)
    incomplete.to_csv(OUT / "runs_not_completed.csv", index=False)
    rounds.to_csv(OUT / "rounds_long.csv", index=False)

    metrics = ["accuracy", "macro_f1", "test_loss", "val_accuracy", "val_macro_f1", "val_loss",
               "train_loss", "targeted_flip_rate", "source_class_recall",
               "malicious_selection_share", "runtime_seconds"]
    primary = completed[completed["root"] != "results_v2_repro"]
    cells = describe(primary, ["experiment", "partition", "aggregator", "attack",
                               "malicious_fraction", "m"], metrics)
    cells.to_csv(OUT / "cell_summary.csv", index=False)
    iid = primary[primary["experiment"] == "E1-4_iid"]
    confirm = confirmatory(iid)
    confirm.to_csv(OUT / "confirmatory_tests.csv", index=False)
    noniid = primary[primary["experiment"] == "E5_noniid"]
    explore = confirmatory(noniid).drop(columns=["p_holm", "significant_holm_0.05"]) if not \
        noniid.empty else pd.DataFrame()
    explore.to_csv(OUT / "exploratory_noniid_tests.csv", index=False)
    impact = attack_impact(primary[primary["experiment"].isin(["E1-4_iid", "E5_noniid"])])
    impact.to_csv(OUT / "attack_impact.csv", index=False)
    per_round, selection = selection_tables([d for d in diagnostics
                                             if d["root"] != "results_v2_repro"])
    per_round.to_csv(OUT / "selection_per_round.csv", index=False)
    selection.to_csv(OUT / "selection_summary.csv", index=False)
    identical = identical_selection_check(per_round, primary) if not per_round.empty else pd.DataFrame()
    identical.to_csv(OUT / "krum_identical_selection_check.csv", index=False)
    pairs = pair_tables(root, diagnostics)
    pairs.to_csv(OUT / "pairs_summary.csv", index=False)
    repro = repro_table(completed, root)
    repro.to_csv(OUT / "reproducibility_check.csv", index=False)

    plt = _style()
    FIG.mkdir(parents=True, exist_ok=True)
    manifest: list[dict] = []
    if not iid.empty:
        fig_grouped_metric(plt, iid, "accuracy", "Final test accuracy (%)", "fig1_accuracy",
                           "Final test accuracy after 10 rounds (IID; bars = mean, whiskers = 95% t-CI, dots = seeds)",
                           manifest)
        fig_grouped_metric(plt, iid, "macro_f1", "Final test macro-F1 (%)", "fig2_macro_f1",
                           "Final test macro-F1 after 10 rounds (IID)", manifest)
        iid_rounds = rounds[(rounds["partition"] == "iid") & (rounds["root"] == "results_v2")]
        fig_curves(plt, iid_rounds, "train_loss", "Mean client training loss", "fig3_training_loss",
                   "Training loss per round (IID; mean ± SD over seeds, log scale)", manifest)
        fig_impact(plt, impact, "fig4_attack_impact", manifest)
        fig_curves(plt, iid_rounds, "accuracy", "Test accuracy (%)", "fig6_accuracy_curves",
                   "Test accuracy per round across conditions (IID; mean ± SD)", manifest, scale=100)
        fig_curves(plt, iid_rounds, "val_loss", "Validation loss", "fig6b_validation_loss",
                   "Validation loss per round (IID; mean ± SD)", manifest)
    fig_iid_vs_noniid(plt, primary, "fig5_iid_vs_noniid", manifest)
    if not per_round.empty:
        fig_selection(plt, per_round, "fig7_client_selection", manifest)
        fig_influence(plt, primary, per_round, "fig8_malicious_influence", manifest)
    fig_sensitivity(plt, primary, "fig9_sensitivity_fraction", manifest)
    (FIG / "figure_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    overview = {
        "completed_runs": len(completed),
        "not_completed_runs": len(incomplete),
        "runs_by_experiment": completed.groupby("experiment")["run"].count().to_dict(),
        "seeds_by_experiment": {k: sorted(map(int, v)) for k, v in
                                completed.groupby("experiment")["seed"].unique().items()},
        "distinct_source_revisions": sorted(completed["source_revision_sha256"].unique()),
        "distinct_dataset_manifests": sorted(completed["dataset_manifest_sha256"].unique()),
        "distinct_validation_splits": sorted(completed["validation_indices_sha256"].dropna().unique()),
        "devices": sorted(completed["cuda_device"].fillna(completed["device"]).unique()),
        "pairs": pairs["pair_status"].value_counts().to_dict() if not pairs.empty else {},
    }
    (OUT / "analysis_overview.json").write_text(json.dumps(overview, indent=2) + "\n",
                                                encoding="utf-8")
    print(json.dumps(overview, indent=2))


if __name__ == "__main__":
    main()

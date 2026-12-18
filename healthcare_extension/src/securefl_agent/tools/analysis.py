"""Experiment intelligence tools over the release run records (read-only).

Every number returned either comes straight from a project file (with a ``source``
reference ``FILE#Lline``) or is recomputed from such rows with the same statistics
as the original analysis script, and is labelled ``recomputed``.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from pydantic import Field

from .. import stats
from ..data import AGGREGATOR_NAMES, RunRow
from ..errors import DataUnavailable, InvalidRequest
from .base import ToolContext, ToolInput
from .types import (
    EVIDENCE_LEVEL,
    EVIDENCE_LEVEL_SOURCE,
    Aggregator,
    Attack,
    AttackOnly,
    Condition,
    Experiment,
    Metric,
    Partition,
    RunName,
)

ARM_ORDER = {"fedavg": 0, "krum": 1, "multi_krum": 2}
METRIC_COLUMN = {"accuracy": "test_accuracy", "macro_f1": "test_macro_f1"}
RELEASE_TOLERANCE = {"mean_diff_pp": 6e-4, "sd_diff_pp": 6e-5, "cohens_dz": 6e-4,
                     "p_exact_signflip": 6e-7, "p_holm": 6e-7}
ATTACK_EXPLANATIONS = {
    "scale": "Model scaling: a malicious client multiplies its model update by a factor "
             "(scale_factor in the run config) to dominate an averaging aggregator.",
    "sign_flip": "Sign flip: a malicious client reverses the direction of its update "
                 "(multiplies it by -1), pushing the global model away from the honest descent "
                 "direction.",
    "label_flip": "Targeted label flip: a malicious client trains on data whose source-class "
                  "labels are replaced by a target class (flip_source -> flip_target in the "
                  "run config), aiming to make the global model misclassify that class.",
    "none": "Clean run: no client is malicious.",
}
GROUND_TRUTH_LABEL = (
    "EVALUATION-ONLY GROUND TRUTH: attacker identities come from the simulation's run "
    "records for evaluation. The aggregator was never given them; Krum and Multi-Krum "
    "received only the configured f_assumed."
)


def pct(value: float | None) -> float | None:
    return None if value is None else round(value * 100.0, 6)


def rnd(value: float | None, digits: int = 6) -> float | None:
    return None if value is None else round(value, digits)


def round_summary(summary: dict[str, Any]) -> dict[str, Any]:
    """Round descriptive values to 6 decimals; p-values stay exact (k / 2^n)."""
    out = {}
    for key, value in summary.items():
        if isinstance(value, float) and not key.startswith("p_"):
            out[key] = rnd(value)
        elif isinstance(value, list) and value and all(isinstance(v, float) for v in value):
            out[key] = [rnd(v) for v in value]
        else:
            out[key] = value
    return out


def _rows(ctx: ToolContext, experiment: str | None = None) -> list[RunRow]:
    rows = ctx.data.final_results()
    if experiment is not None:
        rows = [r for r in rows if r.experiment == experiment]
        if not rows:
            raise DataUnavailable(f"No release runs for experiment '{experiment}'")
    return rows


def _group_key(row: RunRow) -> tuple:
    return (row.experiment, row.partition, row.attack, row.n_malicious, row.f_assumed,
            row.condition)


def _group_label(key: tuple) -> dict[str, Any]:
    experiment, partition, attack, n_mal, f_assumed, condition = key
    return {"experiment": experiment, "partition": partition, "attack": attack,
            "n_malicious_configured": n_mal, "f_assumed": f_assumed,
            "counterfactual_condition": condition}


def _arm_sort(arm: tuple[str, int | None]) -> tuple:
    return (ARM_ORDER.get(arm[0], 9), arm[1] or 0)


def _arm_label(arm: tuple[str, int | None]) -> str:
    name = AGGREGATOR_NAMES.get(arm[0], arm[0])
    return name if arm[1] is None else f"{name} (m={arm[1]})"


def _by_seed(rows: list[RunRow], column: str) -> dict[int, float]:
    out: dict[int, float] = {}
    for r in rows:
        if r.seed in out:
            raise InvalidRequest(f"Duplicate seed {r.seed} in one cell ({r.ref})")
        out[r.seed] = getattr(r, column)
    return out


def cells(rows: list[RunRow]) -> dict[tuple, dict[tuple, list[RunRow]]]:
    grouped: dict[tuple, dict[tuple, list[RunRow]]] = defaultdict(lambda: defaultdict(list))
    for r in rows:
        grouped[_group_key(r)][r.arm].append(r)
    return grouped


def cell_stats(rows: list[RunRow]) -> dict[str, Any]:
    acc = stats.describe([r.test_accuracy for r in rows])
    f1 = stats.describe([r.test_macro_f1 for r in rows])
    return {
        "n_seeds": acc["n"],
        "seeds": sorted(r.seed for r in rows),
        "accuracy_mean_pct": pct(acc["mean"]), "accuracy_sd_pct": pct(acc["sd"]),
        "accuracy_min_pct": pct(acc["min"]), "accuracy_max_pct": pct(acc["max"]),
        "accuracy_t_ci95_pct": [pct(v) for v in acc["t_ci95"]] if acc["t_ci95"] else None,
        "macro_f1_mean_pct": pct(f1["mean"]), "macro_f1_sd_pct": pct(f1["sd"]),
        "sources": [r.ref for r in rows],
    }


def paired_contrast(a: list[RunRow], b: list[RunRow], column: str) -> dict[str, Any]:
    a_seed, b_seed = _by_seed(a, column), _by_seed(b, column)
    seeds = sorted(set(a_seed) & set(b_seed))
    diffs = [(a_seed[s] - b_seed[s]) * 100.0 for s in seeds]
    summary = stats.paired_summary(diffs) if len(seeds) >= 2 else {"n": len(seeds)}
    summary["seeds"] = seeds
    return summary


# ===================================================================== tool 2
class ExperimentResultsInput(ToolInput):
    experiment: Experiment | None = None
    aggregator: Aggregator | None = None
    attack: Attack | None = None
    partition: Partition | None = None
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1)
    run: RunName | None = None
    include_run_record: bool = Field(
        default=False, description="With 'run': also read that run's summary.json and status")
    limit: int = Field(default=50, ge=1, le=400)


def get_experiment_results(ctx: ToolContext, p: ExperimentResultsInput) -> dict[str, Any]:
    rows = ctx.data.final_results()
    for attr in ("experiment", "aggregator", "attack", "partition", "seed", "run"):
        value = getattr(p, attr)
        if value is not None:
            rows = [r for r in rows if getattr(r, attr) == value]
    if not rows:
        raise DataUnavailable("No release runs match these filters")
    out: dict[str, Any] = {
        "matching_runs": len(rows),
        "returned": min(len(rows), p.limit),
        "runs": [r.public() for r in rows[: p.limit]],
        "metric_units": "fractions in [0, 1] as recorded in FINAL_RESULTS.csv",
    }
    if len(rows) > p.limit:
        ctx.warnings.append(f"{len(rows) - p.limit} more matching runs not returned (limit).")
    if p.include_run_record:
        if p.run is None:
            raise InvalidRequest("include_run_record requires 'run'")
        row = rows[0]
        summary = ctx.data.run_summary(row)
        status = ctx.data.run_status(row)
        out["run_record"] = {
            "status": status.get("status"),
            "finished_at_utc": status.get("finished_at_utc"),
            "dataset": summary.get("dataset"),
            "final_metrics": summary.get("final_metrics"),
            "assumed_byzantine_count_given_to_server": summary.get("assumed_byzantine_count"),
            "source_manifest_verified": summary.get("source_manifest_verified"),
            "config_sha256": summary.get("config_sha256"),
            "sources": [f"{row.run_dir}/summary.json", f"{row.run_dir}/run_status.json"],
        }
        mismatch = _final_metric_mismatch(row, summary)
        if mismatch:
            ctx.warnings.append(mismatch)
    ctx.notes.append("Historical runs in results/ (3 rounds, oracle f) are excluded by design.")
    ctx.notes.append("Attacker identities are not returned here; use "
                     "analyse_malicious_client_impact with evaluation_only_ground_truth=true.")
    return out


def _final_metric_mismatch(row: RunRow, summary: dict[str, Any]) -> str | None:
    final = summary.get("final_metrics") or {}
    test = final.get("test") if isinstance(final.get("test"), dict) else final
    recorded = test.get("accuracy") if isinstance(test, dict) else None
    if isinstance(recorded, (int, float)) and abs(recorded - row.test_accuracy) > 1e-9:
        return (f"INCONSISTENCY: {row.run} summary.json accuracy {recorded} differs from "
                f"FINAL_RESULTS.csv {row.test_accuracy} ({row.ref})")
    return None


# ===================================================================== tool 3
class CompareInput(ToolInput):
    experiment: Experiment = "E1-4_iid"
    attack: Attack | None = None
    metric: Metric = "accuracy"
    n_malicious: int | None = Field(default=None, ge=0, le=100)
    condition: Condition | None = None


def compare_aggregation_algorithms(ctx: ToolContext, p: CompareInput) -> dict[str, Any]:
    rows = _rows(ctx, p.experiment)
    column = METRIC_COLUMN[p.metric]
    groups_out = []
    family: list[dict[str, Any]] = []
    for key, arms in sorted(cells(rows).items(), key=lambda kv: str(kv[0])):
        label = _group_label(key)
        if p.attack is not None and label["attack"] != p.attack:
            continue
        if p.n_malicious is not None and label["n_malicious_configured"] != p.n_malicious:
            continue
        if p.condition is not None and label["counterfactual_condition"] != p.condition:
            continue
        ordered = sorted(arms, key=_arm_sort)
        arm_stats = [{"arm": _arm_label(a), "aggregator": a[0], "multi_krum_m": a[1],
                      **cell_stats(arms[a])} for a in ordered]
        contrasts = []
        for j, a in enumerate(ordered):
            for b in ordered[:j]:
                res = paired_contrast(arms[a], arms[b], column)
                res = round_summary(res)
                entry = {"contrast": f"{_arm_label(a)} − {_arm_label(b)}",
                         "a": a[0], "b": b[0], **res}
                contrasts.append(entry)
                family.append(entry)
        groups_out.append({**label, "arms": arm_stats, "contrasts": contrasts})
    if not groups_out:
        raise DataUnavailable("No cells match these filters")
    out: dict[str, Any] = {
        "experiment": p.experiment,
        "metric": p.metric,
        "evidence_level": EVIDENCE_LEVEL[p.experiment],
        "evidence_level_source": EVIDENCE_LEVEL_SOURCE,
        "method": "recomputed from FINAL_RESULTS.csv: paired by seed, differences in percentage "
                  "points (a − b), sample SD (ddof=1), Cohen's d_z, exact two-sided sign-flip "
                  "permutation p (as scripts/analyze_protocol_v2.py)",
        "groups": groups_out,
    }
    if p.experiment == "E1-4_iid" and p.metric == "accuracy":
        out["release_cross_check"] = _cross_check_confirmatory(ctx, rows, column, p.attack)
        if out["release_cross_check"]["mismatches"]:
            ctx.warnings.append("INCONSISTENCY between recomputed contrasts and "
                                "AGGREGATOR_COMPARISON.csv; see release_cross_check.")
    else:
        ctx.notes.append("p-values for this experiment are exploratory and NOT multiplicity "
                         "adjusted; only E1-4_iid accuracy contrasts are confirmatory.")
    return out


def _cross_check_confirmatory(ctx: ToolContext, rows: list[RunRow], column: str,
                              attack: str | None) -> dict[str, Any]:
    """Recompute the 12 confirmatory contrasts and Holm, compare with the release table."""
    published = ctx.data.aggregator_comparison()
    by_name = {v: k for k, v in AGGREGATOR_NAMES.items()}
    recomputed = []
    for pub in published:
        if pub["experiment"] != "E1-4_iid":
            continue
        left, right = (s.strip() for s in pub["contrast"].split("−"))
        a, b = by_name.get(left), by_name.get(right)
        if a is None or b is None:
            raise InvalidRequest(f"Unrecognised contrast {pub['contrast']!r} ({pub['source']})")
        pick = [r for r in rows if r.attack == pub["attack"] and r.experiment == "E1-4_iid"]
        res = paired_contrast([r for r in pick if r.aggregator == a],
                              [r for r in pick if r.aggregator == b], column)
        recomputed.append((pub, res))
    holm = stats.holm([res["p_exact_signflip"] for _, res in recomputed])
    checks, mismatches = [], []
    for (pub, res), p_holm in zip(recomputed, holm, strict=True):
        if attack is not None and pub["attack"] != attack:
            continue
        values = {"mean_diff_pp": res["mean_diff_pp"], "sd_diff_pp": res["sd_diff_pp"],
                  "cohens_dz": res["cohens_dz"], "p_exact_signflip": res["p_exact_signflip"],
                  "p_holm": p_holm}
        diffs = {}
        for name, value in values.items():
            if value is None or pub[name] is None or abs(value - pub[name]) > RELEASE_TOLERANCE[name]:
                diffs[name] = {"published": pub[name], "recomputed": rnd(value, 7)}
        entry = {"attack": pub["attack"], "contrast": pub["contrast"],
                 "published": {k: pub[k] for k in values} | {
                     "significant_holm_0_05": pub["significant_holm_0_05"]},
                 "recomputed": {k: rnd(v, 7) for k, v in values.items()} | {
                     "significant_holm_0_05": p_holm < 0.05},
                 "n_seeds": res["n"], "matches": not diffs, "source": pub["source"]}
        if pub["n_seeds"] != res["n"]:
            diffs["n_seeds"] = {"published": pub["n_seeds"], "recomputed": res["n"]}
            entry["matches"] = False
        checks.append(entry)
        if diffs:
            mismatches.append({"contrast": pub["contrast"], "attack": pub["attack"],
                               "differences": diffs, "source": pub["source"]})
    return {"family_size_for_holm": len(recomputed), "checks": checks,
            "mismatches": mismatches,
            "tolerance": "published values are rounded; differences within rounding are matches"}


# ===================================================================== tool 4
class ModelMetricsInput(ToolInput):
    run: RunName
    drop_threshold_pp: float = Field(default=1.0, gt=0, le=50)
    compare_to_clean: bool = True


def analyse_model_metrics(ctx: ToolContext, p: ModelMetricsInput) -> dict[str, Any]:
    row = ctx.data.find_run(p.run)
    rounds = ctx.data.run_metrics(row)
    acc = [r["accuracy"] for r in rounds]
    final = rounds[-1]
    best_index = max(range(len(acc)), key=lambda i: acc[i])
    drops = [
        {"round": rounds[i]["round"], "accuracy_change_pp": rnd((acc[i] - acc[i - 1]) * 100),
         "source": rounds[i]["source"]}
        for i in range(1, len(acc)) if (acc[i - 1] - acc[i]) * 100 >= p.drop_threshold_pp
    ]
    # First round from which accuracy stays within +/-1 pp of the final value.
    within_1pp = final["round"]
    for i in range(len(rounds) - 1, -1, -1):
        if abs(final["accuracy"] - acc[i]) * 100 > 1.0:
            break
        within_1pp = rounds[i]["round"]
    tail = acc[-3:]
    tail_slope = (tail[-1] - tail[0]) * 100 / (len(tail) - 1) if len(tail) > 1 else None
    last_change = (acc[-1] - acc[-2]) * 100 if len(acc) > 1 else None
    plateau = (last_change is not None and abs(last_change) < 0.5
               and not any(d["round"] > rounds[-1]["round"] - 3 for d in drops))

    anomalies: list[str] = []
    if final["accuracy"] <= 0.15:
        anomalies.append(f"Final accuracy {pct(final['accuracy'])}% is near chance level "
                         "(10% for 10 MNIST classes): the model did not learn or was disrupted.")
    if (acc[best_index] - final["accuracy"]) * 100 > 5:
        anomalies.append(f"Final accuracy is {(acc[best_index] - final['accuracy']) * 100:.2f} pp "
                         f"below the best round ({rounds[best_index]['round']}): training was "
                         "unstable or disrupted.")
    if (final["accuracy"] - final["macro_f1"]) * 100 > 5:
        anomalies.append("Macro-F1 is more than 5 pp below accuracy: performance is uneven "
                         "across classes.")
    if abs(final["accuracy"] - row.test_accuracy) > 1e-9:
        anomalies.append(f"INCONSISTENCY: last-round accuracy {final['accuracy']} "
                         f"({final['source']}) differs from FINAL_RESULTS.csv "
                         f"{row.test_accuracy} ({row.ref}).")
    if abs(final["macro_f1"] - row.test_macro_f1) > 1e-9:
        anomalies.append(f"INCONSISTENCY: last-round macro-F1 {final['macro_f1']} differs from "
                         f"FINAL_RESULTS.csv {row.test_macro_f1} ({row.ref}).")
    if len(rounds) != row.rounds:
        anomalies.append(f"INCONSISTENCY: metrics.csv has {len(rounds)} rounds; FINAL_RESULTS.csv "
                         f"records {row.rounds}.")
    if final["val_accuracy"] is not None and abs(final["val_accuracy"] - final["accuracy"]) * 100 > 3:
        anomalies.append("Validation and test accuracy differ by more than 3 pp.")

    out: dict[str, Any] = {
        "run": row.public(),
        "rounds": [{k: v for k, v in r.items()} for r in rounds],
        "final": {"round": final["round"], "accuracy_pct": pct(final["accuracy"]),
                  "macro_f1_pct": pct(final["macro_f1"]), "test_loss": final["test_loss"],
                  "source": final["source"]},
        "best": {"round": rounds[best_index]["round"], "accuracy_pct": pct(acc[best_index]),
                 "source": rounds[best_index]["source"]},
        "convergence": {
            "stays_within_1pp_of_final_from_round": within_1pp,
            "last_round_change_pp": rnd(last_change),
            "mean_change_last_3_rounds_pp_per_round": rnd(tail_slope),
            "plateau_heuristic": plateau,
            "definition": "heuristic: plateau = last-round change < 0.5 pp and no drop >= "
                          "threshold in the last 3 rounds; not a formal convergence test",
        },
        "accuracy_drops": drops,
        "macro_f1_minus_accuracy_final_pp": rnd((final["macro_f1"] - final["accuracy"]) * 100),
        "anomalies": anomalies,
        "values_are": "recorded per-round test metrics (metrics.csv); derived values recomputed",
    }
    if p.compare_to_clean and row.attack != "none":
        clean = [r for r in ctx.data.final_results()
                 if r.experiment == row.experiment and r.partition == row.partition
                 and r.arm == row.arm and r.seed == row.seed and r.attack == "none"
                 and r.condition is None]
        if clean:
            c = clean[0]
            out["vs_matched_clean_run"] = {
                "clean_run": c.run,
                "accuracy_degradation_pp": rnd((c.test_accuracy - row.test_accuracy) * 100),
                "macro_f1_degradation_pp": rnd((c.test_macro_f1 - row.test_macro_f1) * 100),
                "sources": [c.ref, row.ref],
                "pairing": "same experiment, partition, aggregator, m and seed; attack none",
            }
        else:
            ctx.notes.append("No matched clean run (same experiment, aggregator and seed) exists "
                             "for this run, so degradation vs clean is not computed.")
    for a in anomalies:
        if a.startswith("INCONSISTENCY"):
            ctx.warnings.append(a)
    return out


# ===================================================================== tool 5
class MaliciousImpactInput(ToolInput):
    experiment: Experiment = "E1-4_iid"
    attack: AttackOnly
    aggregator: Aggregator | None = None
    evaluation_only_ground_truth: bool = Field(
        default=False,
        description="Include who was malicious and whether they were selected. This uses "
                    "simulation ground truth for evaluation only; the server never had it.")
    run: RunName | None = Field(default=None, description="Optional per-round detail for a run")


def analyse_malicious_client_impact(ctx: ToolContext, p: MaliciousImpactInput) -> dict[str, Any]:
    rows = _rows(ctx, p.experiment)
    attacked = [r for r in rows if r.attack == p.attack
                and (p.aggregator is None or r.aggregator == p.aggregator)]
    if not attacked:
        raise DataUnavailable(f"No {p.attack} runs in {p.experiment}")
    clean = [r for r in rows if r.attack == "none" and r.condition is None]

    impact = []
    published = {(a["experiment"], a["attack"], a["aggregator"]): a
                 for a in ctx.data.attack_analysis()}
    grouped: dict[tuple, list[RunRow]] = defaultdict(list)
    for r in attacked:
        grouped[(r.partition, r.arm, r.n_malicious, r.f_assumed, r.condition)].append(r)
    for (partition, arm, n_mal, f_assumed, condition), group in sorted(
            grouped.items(), key=lambda kv: (_arm_sort(kv[0][1]), kv[0][2], str(kv[0][4]))):
        entry: dict[str, Any] = {
            "arm": _arm_label(arm), "aggregator": arm[0], "multi_krum_m": arm[1],
            "partition": partition, "n_malicious_configured": n_mal,
            "f_assumed_given_to_aggregator": f_assumed, "counterfactual_condition": condition,
            "attacked": cell_stats(group),
        }
        if p.attack == "label_flip":
            rates = [r.targeted_flip_rate for r in group if r.targeted_flip_rate is not None]
            if rates:
                entry["targeted_flip_rate_1to7_mean"] = rnd(stats.mean(rates))
        matched_clean = [c for c in clean if c.partition == partition and c.arm == arm]
        if matched_clean and condition is None:
            acc = paired_contrast(matched_clean, group, "test_accuracy")
            f1 = paired_contrast(matched_clean, group, "test_macro_f1")
            entry["degradation_vs_clean_pp"] = {
                "accuracy": round_summary(acc),
                "macro_f1": round_summary(f1),
                "definition": "clean − attacked, paired by seed, percentage points (recomputed)",
            }
            pub = published.get((p.experiment, p.attack, arm[0]))
            if pub and condition is None and n_mal == 2:
                check = {
                    "published_degradation_pp": pub["degradation_vs_own_clean_pp"],
                    "recomputed_degradation_pp": rnd(acc.get("mean_diff_pp"), 4),
                    "published_accuracy_mean_pct": pub["accuracy_mean_pct"],
                    "recomputed_accuracy_mean_pct": rnd(entry["attacked"]["accuracy_mean_pct"], 4),
                    "source": pub["source"],
                }
                ok = (acc.get("mean_diff_pp") is not None
                      and abs(acc["mean_diff_pp"] - pub["degradation_vs_own_clean_pp"]) < 6e-4
                      and abs(entry["attacked"]["accuracy_mean_pct"] - pub["accuracy_mean_pct"]) < 6e-4)
                check["matches"] = ok
                entry["release_cross_check"] = check
                if not ok:
                    ctx.warnings.append(f"INCONSISTENCY with ATTACK_ANALYSIS.csv for {arm[0]} "
                                        f"({pub['source']}).")
        elif condition is not None:
            entry["note"] = ("Counterfactual pair arm: compare C1 with C2 using "
                             "compare_aggregation_algorithms; no clean run is paired here.")
        impact.append(entry)

    out: dict[str, Any] = {
        "experiment": p.experiment, "attack": p.attack,
        "attack_explanation": ATTACK_EXPLANATIONS[p.attack],
        "attack_explanation_kind": "generated explanation, not retrieved text",
        "attack_parameters": _attack_parameters(ctx, attacked[0]),
        "evidence_level": EVIDENCE_LEVEL[p.experiment],
        "threat_model_note": "Krum and Multi-Krum are given a fixed f_assumed from the config. "
                             "The true number and identity of attackers are never passed to the "
                             "aggregator (README.md, Scientific safeguards 3).",
        "impact": impact,
    }
    if p.evaluation_only_ground_truth:
        out["client_selection"] = {
            "label": GROUND_TRUTH_LABEL,
            "cells": [c for c in ctx.data.client_selection()
                      if c["experiment"] == p.experiment and c["attack"] == p.attack
                      and (p.aggregator is None or c["aggregator"] == p.aggregator)],
        }
        if p.run is not None:
            out["run_detail"] = _run_selection_detail(ctx, p.run, p.attack)
    else:
        ctx.notes.append("Selection of malicious clients is not reported because it requires "
                         "evaluation-only ground truth; set evaluation_only_ground_truth=true "
                         "to include it, clearly labelled.")
        if p.run is not None:
            raise InvalidRequest("Per-run malicious detail needs evaluation_only_ground_truth=true")
    return out


def _attack_parameters(ctx: ToolContext, row: RunRow) -> dict[str, Any]:
    config = ctx.data.run_config(row)
    attack = config.get("attack") if isinstance(config.get("attack"), dict) else {}
    keep = ("type", "malicious_fraction", "scale_factor", "flip_source", "flip_target")
    return {**{k: attack.get(k) for k in keep if k in attack},
            "source": f"{row.run_dir}/config.json"}


def _run_selection_detail(ctx: ToolContext, run: str, attack: str) -> dict[str, Any]:
    row = ctx.data.find_run(run)
    if row.attack != attack:
        raise InvalidRequest(f"Run {run} has attack '{row.attack}', not '{attack}'")
    per_round = []
    for d in ctx.data.run_diagnostics(row):
        malicious = {int(c) for c in d.get("malicious_participants") or []}
        scores = d.get("krum_scores") or {}
        ranked = sorted(scores.items(), key=lambda kv: kv[1])
        rank = {int(cid): i + 1 for i, (cid, _) in enumerate(ranked)}
        norms = d.get("submitted_update_l2") or {}
        mal_norm = [v for k, v in norms.items() if int(k) in malicious]
        hon_norm = [v for k, v in norms.items() if int(k) not in malicious]
        per_round.append({
            "round": d.get("round"),
            "selected_clients": d.get("selected_clients"),
            "malicious_participants": sorted(malicious),
            "malicious_selected": d.get("malicious_selected"),
            "krum_rank_of_malicious": {c: rank.get(c) for c in sorted(malicious)} if scores else None,
            "mean_submitted_l2_malicious": rnd(stats.mean(mal_norm)) if mal_norm else None,
            "mean_submitted_l2_honest": rnd(stats.mean(hon_norm)) if hon_norm else None,
            "f_assumed": d.get("f_assumed"),
            "source": d.get("_ref"),
        })
    return {"label": GROUND_TRUTH_LABEL, "run": run, "rounds": per_round,
            "krum_rank_definition": "1 = lowest Krum score = most likely to be selected"}


# ===================================================================== tool 8
class SummaryInput(ToolInput):
    experiment: Experiment


def generate_experiment_summary(ctx: ToolContext, p: SummaryInput) -> dict[str, Any]:
    rows = _rows(ctx, p.experiment)
    grouped = cells(rows)
    table, findings = [], []
    for key, arms in sorted(grouped.items(), key=lambda kv: str(kv[0])):
        label = _group_label(key)
        ranked = []
        for arm in sorted(arms, key=_arm_sort):
            s = cell_stats(arms[arm])
            table.append({**label, "arm": _arm_label(arm), **s})
            ranked.append((s["accuracy_mean_pct"], _arm_label(arm), s))
        if len(ranked) > 1:
            ranked.sort(reverse=True)
            best, worst = ranked[0], ranked[-1]
            findings.append({
                "statement": f"[{_describe_group(label)}] highest mean accuracy: {best[1]} "
                             f"{best[0]:.2f}% (n={best[2]['n_seeds']}); lowest: {worst[1]} "
                             f"{worst[0]:.2f}% (n={worst[2]['n_seeds']}); gap "
                             f"{best[0] - worst[0]:.2f} pp.",
                "kind": "descriptive (recomputed means)",
                "sources": sorted({*best[2]["sources"][:1], *worst[2]["sources"][:1]}),
            })
        for arm, cell_rows in arms.items():
            s = stats.sd([r.test_accuracy * 100 for r in cell_rows])
            if s is not None and s > 5:
                findings.append({
                    "statement": f"[{_describe_group(label)}] {_arm_label(arm)} is highly "
                                 f"variable across seeds (SD {s:.2f} pp).",
                    "kind": "variability flag (SD > 5 pp)",
                    "sources": [r.ref for r in cell_rows][:3]})

    suspicious = _identical_outcomes(rows)
    for item in suspicious:
        findings.append({
            "statement": f"{item['arm']} ({item['partition']}, n_malicious="
                         f"{item['n_malicious']}): per-seed final accuracy is identical under "
                         f"attacks {', '.join(item['attacks'])}. Identical outcomes under different "
                         "attacks mean the malicious updates had no effect on the result, which "
                         "is expected only if they were never selected; check client selection "
                         "(FINAL_STATISTICAL_ANALYSIS.md §6 discusses this for Krum).",
            "kind": "suspicious-pattern flag",
            "sources": item["sources"][:4]})

    consistency = _cross_check_cell_summary(ctx, grouped)
    if consistency["mismatches"]:
        ctx.warnings.append("INCONSISTENCY between recomputed cells and "
                            "reports/protocol_v2/cell_summary.csv; see consistency.")
    return {
        "experiment": p.experiment,
        "evidence_level": EVIDENCE_LEVEL[p.experiment],
        "evidence_level_source": EVIDENCE_LEVEL_SOURCE,
        "dataset_note": "All runs are MNIST simulations with 10 simulated clients; no clinical "
                        "or patient data is involved.",
        "runs": len(rows),
        "cells": table,
        "findings": findings,
        "identical_outcome_flags": suspicious,
        "consistency": consistency,
        "kind": "generated summary of recorded results; statements are descriptive, not new "
                "statistical tests",
    }


def _describe_group(label: dict[str, Any]) -> str:
    parts = [label["partition"], f"attack={label['attack']}",
             f"malicious={label['n_malicious_configured']}"]
    if label["counterfactual_condition"]:
        parts.append(label["counterfactual_condition"])
    return ", ".join(parts)


def _identical_outcomes(rows: list[RunRow]) -> list[dict[str, Any]]:
    by_arm: dict[tuple, dict[str, list[RunRow]]] = defaultdict(lambda: defaultdict(list))
    for r in rows:
        if r.attack != "none" and r.condition is None:
            by_arm[(r.partition, r.arm, r.n_malicious)][r.attack].append(r)
    flags = []
    for (partition, arm, n_mal), attacks in by_arm.items():
        vectors = {a: {r.seed: r.test_accuracy for r in rs} for a, rs in attacks.items()}
        names = sorted(vectors)
        seen: set[str] = set()
        for i, a in enumerate(names):
            same = [b for b in names[i + 1:] if len(vectors[a]) >= 2 and vectors[a] == vectors[b]]
            if same and a not in seen:
                group = [a, *same]
                seen.update(group)
                flags.append({"arm": _arm_label(arm), "partition": partition,
                              "n_malicious": n_mal, "attacks": group,
                              "n_seeds": len(vectors[a]),
                              "sources": [r.ref for g in group for r in attacks[g]][:6]})
    return flags


def _cross_check_cell_summary(ctx: ToolContext, grouped) -> dict[str, Any]:
    path = "reports/protocol_v2/cell_summary.csv"
    if not ctx.sandbox.exists(path):
        ctx.notes.append(f"{path} not found; cross-check skipped.")
        return {"checked": 0, "mismatches": [], "skipped": "file missing"}
    table = ctx.data.csv_table(path, ("experiment", "partition", "aggregator", "attack",
                                      "malicious_fraction", "m", "n_seeds", "accuracy_mean"))
    published = defaultdict(list)
    for r in table.rows:
        m = r["m"].strip()
        key = (r["experiment"], r["partition"], r["aggregator"], r["attack"],
               round(float(r["malicious_fraction"]), 6), int(float(m)) if m else None)
        published[key].append(r)
    checked, mismatches, skipped = 0, [], 0
    for gkey, arms in grouped.items():
        experiment, partition, attack, n_mal, _f, condition = gkey
        if condition is not None:
            skipped += 1
            continue
        for arm, cell_rows in arms.items():
            fraction = round(n_mal / 10, 6)
            matches = published.get((experiment, partition, arm[0], attack, fraction, arm[1]))
            if not matches or len(matches) != 1:
                skipped += 1
                continue
            pub = matches[0]
            checked += 1
            mean_acc = stats.mean([r.test_accuracy for r in cell_rows])
            if abs(mean_acc - float(pub["accuracy_mean"])) > 1e-9 or int(pub["n_seeds"]) != len(cell_rows):
                mismatches.append({"cell": f"{experiment}/{arm[0]}/m={arm[1]}/{attack}/{n_mal}",
                                   "published_mean": float(pub["accuracy_mean"]),
                                   "recomputed_mean": mean_acc,
                                   "published_n": int(pub["n_seeds"]), "recomputed_n": len(cell_rows),
                                   "source": pub["_ref"]})
    return {"checked": checked, "skipped": skipped, "mismatches": mismatches,
            "against": path,
            "assumption": "malicious fraction = configured malicious clients / 10 clients"}


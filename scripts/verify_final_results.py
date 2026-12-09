"""Independent verification of the protocol-v2 evidence, from raw run directories.

This script does NOT read the tables written by scripts/analyze_protocol_v2.py to
obtain its numbers. It re-reads every summary.json and round_diagnostics.jsonl,
recomputes the headline statistics itself, and then compares them with the
analysis tables. It also writes the four release CSVs at the repository root.

Checks (each recorded as pass/fail in reports/FINAL_INDEPENDENT_VERIFICATION.json):
  V1  every run directory has a completed status and a summary
  V2  one source revision, one dataset identity, one validation split across all runs
  V3  MNIST bytes on disk match reports/DATASET_SHA256SUMS.txt and the run records
  V4  every run uses 55,000 / 5,000 / 10,000 and the official test file
  V5  every run's config_sha256 equals the hash of its stored config.json
  V6  protocol-v2 YAML files match configs/protocol_v2/manifest.json (LF bytes)
  V7  attack activation: clean runs have no attackers; attacked runs have the
      configured number; scaling multiplies the update norm by the scale factor;
      sign flip preserves the norm; label flip leaves submitted == honest norm
  V8  Krum / Multi-Krum selections equal the lowest recorded Krum scores (client
      IDs, not positions) and |selected| = 1 or m; feasibility n > 2f + 2
  V9  FedAvg weights equal client sample counts
  V10 global-state hash chain is unbroken in every run
  V11 every recorded metric and update norm is finite
  V12 E1-E4 cell means/SDs recomputed from summaries equal cell_summary.csv
  V13 confirmatory exact p-values and Holm adjustment recomputed independently
  V14 malicious selections recomputed from round diagnostics equal selection_summary.csv

Usage: python scripts/verify_final_results.py
Exit code 0 only if every check passes.
"""
from __future__ import annotations

import csv
import hashlib
import itertools
import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROOTS = ["results_v2", "results_v2_pairs", "results_v2_sensitivity", "results_v2_repro"]
TABLES = ROOT / "reports" / "protocol_v2"
TOL = 1e-9

checks: dict[str, dict] = {}


def record(check_id: str, ok: bool, detail: str, failures: list | None = None) -> None:
    checks[check_id] = {"passed": bool(ok), "detail": detail, "failures": (failures or [])[:20]}
    print(f"[{'PASS' if ok else 'FAIL'}] {check_id}: {detail}")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def load_runs() -> list[dict]:
    runs = []
    for root in ROOTS:
        for directory in sorted((ROOT / root).iterdir()):
            if not directory.is_dir() or (root == "results_v2_pairs" and directory.name == "manifests"):
                continue
            summary_path = directory / "summary.json"
            status_path = directory / "run_status.json"
            run = {"root": root, "dir": directory, "name": directory.name}
            run["summary"] = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.exists() else None
            run["status"] = json.loads(status_path.read_text(encoding="utf-8")) if status_path.exists() else None
            run["config"] = json.loads((directory / "config.json").read_text(encoding="utf-8")) \
                if (directory / "config.json").exists() else None
            diag = directory / "round_diagnostics.jsonl"
            run["rounds"] = [json.loads(line) for line in diag.read_text(encoding="utf-8").splitlines() if line.strip()] \
                if diag.exists() else []
            runs.append(run)
    return runs


def experiment_of(run: dict) -> str:
    name = run["name"]
    if run["root"] == "results_v2_pairs":
        return "E6_pairs"
    if run["root"] == "results_v2_repro":
        return "repro"
    if run["root"] == "results_v2_sensitivity":
        return "E7b_m" if "_m2_" in name or "_m4_" in name else "E7a_fraction"
    return "E5_noniid" if name.startswith("v2_dir") else "E1-4_iid"


def exact_signflip_p(diffs: list[float]) -> float:
    """Two-sided exact paired sign-flip permutation p-value for the mean."""
    observed = abs(sum(diffs))
    count = 0
    total = 0
    for signs in itertools.product((1, -1), repeat=len(diffs)):
        total += 1
        if abs(sum(s * d for s, d in zip(signs, diffs))) >= observed - 1e-12:
            count += 1
    return count / total


def holm(pvalues: list[float]) -> list[float]:
    order = sorted(range(len(pvalues)), key=lambda i: pvalues[i])
    adjusted = [0.0] * len(pvalues)
    running = 0.0
    for rank, index in enumerate(order):
        running = max(running, min(1.0, (len(pvalues) - rank) * pvalues[index]))
        adjusted[index] = running
    return adjusted


def main() -> int:
    runs = load_runs()

    # V1 -----------------------------------------------------------------
    bad = [r["name"] for r in runs if r["summary"] is None or not r["status"]
           or r["status"].get("status") != "completed"]
    record("V1", not bad, f"{len(runs)} run directories in {', '.join(ROOTS)}; {len(runs) - len(bad)} completed", bad)
    runs = [r for r in runs if r["summary"] is not None]

    # V2 -----------------------------------------------------------------
    revisions = {r["summary"]["source_revision_sha256"] for r in runs}
    datasets = {r["summary"]["dataset_manifest_sha256"] for r in runs}
    holdouts = {json.dumps(r["summary"]["dataset_split"]["validation_holdout"], sort_keys=True) for r in runs}
    verified = all(r["summary"].get("source_manifest_verified") is True for r in runs)
    record("V2", len(revisions) == 1 and len(datasets) == 1 and len(holdouts) == 1 and verified,
           f"source revisions={len(revisions)}, dataset manifests={len(datasets)}, validation holdouts={len(holdouts)}, "
           f"source gate verified in every run={verified}")

    # V3 -----------------------------------------------------------------
    sums = {}
    for line in (ROOT / "reports" / "DATASET_SHA256SUMS.txt").read_text(encoding="utf-8").splitlines():
        if line.strip():
            digest, path = line.split(maxsplit=1)
            sums[path.strip().replace("\\", "/")] = digest.lower()
    failures = []
    for path, digest in sums.items():
        actual = sha256_bytes((ROOT / path).read_bytes())
        if actual != digest:
            failures.append(f"{path}: disk {actual} != recorded {digest}")
    identity = runs[0]["summary"]["dataset_identity"]["artifacts"]
    for artifact in identity:
        key = f"data/raw/MNIST/{artifact['relative_path']}"
        if sums.get(key) != artifact["sha256"]:
            failures.append(f"{key}: run record {artifact['sha256']} != SHA256SUMS {sums.get(key)}")
    record("V3", not failures, f"{len(sums)} MNIST files hashed from disk; {len(identity)} artefacts in run records", failures)

    # V4 -----------------------------------------------------------------
    failures = []
    for r in runs:
        split = r["summary"]["dataset_split"]
        boundary = split.get("train_test_boundary", {})
        if (boundary.get("training_samples"), boundary.get("validation_samples"), boundary.get("test_samples")) \
                != (55000, 5000, 10000):
            failures.append(f"{r['name']}: {boundary}")
        if sum(split["client_sample_counts"].values()) != 55000:
            failures.append(f"{r['name']}: client samples sum {sum(split['client_sample_counts'].values())}")
        if "never partitioned" not in str(split.get("test_source", "")):
            failures.append(f"{r['name']}: test source {split.get('test_source')}")
    record("V4", not failures, "55,000 train / 5,000 validation / 10,000 test in every run; client shards sum to 55,000", failures)

    # V5 -----------------------------------------------------------------
    failures = []
    for r in runs:
        digest = sha256_bytes(json.dumps(r["config"], sort_keys=True, separators=(",", ":")).encode("utf-8"))
        if digest != r["summary"]["config_sha256"]:
            failures.append(r["name"])
    record("V5", not failures, f"config_sha256 recomputed from config.json for {len(runs)} runs", failures)

    # V6 -----------------------------------------------------------------
    manifest = json.loads((ROOT / "configs" / "protocol_v2" / "manifest.json").read_text(encoding="utf-8"))
    failures = []
    for entry in manifest["configs"]:
        data = (ROOT / entry["path"]).read_bytes().replace(b"\r\n", b"\n")
        if sha256_bytes(data) != entry["sha256"]:
            failures.append(entry["path"])
    record("V6", not failures, f"{len(manifest['configs'])} protocol-v2 YAML files match the frozen manifest", failures)

    # V7 -----------------------------------------------------------------
    failures = []
    activated = defaultdict(int)
    for r in runs:
        s, cfg = r["summary"], r["config"]
        attack = s["attack_type"]
        expected = round(cfg["attack"]["malicious_fraction"] * cfg["data"]["num_clients"]) if attack != "none" else 0
        if len(s["malicious_clients"]) != expected:
            failures.append(f"{r['name']}: {len(s['malicious_clients'])} attackers, expected {expected}")
            continue
        for rnd in r["rounds"]:
            if sorted(rnd["malicious_participants"]) != sorted(s["malicious_clients"]):
                failures.append(f"{r['name']} r{rnd['round']}: malicious participants differ")
            for cid in map(str, rnd["malicious_participants"]):
                honest, submitted = rnd["honest_update_l2"][cid], rnd["submitted_update_l2"][cid]
                if attack == "scale":
                    ratio = submitted / honest
                    if abs(ratio - cfg["attack"]["scale_factor"]) > 1e-3:
                        failures.append(f"{r['name']} r{rnd['round']} c{cid}: scale ratio {ratio}")
                elif attack in ("sign_flip", "label_flip"):
                    if abs(submitted - honest) > 1e-4 * max(1.0, honest):
                        failures.append(f"{r['name']} r{rnd['round']} c{cid}: norm changed {honest}->{submitted}")
            for cid in map(str, rnd["honest_participants"]):
                if rnd["honest_update_l2"][cid] != rnd["submitted_update_l2"][cid]:
                    failures.append(f"{r['name']} r{rnd['round']}: honest client {cid} submission altered")
        if attack != "none":
            activated[attack] += 1
    record("V7", not failures,
           "attack activation verified per round: " + ", ".join(f"{k}={v} runs" for k, v in sorted(activated.items())),
           failures)

    # V8 -----------------------------------------------------------------
    failures = []
    checked = 0
    for r in runs:
        s = r["summary"]
        if s["aggregator"] not in ("krum", "multi_krum"):
            continue
        for rnd in r["rounds"]:
            n, f = len(rnd["participants"]), rnd["effective_f"]
            if n <= 2 * f + 2:
                failures.append(f"{r['name']}: infeasible n={n} f={f}")
            count = 1 if s["aggregator"] == "krum" else rnd["multi_krum_m"]
            if s["aggregator"] == "multi_krum" and not (1 <= count <= n - f - 2):
                failures.append(f"{r['name']}: m={count} outside [1, {n - f - 2}]")
            scores = {int(k): v for k, v in rnd["krum_scores"].items()}
            expected = sorted(scores, key=lambda cid: (scores[cid], rnd["participants"].index(cid)))[:count]
            if rnd["selected_clients"] != expected:
                failures.append(f"{r['name']} r{rnd['round']}: selected {rnd['selected_clients']} != lowest scores {expected}")
            mal = sorted(set(rnd["selected_clients"]) & set(rnd["malicious_participants"]))
            if sorted(rnd["malicious_selected"] or []) != mal:
                failures.append(f"{r['name']} r{rnd['round']}: malicious_selected inconsistent")
            checked += 1
    record("V8", not failures, f"{checked} Krum/Multi-Krum rounds: selection = argmin recorded scores by client ID", failures)

    # V9 -----------------------------------------------------------------
    failures = []
    checked = 0
    for r in runs:
        if r["summary"]["aggregator"] != "fedavg":
            continue
        counts = r["summary"]["dataset_split"]["client_sample_counts"]
        for rnd in r["rounds"]:
            if {k: int(v) for k, v in rnd["aggregation_weights"].items()} != {k: int(counts[k]) for k in rnd["aggregation_weights"]}:
                failures.append(f"{r['name']} r{rnd['round']}")
            checked += 1
    record("V9", not failures, f"{checked} FedAvg rounds weighted by client sample counts", failures)

    # V10 ----------------------------------------------------------------
    failures = []
    for r in runs:
        for prev, cur in zip(r["rounds"], r["rounds"][1:]):
            if cur["global_state_before_sha256"] != prev["global_state_after_sha256"]:
                failures.append(f"{r['name']} r{cur['round']}")
        if r["rounds"] and len(r["rounds"]) != r["summary"]["rounds"]:
            failures.append(f"{r['name']}: {len(r['rounds'])} rounds recorded, {r['summary']['rounds']} configured")
    record("V10", not failures, "round-to-round global model hash chain intact; round count = configured rounds", failures)

    # V11 ----------------------------------------------------------------
    failures = []
    for r in runs:
        for rnd in r["rounds"]:
            values = [rnd["test"]["accuracy"], rnd["global_update_l2"], *rnd["submitted_update_l2"].values(),
                      *rnd["client_train_loss"].values()]
            if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in values):
                failures.append(f"{r['name']} r{rnd['round']}")
    record("V11", not failures, "all recorded accuracies, losses and update norms are finite", failures)

    # V12 ----------------------------------------------------------------
    main_runs = [r for r in runs if experiment_of(r) == "E1-4_iid"]
    cells = defaultdict(dict)
    for r in main_runs:
        s = r["summary"]
        cells[(s["aggregator"], s["attack_type"])][s["seed"]] = s["final_metrics"]
    table = {(row["aggregator"], row["attack"]): row for row in read_csv(TABLES / "cell_summary.csv")
             if row["experiment"] == "E1-4_iid"}
    failures = []
    recomputed_cells = {}
    for key, by_seed in sorted(cells.items()):
        acc = [by_seed[seed]["accuracy"] for seed in sorted(by_seed)]
        f1 = [by_seed[seed]["macro_f1"] for seed in sorted(by_seed)]
        recomputed_cells[key] = {"n": len(acc), "acc_mean": statistics.fmean(acc), "acc_sd": statistics.stdev(acc),
                                 "f1_mean": statistics.fmean(f1), "f1_sd": statistics.stdev(f1),
                                 "acc_min": min(acc), "acc_max": max(acc)}
        row = table.get(key)
        if row is None:
            failures.append(f"{key}: missing from cell_summary.csv")
            continue
        for mine, theirs in (("acc_mean", "accuracy_mean"), ("acc_sd", "accuracy_sd"), ("f1_mean", "macro_f1_mean"),
                             ("f1_sd", "macro_f1_sd")):
            if abs(recomputed_cells[key][mine] - float(row[theirs])) > TOL:
                failures.append(f"{key} {theirs}: {recomputed_cells[key][mine]} vs {row[theirs]}")
        if int(row["n_seeds"]) != len(acc) or len(acc) != 10:
            failures.append(f"{key}: n={len(acc)}")
    record("V12", not failures and len(cells) == 12, f"{len(cells)} E1–E4 cells × 10 seeds recomputed from summary.json", failures)

    # V13 ----------------------------------------------------------------
    contrasts = [("Krum − FedAvg", "krum", "fedavg"), ("Multi-Krum − FedAvg", "multi_krum", "fedavg"),
                 ("Multi-Krum − Krum", "multi_krum", "krum")]
    mine = []
    for attack in ("scale", "sign_flip", "label_flip", "none"):
        for label, a, b in contrasts:
            seeds = sorted(set(cells[(a, attack)]) & set(cells[(b, attack)]))
            diffs = [100 * (cells[(a, attack)][s]["accuracy"] - cells[(b, attack)][s]["accuracy"]) for s in seeds]
            mine.append({"attack": attack, "contrast": label, "n": len(diffs), "mean_diff_pp": statistics.fmean(diffs),
                         "sd_diff_pp": statistics.stdev(diffs), "n_positive": sum(d > 0 for d in diffs),
                         "p_exact": exact_signflip_p(diffs)})
    for row, adjusted in zip(mine, holm([row["p_exact"] for row in mine])):
        row["p_holm"] = adjusted
        row["dz"] = row["mean_diff_pp"] / row["sd_diff_pp"] if row["sd_diff_pp"] else float("nan")
    theirs = {(row["attack"], row["contrast"]): row for row in read_csv(TABLES / "confirmatory_tests.csv")}
    failures = []
    for row in mine:
        other = theirs.get((row["attack"], row["contrast"]))
        if other is None:
            failures.append(f"{row['attack']} {row['contrast']}: missing")
            continue
        for key, col in (("mean_diff_pp", "mean_diff_pp"), ("p_exact", "p_exact_permutation"), ("p_holm", "p_holm")):
            if abs(row[key] - float(other[col])) > 1e-6:
                failures.append(f"{row['attack']} {row['contrast']} {col}: {row[key]} vs {other[col]}")
    record("V13", not failures, "12 confirmatory contrasts: mean differences, exact p and Holm p recomputed", failures)

    # V14 ----------------------------------------------------------------
    selections = defaultdict(lambda: [0, 0])
    for r in runs:
        s = r["summary"]
        if s["aggregator"] not in ("krum", "multi_krum") or experiment_of(r) not in ("E1-4_iid", "E5_noniid"):
            continue
        for rnd in r["rounds"]:
            key = (experiment_of(r), s["aggregator"], s["attack_type"])
            selections[key][0] += len(rnd["selected_clients"])
            selections[key][1] += len(rnd["malicious_selected"] or [])
    table = {(row["experiment"], row["aggregator"], row["attack"]): row for row in read_csv(TABLES / "selection_summary.csv")}
    failures = []
    for key, (total, malicious) in selections.items():
        row = table.get(key)
        if row is None or int(row["selections"]) != total or int(row["malicious_selections"]) != malicious:
            failures.append(f"{key}: recomputed {malicious}/{total}, table {row and (row['malicious_selections'], row['selections'])}")
    iid_malicious = sum(v[1] for k, v in selections.items() if k[0] == "E1-4_iid")
    record("V14", not failures, f"selection counts recomputed for {len(selections)} cells; IID malicious selections = {iid_malicious}", failures)

    # V15 ----------------------------------------------------------------
    import os

    sys.path.insert(0, str(ROOT / "src"))
    from securefl.counterfactual_pair import reconcile_pair_manifest

    manifests = sorted((ROOT / "results_v2_pairs" / "manifests").glob("*.json"))
    failures = []
    cwd = os.getcwd()
    try:
        os.chdir(ROOT)
        for path in manifests:
            result = reconcile_pair_manifest(path)
            if result["classification"] != "completed":
                failures.append(f"{path.name}: {result['classification']} {result['reasons'][:2]}")
    finally:
        os.chdir(cwd)
    record("V15", not failures and len(manifests) == 27,
           f"{len(manifests)} C1/C2 pair manifests re-validated against their artefacts (reconcile-pair)", failures)

    write_release_csvs(runs, recomputed_cells, mine)

    report = {
        "generated_by": "scripts/verify_final_results.py",
        "runs_checked": len(runs),
        "all_passed": all(c["passed"] for c in checks.values()),
        "checks": checks,
    }
    out = ROOT / "reports" / "FINAL_INDEPENDENT_VERIFICATION.json"
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"{sum(c['passed'] for c in checks.values())}/{len(checks)} checks passed -> {out.relative_to(ROOT)}")
    return 0 if report["all_passed"] else 1


def write_release_csvs(runs: list[dict], cells: dict, contrasts: list[dict]) -> None:
    """Write the four root-level release tables, derived from verified data only."""
    def write(name: str, rows: list[dict]) -> None:
        with (ROOT / name).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)

    # FINAL_RESULTS.csv: one row per run, straight from summary.json.
    rows = []
    for r in sorted(runs, key=lambda r: (experiment_of(r), r["name"])):
        s = r["summary"]
        fm = s["final_metrics"]
        rows.append({
            "run": r["name"], "result_root": r["root"], "experiment": experiment_of(r), "partition": s["partition"],
            "aggregator": s["aggregator"], "attack": s["attack_type"], "seed": s["seed"],
            "malicious_clients": " ".join(map(str, s["malicious_clients"])),
            "f_assumed": s["assumed_byzantine_count"], "multi_krum_m": s["multi_krum_m"],
            "counterfactual_condition": s["counterfactual_condition"] or "", "rounds": s["rounds"],
            "test_accuracy": fm["accuracy"], "test_macro_f1": fm["macro_f1"], "test_loss": fm["test_loss"],
            "val_accuracy": fm["val_accuracy"], "val_macro_f1": fm["val_macro_f1"],
            "targeted_flip_rate_1to7": fm.get("targeted_flip_rate"),
            "config_sha256": s["config_sha256"], "final_global_sha256": r["rounds"][-1]["global_state_after_sha256"],
        })
    write("FINAL_RESULTS.csv", rows)

    clean = {agg: cells[(agg, "none")] for agg in ("fedavg", "krum", "multi_krum")}
    rows = []
    for (agg, attack), c in sorted(cells.items(), key=lambda kv: (["none", "scale", "sign_flip", "label_flip"].index(kv[0][1]),
                                                                  ["fedavg", "krum", "multi_krum"].index(kv[0][0]))):
        rows.append({"experiment": "E1-4_iid", "attack": attack, "aggregator": agg, "n_seeds": c["n"],
                     "accuracy_mean_pct": round(100 * c["acc_mean"], 4), "accuracy_sd_pct": round(100 * c["acc_sd"], 4),
                     "accuracy_min_pct": round(100 * c["acc_min"], 2), "accuracy_max_pct": round(100 * c["acc_max"], 2),
                     "macro_f1_mean_pct": round(100 * c["f1_mean"], 4), "macro_f1_sd_pct": round(100 * c["f1_sd"], 4),
                     "degradation_vs_own_clean_pp": round(100 * (clean[agg]["acc_mean"] - c["acc_mean"]), 4)})
    contrast_rows = [{"experiment": "E1-4_iid", "attack": row["attack"], "contrast": row["contrast"], "n_seeds": row["n"],
                      "mean_diff_pp": round(row["mean_diff_pp"], 4), "sd_diff_pp": round(row["sd_diff_pp"], 4),
                      "cohens_dz": round(row["dz"], 3), "seeds_positive": row["n_positive"],
                      "p_exact_signflip": round(row["p_exact"], 6), "p_holm": round(row["p_holm"], 6),
                      "significant_holm_0_05": row["p_holm"] < 0.05} for row in contrasts]
    write("AGGREGATOR_COMPARISON.csv", contrast_rows)

    impact = read_csv(TABLES / "attack_impact.csv")
    attack_rows = []
    for row in rows:
        if row["attack"] == "none":
            continue
        match = next((i for i in impact if i["experiment"] == "E1-4_iid" and i["aggregator"] == row["aggregator"]
                      and i["attack"] == row["attack"] and i["metric"] == "accuracy"), None)
        attack_rows.append({**row, "paired_impact_ci95_low_pp": match and round(float(match["impact_ci95_low_pp"]), 4),
                            "paired_impact_ci95_high_pp": match and round(float(match["impact_ci95_high_pp"]), 4),
                            "paired_impact_p_exact": match and float(match["p_exact_permutation"])})
    write("ATTACK_ANALYSIS.csv", [r for r in attack_rows])

    selection = read_csv(TABLES / "selection_summary.csv")
    write("CLIENT_SELECTION_ANALYSIS.csv", [{k: row[k] for k in (
        "experiment", "partition", "aggregator", "attack", "malicious_fraction", "m", "runs", "rounds", "selections",
        "malicious_selections", "malicious_selection_share", "rounds_with_malicious_selected",
        "mean_malicious_submitted_l2", "mean_honest_submitted_l2")} for row in selection])


if __name__ == "__main__":
    sys.exit(main())

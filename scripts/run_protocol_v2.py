"""Generate and execute the frozen protocol-v2 experiment matrix.

Usage (from the project root):

    python scripts/run_protocol_v2.py generate          # write configs + config manifest
    python scripts/run_protocol_v2.py run --workers 3   # execute pending runs (resumable)
    python scripts/run_protocol_v2.py run --group main_iid --seeds 43 44
    python scripts/run_protocol_v2.py status

Design rules (see EXPERIMENTAL_PROTOCOL.md):

* All parameters below are frozen protocol v2.0 values. Changing them requires a new
  protocol version and a new output root; existing outputs are never overwritten.
* A completed run directory (``run_status.json`` status ``completed``) is skipped.
* An incomplete directory (killed/failed/interrupted) is never deleted: it is moved to
  ``results_v2_incomplete/`` with a timestamp suffix and the run is executed again.
* Every attempt is appended to ``reports/protocol_v2/run_log.csv``.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import sys
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG_ROOT = ROOT / "configs" / "protocol_v2"
LOG_PATH = ROOT / "reports" / "protocol_v2" / "run_log.csv"
INCOMPLETE_ROOT = ROOT / "results_v2_incomplete"
PROTOCOL_VERSION = "2.0"

AGGREGATORS = ("fedavg", "krum", "multi_krum")
ATTACKS = ("none", "scale", "sign_flip", "label_flip")
MAIN_SEEDS = tuple(range(43, 53))  # 43..52, reserved confirmatory seed set
SECONDARY_SEEDS = tuple(range(43, 48))  # 43..47
SENSITIVITY_SEEDS = (43, 44, 45)

BASE = {
    "run": {"device": "cuda", "rng_scheme": "per_client_stream"},
    "data": {
        "name": "mnist",
        "root": "data/raw",
        "download": False,
        "num_clients": 10,
        "partition": "iid",
        "dirichlet_alpha": 0.5,
        "min_samples_per_client": 10,
        "validation_size": 5000,
        "validation_seed": 0,
        "in_memory": True,
    },
    "model": {"name": "mnist_cnn"},
    "training": {
        "rounds": 10,
        "local_epochs": 1,
        "batch_size": 64,
        "learning_rate": 0.01,
        "momentum": 0.0,
        "mu": 0.01,
    },
    "federation": {"clients_per_round": 10},
    "attack": {"scale_factor": 10.0, "flip_source": 1, "flip_target": 7},
}

ATTACK_LABEL = {"none": "clean", "scale": "scale", "sign_flip": "signflip", "label_flip": "labelflip"}
PRIORITY = {"main_iid": 1, "repro": 2, "pairs": 3, "noniid": 4, "main_iid_ext": 5,
            "sens_fraction": 6, "sens_m": 7}
REPRO_RUNS = (("multi_krum", "scale", 43), ("fedavg", "label_flip", 44))


def _config(name, seed, output_dir, aggregator, attack, *, partition="iid", fraction=None,
            f_assumed=2, m=None, counterfactual=None) -> dict:
    cfg = json.loads(json.dumps(BASE))
    cfg["run"].update(name=name, seed=seed, output_dir=output_dir)
    cfg["data"]["partition"] = partition
    if fraction is None:
        fraction = 0.0 if attack == "none" else 0.2
    cfg["federation"].update(aggregator=aggregator, f_assumed=f_assumed)
    cfg["federation"]["m"] = (6 if m is None else m) if aggregator == "multi_krum" else None
    cfg["attack"].update(type=attack, malicious_fraction=fraction)
    if counterfactual is not None:
        cfg["counterfactual"] = counterfactual
    return cfg


def build_matrix() -> list[dict]:
    """Return every planned item: {group, kind, priority, configs:{...}}."""
    items = []

    def single(group, cfg):
        items.append({"group": group, "kind": "run", "name": cfg["run"]["name"], "configs": {"run": cfg}})

    for seed in MAIN_SEEDS:
        group = "main_iid" if seed in SECONDARY_SEEDS else "main_iid_ext"
        for agg in AGGREGATORS:
            for attack in ATTACKS:
                name = f"v2_iid_{agg}_{ATTACK_LABEL[attack]}_s{seed}"
                single(group, _config(name, seed, "results_v2", agg, attack))
    for seed in SECONDARY_SEEDS:
        for agg in AGGREGATORS:
            for attack in ATTACKS:
                name = f"v2_dir05_{agg}_{ATTACK_LABEL[attack]}_s{seed}"
                single("noniid", _config(name, seed, "results_v2", agg, attack, partition="dirichlet"))
    for seed in SENSITIVITY_SEEDS:
        for agg in AGGREGATORS:
            for attack in ("scale", "sign_flip", "label_flip"):
                for fraction, f in ((0.1, 1), (0.3, 3)):
                    m = 10 - f - 2  # largest permitted Multi-Krum m for this f
                    name = f"v2_iid_{agg}_{ATTACK_LABEL[attack]}_mf{int(fraction * 100)}_s{seed}"
                    single("sens_fraction", _config(
                        name, seed, "results_v2_sensitivity", agg, attack,
                        fraction=fraction, f_assumed=f, m=m))
        for m in (2, 4):
            for attack in ATTACKS:
                name = f"v2_iid_multi_krum_m{m}_{ATTACK_LABEL[attack]}_s{seed}"
                single("sens_m", _config(
                    name, seed, "results_v2_sensitivity", "multi_krum", attack, m=m))
        for agg in AGGREGATORS:
            for attack in ("scale", "sign_flip", "label_flip"):
                pair_id = f"v2-iid-{agg}-{ATTACK_LABEL[attack]}-s{seed}"
                configs = {}
                for condition in ("C1", "C2"):
                    name = f"v2_pair_{agg}_{ATTACK_LABEL[attack]}_s{seed}_{condition.lower()}"
                    configs[condition] = _config(
                        name, seed, "results_v2_pairs", agg, attack,
                        counterfactual={"condition": condition, "pair_id": pair_id})
                items.append({"group": "pairs", "kind": "pair", "name": pair_id, "configs": configs})
    for agg, attack, seed in REPRO_RUNS:  # identical settings, separate output root
        name = f"v2_iid_{agg}_{ATTACK_LABEL[attack]}_s{seed}"
        single("repro", _config(name, seed, "results_v2_repro", agg, attack))
    for item in items:
        item["priority"] = PRIORITY[item["group"]]
    return items


def _config_path(item, key) -> Path:
    cfg = item["configs"][key]
    return CONFIG_ROOT / item["group"] / f"{cfg['run']['name']}.yaml"


def generate() -> None:
    items = build_matrix()
    manifest = {"protocol_version": PROTOCOL_VERSION, "generator": "scripts/run_protocol_v2.py",
                "generated_at_utc": datetime.now(timezone.utc).isoformat(), "configs": []}
    for item in items:
        for key, cfg in item["configs"].items():
            path = _config_path(item, key)
            path.parent.mkdir(parents=True, exist_ok=True)
            text = yaml.safe_dump(cfg, sort_keys=False)
            if path.exists() and path.read_text(encoding="utf-8") != text:
                raise SystemExit(f"Refusing to change frozen config {path}")
            path.write_text(text, encoding="utf-8", newline="\n")
            manifest["configs"].append({
                "path": path.relative_to(ROOT).as_posix(),
                "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                "group": item["group"], "kind": item["kind"], "item": item["name"]})
    out = CONFIG_ROOT / "manifest.json"
    if out.exists():
        previous = json.loads(out.read_text(encoding="utf-8"))
        if [c["sha256"] for c in previous["configs"]] == [c["sha256"] for c in manifest["configs"]]:
            print(f"{len(manifest['configs'])} configs unchanged; manifest kept")
            return
    out.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"Wrote {len(manifest['configs'])} configs and {out.relative_to(ROOT)}")


def _run_dir(cfg) -> Path:
    return ROOT / cfg["run"]["output_dir"] / cfg["run"]["name"]


def _status(run_dir: Path) -> str | None:
    try:
        return json.loads((run_dir / "run_status.json").read_text(encoding="utf-8")).get("status")
    except (OSError, json.JSONDecodeError):
        return "unknown" if run_dir.exists() else None


def _quarantine(path: Path) -> str | None:
    if not path.exists():
        return None
    INCOMPLETE_ROOT.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = INCOMPLETE_ROOT / f"{path.name}__{stamp}"
    shutil.move(str(path), str(target))
    return target.relative_to(ROOT).as_posix()


def _pair_manifest(item) -> Path:
    return ROOT / "results_v2_pairs" / "manifests" / f"{item['name']}.json"


def item_state(item) -> str:
    if item["kind"] == "run":
        return _status(_run_dir(item["configs"]["run"])) or "pending"
    manifest = _pair_manifest(item)
    if manifest.exists():
        try:
            return json.loads(manifest.read_text(encoding="utf-8")).get("pair_status", "unknown")
        except json.JSONDecodeError:
            return "unknown"
    if any(_run_dir(cfg).exists() for cfg in item["configs"].values()):
        return "orphaned"
    return "pending"


def _execute(item: dict) -> dict:
    """Worker entry point: run one item and return a log record."""
    import securefl

    if not Path(securefl.__file__).resolve().is_relative_to(ROOT):
        raise RuntimeError(f"securefl imported from {securefl.__file__}, not {ROOT}")
    from securefl.server.simulation import run_experiment

    started = datetime.now(timezone.utc)
    t0 = time.monotonic()
    record = {"item": item["name"], "group": item["group"], "kind": item["kind"],
              "started_at_utc": started.isoformat(), "status": "failed", "error": "",
              "quarantined": ""}
    try:
        if item["kind"] == "run":
            cfg = item["configs"]["run"]
            record["quarantined"] = _quarantine(_run_dir(cfg)) or ""
            run_experiment(cfg)
            record["status"] = "completed"
        else:
            from securefl.counterfactual_pair import run_validated_pair

            moved = [_quarantine(_pair_manifest(item))]
            moved += [_quarantine(_run_dir(cfg)) for cfg in item["configs"].values()]
            record["quarantined"] = ";".join(m for m in moved if m)
            manifest = _pair_manifest(item)
            manifest.parent.mkdir(parents=True, exist_ok=True)
            report, _, _ = run_validated_pair(
                _config_path(item, "C1"), _config_path(item, "C2"), manifest, run_experiment)
            record["status"] = report["pair_status"]
    except BaseException as exc:  # noqa: BLE001 - record every failure, then continue
        record["error"] = f"{type(exc).__name__}: {exc}"[:2000]
        traceback.print_exc()
        if not isinstance(exc, Exception):
            raise
    record["runtime_seconds"] = round(time.monotonic() - t0, 1)
    record["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    return record


def _append_log(record: dict) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    fields = ["item", "group", "kind", "status", "started_at_utc", "finished_at_utc",
              "runtime_seconds", "quarantined", "error"]
    new = not LOG_PATH.exists()
    with LOG_PATH.open("a", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        if new:
            writer.writeheader()
        writer.writerow(record)


def run(groups, seeds, workers: int, limit: int | None) -> None:
    items = [i for i in build_matrix() if (not groups or i["group"] in groups)]
    if seeds:
        items = [i for i in items if any(f"_s{s}" in i["name"] or f"-s{s}" in i["name"] for s in seeds)]
    for item in items:  # configs must exist and match the manifest
        for key in item["configs"]:
            path = _config_path(item, key)
            expected = yaml.safe_dump(item["configs"][key], sort_keys=False)
            if not path.exists() or path.read_text(encoding="utf-8") != expected:
                raise SystemExit(f"Config missing or modified; run 'generate' first: {path}")
    pending = [i for i in items if item_state(i) != "completed"]
    pending.sort(key=lambda i: (i["priority"], i["name"]))
    if limit:
        pending = pending[:limit]
    print(f"{len(items)} selected, {len(pending)} pending; workers={workers}", flush=True)
    if not pending:
        return
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(_execute, item): item for item in pending}
        done = 0
        for future in as_completed(futures):
            item = futures[future]
            try:
                record = future.result()
            except BaseException as exc:  # noqa: BLE001
                record = {"item": item["name"], "group": item["group"], "kind": item["kind"],
                          "status": "worker_error", "error": f"{type(exc).__name__}: {exc}"}
            _append_log(record)
            done += 1
            print(f"[{done}/{len(pending)}] {record['item']}: {record['status']} "
                  f"({record.get('runtime_seconds', '?')} s) {record.get('error', '')}", flush=True)


def status() -> None:
    counts: dict[tuple[str, str], int] = {}
    for item in build_matrix():
        key = (item["group"], item_state(item))
        counts[key] = counts.get(key, 0) + 1
    for (group, state), count in sorted(counts.items()):
        print(f"{group:14s} {state:12s} {count}")


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("generate")
    sub.add_parser("status")
    run_parser = sub.add_parser("run")
    run_parser.add_argument("--group", nargs="*", default=[])
    run_parser.add_argument("--seeds", nargs="*", type=int, default=[])
    run_parser.add_argument("--workers", type=int, default=3)
    run_parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()
    if args.command == "generate":
        generate()
    elif args.command == "status":
        status()
    else:
        run(set(args.group), args.seeds, args.workers, args.limit)


if __name__ == "__main__":
    sys.exit(main())

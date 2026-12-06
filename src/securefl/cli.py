from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml

from securefl.counterfactual_pair import (
    PairExecutionError,
    PairValidationError,
    reconcile_pair_manifest,
    run_validated_pair,
    validate_pair_configs,
    write_pair_manifest,
)
from securefl.data.datasets import load_dataset, write_manifest
from securefl.server.simulation import run_experiment
from securefl.validation import validate_config


def main():
    parser = argparse.ArgumentParser(prog="securefl")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("download", "run"):
        p = sub.add_parser(name)
        p.add_argument("--config", required=True)
    for name in ("validate-pair", "run-pair"):
        p = sub.add_parser(name)
        p.add_argument("--c1-config", required=True)
        p.add_argument("--c2-config", required=True)
        p.add_argument("--manifest-output", required=True)
    reconcile = sub.add_parser("reconcile-pair")
    reconcile.add_argument("--manifest", required=True)
    args = parser.parse_args()
    if args.command == "reconcile-pair":
        result = reconcile_pair_manifest(args.manifest)
        print(json.dumps(result, indent=2, sort_keys=True))
        if result["classification"] != "completed":
            raise SystemExit(4)
        return
    if args.command == "validate-pair":
        try:
            report = validate_pair_configs(args.c1_config, args.c2_config)
            write_pair_manifest(report, args.manifest_output)
        except PairValidationError as exc:
            write_pair_manifest(exc.report, args.manifest_output)
            print(json.dumps(exc.report, indent=2, sort_keys=True))
            raise SystemExit(2) from exc
        print(json.dumps(report, indent=2, sort_keys=True))
        return
    if args.command == "run-pair":
        try:
            report, c1_result, c2_result = run_validated_pair(
                args.c1_config, args.c2_config, args.manifest_output, run_experiment
            )
        except PairExecutionError as exc:
            print(json.dumps(exc.report, indent=2, sort_keys=True))
            raise SystemExit(3) from exc
        except PairValidationError as exc:
            print(json.dumps(exc.report, indent=2, sort_keys=True))
            raise SystemExit(2) from exc
        print(
            json.dumps(
                {
                    "pair_id": report["pair_id"],
                    "validation_manifest": str(Path(args.manifest_output)),
                    "C1_result": str(c1_result),
                    "C2_result": str(c2_result),
                },
                indent=2,
                sort_keys=True,
            )
        )
        return
    cfg = validate_config(yaml.safe_load(Path(args.config).read_text(encoding="utf-8")))
    if args.command == "download":
        load_dataset(cfg["data"]["name"], cfg["data"]["root"], True)
        manifest = write_manifest(cfg["data"]["name"], cfg["data"]["root"])
        print(f"Dataset downloaded/verified. Manifest: {manifest}")
    else:
        out = run_experiment(cfg)
        print(f"Experiment completed. Results: {out}")


if __name__ == "__main__":
    main()

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = ROOT / "configs" / "pilot_mk_m6"
OUTPUT_DIR = ROOT / "results_pilot_mk_m6"
CONDITIONS = ("identity", "none", "scaled_sign_flip", "sign_flip")
SEEDS = (43, 44)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    if CONFIG_DIR.exists():
        raise FileExistsError(f"Refusing to overwrite existing config directory: {CONFIG_DIR}")
    if OUTPUT_DIR.exists():
        raise FileExistsError(f"Refusing to reuse existing output directory: {OUTPUT_DIR}")

    CONFIG_DIR.mkdir(parents=True)
    OUTPUT_DIR.mkdir()

    configs = []
    for seed in SEEDS:
        for condition in CONDITIONS:
            name = f"pilot_mnist_multi_krum_m6_{condition}_seed{seed}"
            config = {
                "run": {
                    "name": name,
                    "seed": seed,
                    "device": "cpu",
                    "output_dir": "results_pilot_mk_m6",
                },
                "data": {
                    "name": "mnist",
                    "root": "data/raw",
                    "download": False,
                    "num_clients": 10,
                    "partition": "iid",
                    "dirichlet_alpha": 0.5,
                    "min_samples_per_client": 10,
                },
                "model": {"name": "mnist_cnn"},
                "training": {
                    "rounds": 3,
                    "local_epochs": 1,
                    "batch_size": 64,
                    "learning_rate": 0.01,
                    "momentum": 0.0,
                    "mu": 0.01,
                },
                "federation": {
                    "clients_per_round": 10,
                    "aggregator": "multi_krum",
                    "f_assumed": 2,
                    "m": 6,
                },
                "attack": {
                    "type": condition,
                    "malicious_fraction": 0.0 if condition == "none" else 0.2,
                    "scale_factor": 10.0,
                    "flip_source": 1,
                    "flip_target": 7,
                    "z": 1.0,
                    "epsilon": 0.1,
                },
            }
            configs.append(config)

    baseline = copy.deepcopy(configs[0])
    baseline["run"]["name"] = ""
    baseline["run"]["seed"] = 0
    baseline["attack"]["type"] = ""
    baseline["attack"]["malicious_fraction"] = -1
    for config in configs:
        comparable = copy.deepcopy(config)
        comparable["run"]["name"] = ""
        comparable["run"]["seed"] = 0
        comparable["attack"]["type"] = ""
        comparable["attack"]["malicious_fraction"] = -1
        if comparable != baseline:
            raise ValueError(f"Pilot configs differ outside condition and seed: {config['run']['name']}")
        if config["federation"] != {
            "clients_per_round": 10,
            "aggregator": "multi_krum",
            "f_assumed": 2,
            "m": 6,
        }:
            raise ValueError(f"Unexpected Multi-Krum parameters in {config['run']['name']}")

    config_records = []
    for config in configs:
        path = CONFIG_DIR / f"{config['run']['name']}.yaml"
        path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
        config_records.append({"file": path.name, "sha256": _sha256(path)})

    manifest = {
        "version": "pilot-multi-krum-m6-v1",
        "status": "configured_not_executed",
        "conditions": list(CONDITIONS),
        "seeds": list(SEEDS),
        "clients_per_round": 10,
        "f_assumed": 2,
        "m": 6,
        "output_dir": "results_pilot_mk_m6",
        "generator": "scripts/generate_pilot_mk_m6_configs.py",
        "generator_sha256": _sha256(Path(__file__)),
        "configs": config_records,
    }
    (CONFIG_DIR / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Generated and validated {len(configs)} configs in {CONFIG_DIR}")
    print(f"Reserved output directory without running experiments: {OUTPUT_DIR}")


if __name__ == "__main__":
    main()

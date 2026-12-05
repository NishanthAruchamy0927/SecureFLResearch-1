from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "configs" / "pilot"
OUT.mkdir(parents=True, exist_ok=True)

aggregators = ("fedavg", "fedprox", "krum", "multi_krum")
attacks = ("none", "identity", "sign_flip", "scaled_sign_flip")
seeds = (43, 44)

for seed in seeds:
    for aggregator in aggregators:
        for attack in attacks:
            name = f"pilot_mnist_{aggregator}_{attack}_seed{seed}"
            fraction = 0.0 if attack == "none" else 0.2
            federation = {
                "clients_per_round": 10,
                "aggregator": aggregator,
                "f_assumed": 2 if attack != "none" else 0,
                "m": 8 if aggregator == "multi_krum" else None,
            }
            config = {
                "run": {"name": name, "seed": seed, "device": "cpu", "output_dir": "results_pilot"},
                "data": {"name": "mnist", "root": "data/raw", "download": False,
                         "num_clients": 10, "partition": "iid", "dirichlet_alpha": 0.5,
                         "min_samples_per_client": 10},
                "model": {"name": "mnist_cnn"},
                "training": {"rounds": 3, "local_epochs": 1, "batch_size": 64,
                             "learning_rate": 0.01, "momentum": 0.0, "mu": 0.01},
                "federation": federation,
                "attack": {"type": attack, "malicious_fraction": fraction,
                           "scale_factor": 10.0, "flip_source": 1, "flip_target": 7,
                           "z": 1.0, "epsilon": 0.1},
            }
            path = OUT / f"{name}.yaml"
            path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")

print(f"Generated {len(list(OUT.glob('*.yaml')))} pilot configs in {OUT}")

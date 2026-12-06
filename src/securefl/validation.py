from __future__ import annotations

from numbers import Real

SUPPORTED_AGGREGATORS = {"fedavg", "fedprox", "krum", "multi_krum"}
SUPPORTED_ATTACKS = {
    "none",
    "label_flip",
    "scale",
    "sign_flip",
    "scaled_sign_flip",
    "identity",
    "alie",
    "ipm",
}
SUPPORTED_DATASETS = {"mnist", "cifar10"}
SUPPORTED_PARTITIONS = {"iid", "dirichlet"}
COUNTERFACTUAL_CONDITIONS = {"C0", "C1", "C2", "C3"}
RNG_SCHEMES = {"legacy_global", "per_client_stream"}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def validate_config(cfg: dict) -> dict:
    require(isinstance(cfg, dict), "Configuration must be a mapping")
    for section in ("run", "data", "model", "training", "federation", "attack"):
        require(
            section in cfg and isinstance(cfg[section], dict), f"Missing mapping section: {section}"
        )

    run = cfg["run"]
    data = cfg["data"]
    training = cfg["training"]
    federation = cfg["federation"]
    attack = cfg["attack"]

    require(
        isinstance(run.get("name"), str) and run["name"].strip(),
        "run.name must be a nonempty string",
    )
    require(
        isinstance(run.get("seed"), int) and not isinstance(run["seed"], bool),
        "run.seed must be an integer",
    )

    require(str(data.get("name", "")).lower() in SUPPORTED_DATASETS, "Unsupported dataset")
    require(
        isinstance(data.get("num_clients"), int) and data["num_clients"] > 0,
        "data.num_clients must be positive",
    )
    require(str(data.get("partition", "")).lower() in SUPPORTED_PARTITIONS, "Unsupported partition")
    if str(data.get("partition", "")).lower() == "dirichlet":
        alpha = data.get("dirichlet_alpha", 0.5)
        require(
            isinstance(alpha, Real) and not isinstance(alpha, bool) and float(alpha) > 0,
            "data.dirichlet_alpha must be positive",
        )
    validation_size = data.get("validation_size", 0)
    require(
        validation_size is None
        or (
            isinstance(validation_size, int)
            and not isinstance(validation_size, bool)
            and validation_size >= 0
        ),
        "data.validation_size must be a non-negative integer",
    )
    validation_seed = data.get("validation_seed", 0)
    require(
        validation_seed is None
        or (isinstance(validation_seed, int) and not isinstance(validation_seed, bool)),
        "data.validation_seed must be an integer",
    )
    require(
        isinstance(data.get("in_memory", False), bool), "data.in_memory must be a boolean"
    )
    require(
        run.get("rng_scheme", "legacy_global") in RNG_SCHEMES,
        f"run.rng_scheme must be one of {sorted(RNG_SCHEMES)}",
    )

    rounds = training.get("rounds")
    local_epochs = training.get("local_epochs")
    batch_size = training.get("batch_size")
    learning_rate = training.get("learning_rate")
    require(
        isinstance(rounds, int) and not isinstance(rounds, bool) and rounds > 0,
        "training.rounds must be positive",
    )
    require(
        isinstance(local_epochs, int) and not isinstance(local_epochs, bool) and local_epochs > 0,
        "training.local_epochs must be positive",
    )
    require(
        isinstance(batch_size, int) and not isinstance(batch_size, bool) and batch_size > 0,
        "training.batch_size must be positive",
    )
    require(
        isinstance(learning_rate, Real)
        and not isinstance(learning_rate, bool)
        and float(learning_rate) > 0,
        "training.learning_rate must be positive",
    )

    aggregator = str(federation.get("aggregator", "fedavg")).lower()
    require(aggregator in SUPPORTED_AGGREGATORS, f"Unsupported aggregator: {aggregator}")
    participants = federation.get("clients_per_round", data["num_clients"])
    require(
        isinstance(participants, int)
        and not isinstance(participants, bool)
        and 1 <= participants <= data["num_clients"],
        "clients_per_round must be between 1 and num_clients",
    )

    f_assumed = federation.get("f_assumed")
    if f_assumed is not None:
        require(
            isinstance(f_assumed, int) and not isinstance(f_assumed, bool) and f_assumed >= 0,
            "federation.f_assumed must be non-negative",
        )
    m = federation.get("m")
    if m is not None:
        require(
            isinstance(m, int) and not isinstance(m, bool),
            "federation.m must be an integer or null (bounds are checked by Krum feasibility)",
        )

    attack = str(attack.get("type", "none")).lower()
    require(attack in SUPPORTED_ATTACKS, f"Unsupported attack: {attack}")
    malicious_fraction = cfg["attack"].get("malicious_fraction", 0.0)
    require(
        isinstance(malicious_fraction, Real)
        and not isinstance(malicious_fraction, bool)
        and 0 <= float(malicious_fraction) < 1,
        "attack.malicious_fraction must be in [0, 1)",
    )

    if attack in {"scale", "scaled_sign_flip"}:
        factor = cfg["attack"].get("scale_factor", 10.0)
        require(
            isinstance(factor, Real) and not isinstance(factor, bool) and float(factor) > 0,
            "attack.scale_factor must be positive",
        )
    if attack == "alie":
        z = cfg["attack"].get("z", 1.0)
        require(isinstance(z, Real) and not isinstance(z, bool), "attack.z must be real")
    if attack == "ipm":
        epsilon = cfg["attack"].get("epsilon", 0.1)
        require(
            isinstance(epsilon, Real) and not isinstance(epsilon, bool) and float(epsilon) > 0,
            "attack.epsilon must be positive",
        )
    if attack == "label_flip":
        source = cfg["attack"].get("flip_source")
        target = cfg["attack"].get("flip_target")
        require(
            isinstance(source, int) and not isinstance(source, bool),
            "attack.flip_source must be an integer",
        )
        require(
            isinstance(target, int) and not isinstance(target, bool),
            "attack.flip_target must be an integer",
        )

    counterfactual = cfg.get("counterfactual")
    if counterfactual is not None:
        require(isinstance(counterfactual, dict), "counterfactual must be a mapping")
        condition = counterfactual.get("condition")
        require(
            isinstance(condition, str) and condition in COUNTERFACTUAL_CONDITIONS,
            "counterfactual.condition must be one of C0, C1, C2, or C3",
        )
        require(
            data["num_clients"] == 10,
            "Counterfactual conditions require exactly 10 configured clients",
        )
        require(
            participants == 10 if condition != "C3" else participants == 8,
            "Counterfactual conditions require full participation (10 clients for C0-C2; 8 for C3)",
        )

        if condition == "C0":
            require(
                attack == "none" and float(malicious_fraction) == 0.0,
                "C0 requires attack.type='none' and attack.malicious_fraction=0",
            )
            require(f_assumed in (None, 0), "C0 requires federation.f_assumed to be 0 or omitted")
        elif condition in {"C1", "C2"}:
            require(
                attack != "none" and float(malicious_fraction) == 0.2,
                f"{condition} requires a configured attack and malicious_fraction=0.2",
            )
            require(
                f_assumed is not None,
                f"{condition} requires explicit federation.f_assumed; do not infer it from actual clients",
            )
        else:
            require(
                data["num_clients"] == 10 and float(malicious_fraction) == 0.2,
                "C3 requires 10 configured clients and malicious_fraction=0.2",
            )
            require(
                attack != "none",
                "C3 requires a non-none attack configuration to designate the two removed clients",
            )
            require(
                f_assumed in (None, 0),
                "C3 has only honest active clients; federation.f_assumed must be 0 or omitted",
            )

    return cfg

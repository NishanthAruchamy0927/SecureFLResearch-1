import pytest

from securefl.validation import validate_config


def base_config():
    return {
        "run": {"name": "smoke", "seed": 42, "device": "cpu", "output_dir": "results"},
        "data": {
            "name": "mnist",
            "root": "data/raw",
            "num_clients": 10,
            "partition": "iid",
            "min_samples_per_client": 1,
        },
        "model": {"name": "mnist_cnn"},
        "training": {"rounds": 1, "local_epochs": 1, "batch_size": 64, "learning_rate": 0.01},
        "federation": {"aggregator": "krum", "clients_per_round": 10, "f_assumed": 2, "m": None},
        "attack": {"type": "none", "malicious_fraction": 0.0, "scale_factor": 10.0},
    }


def test_validate_accepts_complete_config():
    cfg = base_config()
    assert validate_config(cfg) is cfg


@pytest.mark.parametrize("section", ["run", "data", "model", "training", "federation", "attack"])
def test_validate_rejects_missing_sections(section):
    cfg = base_config()
    del cfg[section]
    with pytest.raises(ValueError):
        validate_config(cfg)


def test_validate_rejects_invalid_participation():
    cfg = base_config()
    cfg["federation"]["clients_per_round"] = 11
    with pytest.raises(ValueError, match="between 1 and num_clients"):
        validate_config(cfg)


def test_validate_rejects_invalid_aggregator_attack_and_fraction():
    cfg = base_config()
    cfg["federation"]["aggregator"] = "unknown"
    with pytest.raises(ValueError, match="Unsupported aggregator"):
        validate_config(cfg)

    cfg = base_config()
    cfg["attack"] = {"type": "unknown", "malicious_fraction": 0.2}
    with pytest.raises(ValueError, match="Unsupported attack"):
        validate_config(cfg)

    cfg = base_config()
    cfg["attack"]["malicious_fraction"] = 1.0
    with pytest.raises(ValueError, match="malicious_fraction"):
        validate_config(cfg)


@pytest.mark.parametrize(
    "condition,attack,fraction,participants",
    [
        ("C0", "sign_flip", 0.2, 10),
        ("C1", "none", 0.2, 10),
        ("C2", "sign_flip", 0.0, 10),
        ("C3", "sign_flip", 0.2, 10),
    ],
)
def test_validate_rejects_inconsistent_counterfactual_conditions(
    condition, attack, fraction, participants
):
    cfg = base_config()
    cfg["counterfactual"] = {"condition": condition}
    cfg["federation"]["clients_per_round"] = participants
    cfg["attack"]["type"] = attack
    cfg["attack"]["malicious_fraction"] = fraction
    with pytest.raises(ValueError):
        validate_config(cfg)


def test_validate_accepts_counterfactual_condition_configurations():
    cases = [
        ("C0", "none", 0.0, 10),
        ("C1", "sign_flip", 0.2, 10),
        ("C2", "sign_flip", 0.2, 10),
        ("C3", "sign_flip", 0.2, 8),
    ]
    for condition, attack, fraction, participants in cases:
        cfg = base_config()
        cfg["counterfactual"] = {"condition": condition}
        cfg["federation"]["aggregator"] = "fedavg"
        cfg["federation"]["clients_per_round"] = participants
        if condition in {"C0", "C3"}:
            cfg["federation"]["f_assumed"] = 0
        cfg["attack"]["type"] = attack
        cfg["attack"]["malicious_fraction"] = fraction
        assert validate_config(cfg) is cfg


def test_validate_requires_explicit_assumed_byzantine_count_for_c1_and_c2():
    for condition in ("C1", "C2"):
        cfg = base_config()
        cfg["counterfactual"] = {"condition": condition}
        cfg["federation"]["f_assumed"] = None
        cfg["attack"]["type"] = "sign_flip"
        cfg["attack"]["malicious_fraction"] = 0.2
        with pytest.raises(ValueError, match="requires explicit federation.f_assumed"):
            validate_config(cfg)


def test_validate_rejects_counterfactual_conditions_without_two_designated_clients():
    cfg = base_config()
    cfg["counterfactual"] = {"condition": "C1"}
    cfg["attack"]["type"] = "sign_flip"
    cfg["attack"]["malicious_fraction"] = 0.1
    with pytest.raises(ValueError, match="malicious_fraction=0.2"):
        validate_config(cfg)


def test_validate_rejects_noncanonical_fraction_even_if_it_selects_two_clients():
    cfg = base_config()
    cfg["counterfactual"] = {"condition": "C3"}
    cfg["federation"]["clients_per_round"] = 8
    cfg["federation"]["f_assumed"] = 0
    cfg["attack"]["type"] = "sign_flip"
    cfg["attack"]["malicious_fraction"] = 0.29
    with pytest.raises(ValueError, match="malicious_fraction=0.2"):
        validate_config(cfg)

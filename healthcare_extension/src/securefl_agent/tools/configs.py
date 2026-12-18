"""Experiment configuration proposal and validation (no writes, no execution).

A proposal is returned to the caller only. It is never written to disk, never placed
in the original project and never run. Execution is not available in this extension.
"""

from __future__ import annotations

import copy
import json
from typing import Any

from pydantic import Field, model_validator

from ..errors import DataUnavailable
from ..original import load_original_module
from ..sandbox import RUN_ROOTS
from .base import ToolContext, ToolInput
from .types import Aggregator, Attack, Partition, RunName

PROTOCOL_V2_FIXED = {
    ("training", "rounds"): 10,
    ("training", "learning_rate"): 0.01,
    ("training", "batch_size"): 64,
    ("training", "local_epochs"): 1,
    ("data", "num_clients"): 10,
}
PROTOCOL_SOURCE = "EXPERIMENTAL_PROTOCOL.md; template config from a release run"
PROPOSAL_OUTPUT_DIR = "results_agent_proposals"
# Result trees present in the original project at Stage 0 (healthcare_docs manifest).
FROZEN_RESULT_PREFIXES = ("results_pilot", "results_smoke", "results_diagnostic", "results_api")
MAX_CONFIG_BYTES = 32 * 1024
EXPECTED_METRICS = {
    "accuracy": "Final test accuracy on the 10,000-image MNIST test set (reporting only).",
    "macro_f1": "Macro-averaged F1 over the 10 classes; exposes class-specific damage.",
    "test_loss": "Cross-entropy on the test set.",
    "val_accuracy": "Accuracy on the 5,000-image validation split (model-selection use only).",
}


def _depth(value: Any, level: int = 0) -> int:
    if isinstance(value, dict):
        return max([_depth(v, level + 1) for v in value.values()] or [level + 1])
    if isinstance(value, list):
        return max([_depth(v, level + 1) for v in value] or [level + 1])
    return level


# ===================================================================== tool 10
class ValidateInput(ToolInput):
    config: dict[str, Any]

    @model_validator(mode="after")
    def _bounded(self) -> ValidateInput:
        if len(json.dumps(self.config, default=str)) > MAX_CONFIG_BYTES:
            raise ValueError("config exceeds 32 KiB")
        if _depth(self.config) > 6:
            raise ValueError("config is nested too deeply")
        return self


def _krum_feasibility(n: int, f: int, multi: bool, m: int | None) -> str | None:
    """Same rule as check_krum_feasibility in src/securefl/aggregators/aggregation.py."""
    if n <= 2 * f + 2:
        return f"Krum requires n > 2f + 2, but n={n}, f={f} (need n >= {2 * f + 3})"
    if multi:
        max_m = n - f - 2
        selected = max_m if m is None else m
        if selected < 1 or selected > max_m:
            return f"Multi-Krum requires 1 <= m <= n-f-2, but m={selected}, n={n}, f={f} (max {max_m})"
    return None


def validate_config_dict(ctx: ToolContext, config: dict[str, Any]) -> dict[str, Any]:
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    checks: list[str] = []

    validation = load_original_module(ctx.sandbox.root, "validation")
    try:
        validation.validate_config(copy.deepcopy(config))
        checks.append("original validate_config: passed")
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        errors.append({"check": "original validate_config", "message": str(exc)[:300],
                       "source": "src/securefl/validation.py"})
        return {"valid": False, "errors": errors, "warnings": warnings, "checks": checks}

    data, fed, attack, run = config["data"], config["federation"], config["attack"], config["run"]
    aggregator = str(fed.get("aggregator", "fedavg")).lower()
    n = fed.get("clients_per_round", data["num_clients"])
    fraction = float(attack.get("malicious_fraction", 0.0))
    attack_type = str(attack.get("type", "none")).lower()
    n_malicious = int(data["num_clients"] * fraction)  # as choose_malicious_clients
    f_assumed = fed.get("f_assumed")

    if aggregator in {"krum", "multi_krum"}:
        if f_assumed is None:
            errors.append({
                "check": "threat model",
                "message": "federation.f_assumed is not set. The simulation would then use the "
                           "TRUE number of malicious participants as f, giving the server oracle "
                           "knowledge of the attackers. Set f_assumed explicitly.",
                "source": "src/securefl/server/simulation.py (effective_f)"})
        else:
            problem = _krum_feasibility(int(n), int(f_assumed), aggregator == "multi_krum",
                                        fed.get("m"))
            if problem:
                errors.append({"check": "Krum feasibility", "message": problem,
                               "source": "src/securefl/aggregators/aggregation.py"})
            else:
                checks.append("Krum feasibility: passed")
            if n_malicious > int(f_assumed):
                warnings.append({"check": "threat model",
                                 "message": f"{n_malicious} configured attackers exceed "
                                            f"f_assumed={f_assumed}; Krum's guarantee assumes at "
                                            "most f Byzantine clients."})
    if attack_type != "none" and n_malicious == 0:
        warnings.append({"check": "attack", "message": f"attack '{attack_type}' with "
                         f"malicious_fraction={fraction} gives 0 attackers "
                         f"(int({data['num_clients']} x {fraction}) = 0)."})
    if attack_type == "none" and fraction > 0:
        warnings.append({"check": "attack",
                         "message": "malicious_fraction > 0 with attack 'none' (no attack applied)."})

    output_dir = str(run.get("output_dir", "")).replace("\\", "/")
    first = output_dir.split("/")[0]
    if output_dir.startswith("/") or ":" in output_dir or ".." in output_dir.split("/"):
        errors.append({"check": "output location",
                       "message": f"run.output_dir '{output_dir}' must be a relative folder "
                                  "inside the project, without '..'."})
    elif first in RUN_ROOTS or first == "results" or first.startswith(FROZEN_RESULT_PREFIXES):
        errors.append({"check": "output location",
                       "message": f"run.output_dir '{output_dir}' is an existing, frozen result "
                                  "folder; new runs must never write into it."})
    existing = _existing_run_names(ctx)
    if run.get("name") in existing:
        warnings.append({"check": "run name",
                         "message": f"A release run named '{run['name']}' already exists; the "
                                    "original runner refuses existing output folders."})

    differences = []
    for (section, key), expected in PROTOCOL_V2_FIXED.items():
        value = config.get(section, {}).get(key)
        if value != expected:
            differences.append(f"{section}.{key}={value!r} (protocol v2: {expected!r})")
    if differences:
        warnings.append({"check": "comparability",
                         "message": "Differs from protocol v2, so results would NOT be comparable "
                                    "with the release cells: " + "; ".join(differences)})
    else:
        checks.append("protocol v2 fixed settings: identical")
    if str(run.get("device", "cpu")).startswith("cuda"):
        warnings.append({"check": "environment",
                         "message": "run.device is CUDA; bitwise reproducibility of release runs "
                                    "was established on the original GPU environment."})
    return {"valid": not errors, "errors": errors, "warnings": warnings, "checks": checks,
            "attackers_from_config": n_malicious,
            "validator_source": "src/securefl/validation.py (original, loaded read-only) plus "
                                "extension checks"}


def _existing_run_names(ctx: ToolContext) -> set[str]:
    names: set[str] = set()
    for root in RUN_ROOTS:
        names.update(ctx.sandbox.list_run_dirs(root))
    return names


def validate_experiment_configuration(ctx: ToolContext, p: ValidateInput) -> dict[str, Any]:
    result = validate_config_dict(ctx, dict(p.config))
    result["status"] = "validation only: nothing was written or executed"
    return result


# ===================================================================== tool 9
class ProposeInput(ToolInput):
    aggregator: Aggregator
    attack: Attack = "none"
    partition: Partition = "iid"
    malicious_fraction: float | None = Field(default=None, ge=0, lt=0.5)
    f_assumed: int | None = Field(default=None, ge=0, le=20,
                                  description="Server-side assumption; default 2 (protocol v2)")
    multi_krum_m: int | None = Field(default=None, ge=1, le=100)
    seed: int = Field(default=43, ge=0, le=2**31 - 1)
    rounds: int = Field(default=10, ge=1, le=200)
    num_clients: int = Field(default=10, ge=3, le=100)
    dirichlet_alpha: float = Field(default=0.5, gt=0, le=100)
    run_name: RunName | None = None


def propose_experiment_configuration(ctx: ToolContext, p: ProposeInput) -> dict[str, Any]:
    rows = ctx.data.final_results()
    template = next(
        (r for r in rows if r.partition == p.partition and r.aggregator == "fedavg"
         and r.attack == "none" and r.condition is None
         and r.experiment in {"E1-4_iid", "E5_noniid"}),
        None,
    )
    if template is None:
        raise DataUnavailable(f"No release template run for partition '{p.partition}'")
    base = ctx.data.run_config(template)
    config = copy.deepcopy(base)
    fraction = p.malicious_fraction if p.malicious_fraction is not None else (
        0.0 if p.attack == "none" else 0.2)
    f_assumed = p.f_assumed if p.f_assumed is not None else 2
    name = p.run_name or f"agent_proposal_{p.partition}_{p.aggregator}_{p.attack}_s{p.seed}"

    config["run"].update({"name": name, "seed": p.seed, "output_dir": PROPOSAL_OUTPUT_DIR})
    config["data"].update({"partition": p.partition, "num_clients": p.num_clients})
    if p.partition == "dirichlet":
        config["data"]["dirichlet_alpha"] = p.dirichlet_alpha
    config["training"]["rounds"] = p.rounds
    config["federation"].update({
        "aggregator": p.aggregator, "clients_per_round": p.num_clients, "f_assumed": f_assumed,
        "m": p.multi_krum_m if p.aggregator == "multi_krum" else None,
    })
    if p.aggregator == "multi_krum" and p.multi_krum_m is None:
        config["federation"]["m"] = 6 if p.num_clients == 10 and f_assumed == 2 else None
    config["attack"].update({"type": p.attack, "malicious_fraction": fraction})

    changes = [
        {"field": f"{section}.{key}", "template": base.get(section, {}).get(key), "proposed": value}
        for section in ("run", "data", "training", "federation", "attack")
        for key, value in config[section].items()
        if base.get(section, {}).get(key) != value
    ]
    validation = validate_config_dict(ctx, config)

    evidence = []
    for pub in ctx.data.attack_analysis():
        if pub["attack"] == p.attack and pub["aggregator"] == p.aggregator:
            evidence.append({
                "statement": f"In the release (E1-4, IID, 2/10 attackers), {p.aggregator} under "
                             f"{p.attack} reached {pub['accuracy_mean_pct']:.2f}% mean accuracy, "
                             f"{pub['degradation_vs_own_clean_pp']:.2f} pp below its clean runs.",
                "source": pub["source"]})
    metrics = dict(EXPECTED_METRICS)
    if p.attack == "label_flip":
        metrics["targeted_flip_rate"] = ("Share of source-class (1) test images predicted as the "
                                         "target class (7).")
    if p.aggregator in {"krum", "multi_krum"} and p.attack != "none":
        metrics["malicious_selection_share"] = ("Evaluation-only: share of selected updates that "
                                                "came from attackers (ground truth not given to "
                                                "the server).")
    return {
        "status": "PROPOSAL ONLY: not saved, not executed. Experiment execution is not "
                  "available in this extension.",
        "config": config,
        "template": {"run": template.run, "source": f"{template.run_dir}/config.json"},
        "changes_from_template": changes,
        "assumptions": [(f"f_assumed={f_assumed} is a server-side assumption "
                        f"({'given' if p.f_assumed is not None else 'protocol v2 default'}); it is "
                        "not derived from the true number of attackers."),
                        (f"malicious_fraction={fraction} gives int({p.num_clients} x {fraction}) = "
                        f"{int(p.num_clients * fraction)} attackers.")],
        "validation": validation,
        "expected_metrics": metrics,
        "related_release_evidence": evidence,
    }

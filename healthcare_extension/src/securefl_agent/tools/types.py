"""Argument types shared by the tools. Values outside these sets are rejected."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import StringConstraints

Experiment = Literal["E1-4_iid", "E5_noniid", "E6_pairs", "E7a_fraction", "E7b_m", "repro"]
Aggregator = Literal["fedavg", "krum", "multi_krum"]
Attack = Literal["none", "scale", "sign_flip", "label_flip"]
AttackOnly = Literal["scale", "sign_flip", "label_flip"]
Partition = Literal["iid", "dirichlet"]
Metric = Literal["accuracy", "macro_f1"]
Condition = Literal["C1", "C2"]
RunName = Annotated[
    str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_\-]{0,119}$", max_length=120)
]
SearchText = Annotated[str, StringConstraints(min_length=2, max_length=200)]

EVIDENCE_LEVEL = {
    "E1-4_iid": "confirmatory: pre-registered hypotheses, 10 paired seeds, Holm-corrected tests",
    "E5_noniid": "exploratory: non-IID (Dirichlet alpha=0.5), 5 paired seeds",
    "E6_pairs": "counterfactual C1/C2 pairs measuring attacker influence, 3 seeds per arm",
    "E7a_fraction": "sensitivity to the malicious fraction, 3 seeds per arm",
    "E7b_m": "sensitivity to the Multi-Krum m parameter, 3 seeds per arm",
    "repro": "bitwise reproducibility re-runs (not an effect estimate)",
}
EVIDENCE_LEVEL_SOURCE = "README.md (Study design in brief) and EXPERIMENTAL_PROTOCOL.md"

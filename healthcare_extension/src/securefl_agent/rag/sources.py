"""Approved knowledge sources, read only through the Stage 2 sandbox.

Ingested:
* documents: the approved project Markdown documents (root files and research/*.md);
* release tables: the four release CSVs (one passage per row);
* analysis tables: selected reports/protocol_v2 CSVs (one passage per row).

Never ingested: dataset bytes, .env files, .git, virtual environments, source code,
per-round diagnostics and any path outside the sandbox allow-list. Per-run records are
represented by their FINAL_RESULTS.csv row, which names the run folder.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from ..errors import AccessDenied, DataInvalid, DataUnavailable
from ..sandbox import RELEASE_TABLES, ProjectSandbox

SourceKind = Literal["document", "release_table", "analysis_table"]

TABLE_DESCRIPTIONS: dict[str, str] = {
    "FINAL_RESULTS.csv": "Release table: final test and validation metrics of one federated "
                         "learning run (one row per run, all protocol-v2 experiments)",
    "AGGREGATOR_COMPARISON.csv": "Release table: confirmatory seed-paired comparison of two "
                                 "aggregation rules (accuracy difference, effect size, exact and "
                                 "Holm-corrected p-values)",
    "ATTACK_ANALYSIS.csv": "Release table: accuracy and macro-F1 of an aggregator under an attack "
                           "and its degradation versus its own clean runs",
    "CLIENT_SELECTION_ANALYSIS.csv": "Release table: how often robust aggregators selected "
                                     "malicious client updates, and update norms",
    "reports/protocol_v2/cell_summary.csv": "Analysis table: descriptive statistics of final "
                                            "accuracy, macro-F1 and loss per experiment cell",
    "reports/protocol_v2/confirmatory_tests.csv": "Analysis table: the 12 confirmatory paired "
                                                  "contrasts with Holm correction",
    "reports/protocol_v2/attack_impact.csv": "Analysis table: attack impact (clean minus attacked, "
                                             "paired by seed) per aggregator and metric",
    "reports/protocol_v2/exploratory_noniid_tests.csv": "Analysis table: exploratory non-IID "
                                                        "paired comparisons",
    "reports/protocol_v2/pairs_summary.csv": "Analysis table: C1/C2 counterfactual pair "
                                             "summaries measuring attacker influence",
    "reports/protocol_v2/selection_summary.csv": "Analysis table: malicious-update selection "
                                                 "counts by aggregator and attack",
    "reports/protocol_v2/krum_identical_selection_check.csv": "Analysis table: check that Krum "
                                                              "selected identical clients across "
                                                              "attacks",
    "reports/protocol_v2/reproducibility_check.csv": "Analysis table: bitwise reproducibility "
                                                     "re-run comparisons",
}
ANALYSIS_TABLES = tuple(p for p in TABLE_DESCRIPTIONS if p.startswith("reports/"))


@dataclass(frozen=True)
class SourceFile:
    path: str
    kind: SourceKind
    sha256: str
    text: str


@dataclass(frozen=True)
class SourceProblem:
    path: str
    error: str


def approved_source_paths(sandbox: ProjectSandbox) -> list[tuple[str, SourceKind]]:
    paths: list[tuple[str, SourceKind]] = [(p, "document") for p in sandbox.list_documents()]
    paths += [(p, "release_table") for p in RELEASE_TABLES if sandbox.exists(p)]
    paths += [(p, "analysis_table") for p in ANALYSIS_TABLES if sandbox.exists(p)]
    return paths


def load_sources(sandbox: ProjectSandbox) -> tuple[list[SourceFile], list[SourceProblem]]:
    """Read every approved source; unreadable ones are reported, not fatal."""
    sources, problems = [], []
    for path, kind in approved_source_paths(sandbox):
        try:
            text = sandbox.read_text(path)
            sources.append(SourceFile(path, kind, sandbox.sha256(path), text))
        except (DataInvalid, DataUnavailable, AccessDenied) as exc:
            problems.append(SourceProblem(path, str(exc)))
    return sources, problems

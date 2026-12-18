"""The read-only research tools (11 from Stage 2 + knowledge search) and the registry factory."""

from __future__ import annotations

from ..audit import AuditLog
from ..config import Settings, load_settings
from ..sandbox import ProjectSandbox
from .analysis import (
    CompareInput,
    ExperimentResultsInput,
    MaliciousImpactInput,
    ModelMetricsInput,
    SummaryInput,
    analyse_malicious_client_impact,
    analyse_model_metrics,
    compare_aggregation_algorithms,
    generate_experiment_summary,
    get_experiment_results,
)
from .base import ToolRegistry, ToolResult, ToolSpec
from .configs import (
    ProposeInput,
    ValidateInput,
    propose_experiment_configuration,
    validate_experiment_configuration,
)
from .documents import (
    LogSearchInput,
    RetrieveInput,
    retrieve_research_documents,
    search_experiment_logs,
)
from .knowledge import KnowledgeSearchInput, search_knowledge_base
from .report import ReportInput, generate_research_report
from .status import StatusInput, get_project_status

TOOL_SPECS: tuple[ToolSpec, ...] = (
    ToolSpec("get_project_status",
             "Release run inventory, dataset, independent-verification and reproducibility "
             "status, and the original project's provenance gate.",
             StatusInput, get_project_status),
    ToolSpec("get_experiment_results",
             "Per-run final metrics from FINAL_RESULTS.csv, filtered by experiment, aggregator, "
             "attack, partition, seed or run; optionally the run's summary record.",
             ExperimentResultsInput, get_experiment_results),
    ToolSpec("compare_aggregation_algorithms",
             "Seed-paired comparison of FedAvg, Krum and Multi-Krum (accuracy or macro-F1) with "
             "effect sizes and exact permutation p-values; cross-checks the confirmatory table.",
             CompareInput, compare_aggregation_algorithms),
    ToolSpec("analyse_model_metrics",
             "Round-by-round accuracy and macro-F1 of one run: convergence, drops, anomalies, "
             "consistency with the release table and degradation vs its matched clean run.",
             ModelMetricsInput, analyse_model_metrics),
    ToolSpec("analyse_malicious_client_impact",
             "Accuracy/macro-F1 impact of an attack per aggregator vs clean runs; optional, "
             "clearly labelled evaluation-only selection of malicious clients.",
             MaliciousImpactInput, analyse_malicious_client_impact),
    ToolSpec("retrieve_research_documents",
             "Search the approved project documents; returns verbatim sections with "
             "file and line citations.",
             RetrieveInput, retrieve_research_documents),
    ToolSpec("search_experiment_logs",
             "Literal text search in the campaign run log, console log, not-completed list and "
             "reproducibility check, with line citations.",
             LogSearchInput, search_experiment_logs),
    ToolSpec("generate_experiment_summary",
             "Evidence-based summary of one experiment: per-cell statistics, findings, "
             "suspicious-pattern flags and a consistency check against the analysis tables.",
             SummaryInput, generate_experiment_summary),
    ToolSpec("propose_experiment_configuration",
             "Build a proposed run config from a release template; validated, returned only, "
             "never saved or executed.",
             ProposeInput, propose_experiment_configuration),
    ToolSpec("validate_experiment_configuration",
             "Validate a run config with the original validator plus Krum feasibility, "
             "threat-model, output-location and protocol-comparability checks.",
             ValidateInput, validate_experiment_configuration),
    ToolSpec("generate_research_report",
             "Markdown or JSON research report from recorded results with a sources table; "
             "returned only, not written.",
             ReportInput, generate_research_report),
    ToolSpec("search_knowledge_base",
             "Hybrid (BM25 + local embedding) search over the indexed project documents and "
             "result tables; verbatim passages with path, line range, SHA-256 and chunk id. "
             "Returns evidence_found=false when nothing meets the relevance threshold.",
             KnowledgeSearchInput, search_knowledge_base),
)


def build_registry(settings: Settings | None = None) -> ToolRegistry:
    settings = settings or load_settings()
    sandbox = ProjectSandbox(settings.project_root)
    audit = AuditLog(settings.data_dir / "audit" / "tool_calls.jsonl")
    from ..rag.engine import RagEngine

    rag = RagEngine(settings, sandbox=sandbox)
    registry = ToolRegistry(sandbox, audit, services={"rag": rag})
    for spec in TOOL_SPECS:
        registry.register(spec)
    return registry


__all__ = ["TOOL_SPECS", "ToolRegistry", "ToolResult", "build_registry"]

"""Project status: release run inventory, verification state and provenance gate."""

from __future__ import annotations

from collections import Counter
from typing import Any

from ..errors import AgentError
from ..original import load_original_module
from .base import ToolContext, ToolInput


class StatusInput(ToolInput):
    include_provenance_check: bool = True


def get_project_status(ctx: ToolContext, p: StatusInput) -> dict[str, Any]:
    rows = ctx.data.final_results()
    out: dict[str, Any] = {
        "release_runs": {
            "total": len(rows),
            "by_experiment": dict(sorted(Counter(r.experiment for r in rows).items())),
            "by_result_root": dict(sorted(Counter(r.result_root for r in rows).items())),
            "source": "FINAL_RESULTS.csv",
        },
    }
    def optional(label: str, func) -> None:
        try:
            out[label] = func()
        except AgentError as exc:
            out[label] = {"available": False, "error": str(exc)}
            ctx.warnings.append(f"{label}: {exc}")

    def dataset() -> dict[str, Any]:
        first = rows[0]
        summary = ctx.data.run_summary(first)
        return {
            "name": summary.get("dataset"),
            "source": f"{first.run_dir}/summary.json",
            "note": "Simulated federated clients on a public benchmark; no clinical data.",
        }

    optional("dataset", dataset)

    def verification() -> dict[str, Any]:
        report = ctx.data.json_file("reports/FINAL_INDEPENDENT_VERIFICATION.json")
        checks = report.get("checks", {}) if isinstance(report, dict) else {}
        return {
            "all_passed": report.get("all_passed"),
            "runs_checked": report.get("runs_checked"),
            "checks": {k: {"passed": v.get("passed"), "detail": v.get("detail")}
                       for k, v in checks.items() if isinstance(v, dict)},
            "source": "reports/FINAL_INDEPENDENT_VERIFICATION.json",
        }

    def campaign() -> dict[str, Any]:
        log = ctx.data.csv_table("reports/protocol_v2/run_log.csv", ("item", "status"))
        not_done = ctx.data.csv_table("reports/protocol_v2/runs_not_completed.csv")
        repro = ctx.data.csv_table("reports/protocol_v2/reproducibility_check.csv",
                                   ("run", "all_round_hashes_identical"))
        return {
            "run_log_status_counts": dict(Counter(r["status"] for r in log.rows)),
            "run_log_entries_with_error": sum(1 for r in log.rows if r.get("error", "").strip()),
            "runs_not_completed": len(not_done.rows),
            "reproducibility_reruns": len(repro.rows),
            "reproducibility_all_hashes_identical": all(
                r["all_round_hashes_identical"] == "True" for r in repro.rows),
            "sources": [log.path, not_done.path, repro.path],
        }

    def manifest() -> dict[str, Any]:
        data = ctx.data.json_file("reports/SOURCE_REVISION_MANIFEST.json")
        return {"source_revision": data.get("source_revision"),
                "aggregate_sha256": data.get("aggregate_sha256"),
                "file_count": len(data.get("files", [])),
                "source": "reports/SOURCE_REVISION_MANIFEST.json"}

    optional("independent_verification", verification)
    optional("campaign", campaign)
    optional("source_manifest", manifest)

    if p.include_provenance_check:
        provenance = load_original_module(ctx.sandbox.root, "provenance")
        result = provenance.verify_source_manifest(ctx.sandbox.root)
        out["provenance_gate"] = {
            "valid": result.get("valid"),
            "file_count": result.get("file_count"),
            "errors": result.get("errors"),
            "changed_files": len(result.get("changed_files", [])),
            "missing_files": len(result.get("missing_files", [])),
            "unexpected_files": len(result.get("unexpected_files", [])),
            "method": "original securefl.provenance.verify_source_manifest, run read-only "
                      "in-process (it hashes the source tree; it writes nothing)",
        }
        if not result.get("valid"):
            ctx.warnings.append("The original project's provenance gate is NOT valid: new runs "
                                "would refuse to start.")
    ctx.notes.append("Historical results/ runs are excluded; no claim rests on them "
                     "(PROJECT_COMPLETION_AUDIT.md, C-3).")
    return out

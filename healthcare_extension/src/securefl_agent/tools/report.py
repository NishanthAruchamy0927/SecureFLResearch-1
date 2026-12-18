"""Research report generation from recorded results only (returned, not written)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from ..sandbox import active_sources
from .analysis import (
    CompareInput,
    MaliciousImpactInput,
    SummaryInput,
    analyse_malicious_client_impact,
    compare_aggregation_algorithms,
    generate_experiment_summary,
)
from .base import ToolContext, ToolInput
from .status import StatusInput, get_project_status
from .types import Experiment

Section = Literal["status", "summary", "comparison", "attack_impact", "limitations", "provenance"]
DISCLAIMER = (
    "Research prototype output generated from recorded SecureFLResearch simulation results "
    "(MNIST, simulated clients). It is not clinical evidence, has not been clinically validated "
    "and must not be used for diagnosis or care decisions."
)


class ReportInput(ToolInput):
    experiments: list[Experiment] = Field(default_factory=lambda: ["E1-4_iid"], min_length=1,
                                          max_length=6)
    sections: list[Section] = Field(
        default_factory=lambda: ["status", "summary", "comparison", "attack_impact",
                                 "limitations", "provenance"], min_length=1, max_length=6)
    include_client_selection: bool = Field(
        default=False, description="Include evaluation-only ground-truth selection tables")
    format: Literal["markdown", "json"] = "markdown"
    title: str = Field(default="SecureFLResearch research report", min_length=3, max_length=120)


def _fmt(value: Any, digits: int = 2) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}"


def generate_research_report(ctx: ToolContext, p: ReportInput) -> dict[str, Any]:
    sections = list(dict.fromkeys(p.sections))
    experiments = list(dict.fromkeys(p.experiments))
    parts: dict[str, Any] = {}
    md: list[str] = [f"# {p.title}", "", f"> {DISCLAIMER}", ""]

    if "status" in sections:
        status = get_project_status(ctx, StatusInput(include_provenance_check=False))
        parts["status"] = status
        md += ["## Project status", "",
               (f"- Release runs: {status['release_runs']['total']} "
               f"({', '.join(f'{k}: {v}' for k, v in status['release_runs']['by_experiment'].items())}) "
               "— `FINAL_RESULTS.csv`"),
               (f"- Dataset: {status['dataset'].get('name', 'not available')} — "
               f"`{status['dataset'].get('source', status['dataset'].get('error'))}`")]
        ver = status.get("independent_verification", {})
        if "all_passed" in ver:
            md.append(f"- Independent verification: all passed = {ver['all_passed']}, runs "
                      f"checked = {ver['runs_checked']} — `{ver['source']}`")
        md.append("")

    for exp in experiments:
        if "summary" in sections:
            summary = generate_experiment_summary(ctx, SummaryInput(experiment=exp))
            parts.setdefault("summaries", {})[exp] = summary
            md += [f"## {exp}: summary", "", f"Evidence level: {summary['evidence_level']}.", "",
                   ("| Attack | Malicious | Condition | Arm | n | Accuracy % (mean ± SD) | "
                   "Macro-F1 % (mean) | Source (first run) |"),
                   "|---|---|---|---|---|---|---|---|"]
            for c in summary["cells"]:
                md.append(f"| {c['attack']} | {c['n_malicious_configured']} | "
                          f"{c['counterfactual_condition'] or '—'} | {c['arm']} | {c['n_seeds']} | "
                          f"{_fmt(c['accuracy_mean_pct'])} ± {_fmt(c['accuracy_sd_pct'])} | "
                          f"{_fmt(c['macro_f1_mean_pct'])} | `{c['sources'][0]}` |")
            md += ["", "Findings (descriptive, recomputed from the recorded runs):", ""]
            md += [f"- {f['statement']} — `{f['sources'][0]}`" for f in summary["findings"]]
            cons = summary["consistency"]
            md += ["", (f"Consistency check against `{cons.get('against', 'cell_summary.csv')}`: "
                       f"{cons['checked']} cells checked, {len(cons['mismatches'])} mismatches."), ""]

        if "comparison" in sections:
            comp = compare_aggregation_algorithms(ctx, CompareInput(experiment=exp))
            parts.setdefault("comparisons", {})[exp] = comp
            md += [f"## {exp}: aggregator comparison (accuracy)", "",
                   ("| Attack | Malicious | Condition | Contrast | n | Mean diff (pp) | d_z | "
                   "p (exact) |"), "|---|---|---|---|---|---|---|---|"]
            for g in comp["groups"]:
                for c in g["contrasts"]:
                    md.append(f"| {g['attack']} | {g['n_malicious_configured']} | "
                              f"{g['counterfactual_condition'] or '—'} | {c['contrast']} | {c['n']} | "
                              f"{_fmt(c.get('mean_diff_pp'), 3)} | {_fmt(c.get('cohens_dz'), 3)} | "
                              f"{_fmt(c.get('p_exact_signflip'), 6)} |")
            if "release_cross_check" in comp:
                cc = comp["release_cross_check"]
                ok = sum(1 for c in cc["checks"] if c["matches"])
                md += ["", (f"Cross-check with `AGGREGATOR_COMPARISON.csv`: {ok}/{len(cc['checks'])} "
                           "contrasts match (Holm-corrected over the 12 confirmatory contrasts).")]
            else:
                md += ["", "p-values here are exploratory and not adjusted for multiplicity."]
            md.append("")

        if "attack_impact" in sections:
            for attack in ("scale", "sign_flip", "label_flip"):
                try:
                    impact = analyse_malicious_client_impact(ctx, MaliciousImpactInput(
                        experiment=exp, attack=attack,
                        evaluation_only_ground_truth=p.include_client_selection))
                except Exception as exc:  # noqa: BLE001 - a missing attack is reported, not fatal
                    ctx.notes.append(f"{exp}/{attack}: impact not available ({exc})")
                    continue
                parts.setdefault("attack_impact", {}).setdefault(exp, {})[attack] = impact
                md += [f"### {exp}: {attack} impact", "", impact["attack_explanation"] +
                       " *(generated explanation)*", ""]
                for e in impact["impact"]:
                    deg = e.get("degradation_vs_clean_pp", {}).get("accuracy", {})
                    md.append(f"- {e['arm']} (malicious={e['n_malicious_configured']}, f_assumed="
                              f"{e['f_assumed_given_to_aggregator']}): attacked accuracy "
                              f"{_fmt(e['attacked']['accuracy_mean_pct'])}%"
                              + (f", degradation vs clean {_fmt(deg.get('mean_diff_pp'), 3)} pp "
                                 f"(n={deg.get('n')})" if deg else "")
                              + f" — `{e['attacked']['sources'][0]}`")
                if p.include_client_selection and impact.get("client_selection"):
                    md += ["", f"*{impact['client_selection']['label']}*", ""]
                    for c in impact["client_selection"]["cells"]:
                        md.append(f"- {c['aggregator']} m={c['m']} fraction={c['malicious_fraction']}: "
                                  f"{c['malicious_selections']}/{c['selections']} selections "
                                  f"malicious — `{c['source']}`")
                md.append("")

    if "limitations" in sections:
        text = ctx.sandbox.read_text("LIMITATIONS.md")
        parts["limitations"] = {"source": "LIMITATIONS.md", "text": text}
        body = [line for line in text.splitlines() if not line.startswith("# ")]
        md += ["## Limitations (verbatim from `LIMITATIONS.md`)", "", *body, "",
               ("Additional limitation of this report: it summarises recorded MNIST simulations "
               "only; nothing here transfers to clinical data without new, approved studies."), ""]

    if "provenance" in sections:
        md += ["## Sources", "",
               ("Every number above was read from or recomputed from these files of the original "
               "project. SHA-256 values identify the exact bytes used."), ""]
        used = active_sources()
        parts["provenance"] = [{"path": k, "sha256": v} for k, v in sorted(used.items())]
        md += ["| File | SHA-256 |", "|---|---|"]
        md += [f"| `{k}` | `{v}` |" for k, v in sorted(used.items())]
        md.append("")

    return {"format": p.format, "title": p.title, "disclaimer": DISCLAIMER,
            "markdown": "\n".join(md) if p.format == "markdown" else None,
            "content": parts if p.format == "json" else None,
            "status": "returned to the caller only; not written to disk"}

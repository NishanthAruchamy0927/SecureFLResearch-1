from __future__ import annotations

import csv
import importlib.metadata
import io
import json
import math
import os
import platform
import re
import subprocess
import sys
import threading
import time
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from securefl.aggregators.aggregation import check_krum_feasibility
from securefl.validation import validate_config

ROOT = Path(__file__).resolve().parents[2]
CONFIGS = ROOT / "configs"
RESULT_ROOTS = (
    (ROOT / "results", "historical"),
    (ROOT / "results_pilot", "pilot"),
    (ROOT / "results_smoke", "smoke"),
    (ROOT / "results_pilot_mk_m6", "pilot"),
    (ROOT / "results_v2", "protocol_v2"),
    (ROOT / "results_v2_pairs", "protocol_v2_pairs"),
    (ROOT / "results_v2_sensitivity", "protocol_v2_sensitivity"),
    (ROOT / "results_v2_repro", "protocol_v2_repro"),
    (ROOT / "results_api", "interactive"),
)
REPORT_FILES = {
    "protocol-v2": ("Experimental protocol v2.0 (frozen)", ROOT / "EXPERIMENTAL_PROTOCOL.md"),
    "results-analysis": ("Results analysis (protocol v2)", ROOT / "RESULTS_ANALYSIS.md"),
    "completion-audit": ("Project completion audit", ROOT / "PROJECT_COMPLETION_AUDIT.md"),
    "final-verification-report": ("Final verification report", ROOT / "FINAL_VERIFICATION_REPORT.md"),
    "research-paper": ("Research paper", ROOT / "FINAL_RESEARCH_PAPER.md"),
    "final-statistical-analysis": ("Final statistical analysis", ROOT / "FINAL_STATISTICAL_ANALYSIS.md"),
    "research-findings": ("Research findings", ROOT / "RESEARCH_FINDINGS.md"),
    "methodology": ("Methodology", ROOT / "METHODOLOGY.md"),
    "system-architecture": ("System architecture", ROOT / "SYSTEM_ARCHITECTURE.md"),
    "limitations": ("Limitations", ROOT / "LIMITATIONS.md"),
    "reproducibility": ("Reproducibility", ROOT / "REPRODUCIBILITY.md"),
    "installation": ("Installation", ROOT / "INSTALLATION.md"),
    "contributing": ("Contributing", ROOT / "CONTRIBUTING.md"),
    "execution-log": ("Project execution log", ROOT / "PROJECT_EXECUTION_LOG.md"),
    "reproducibility-guide": ("Reproducibility guide", ROOT / "REPRODUCIBILITY_GUIDE.md"),
    "api-documentation": ("API documentation", ROOT / "API_DOCUMENTATION.md"),
    "changelog": ("Changelog", ROOT / "CHANGELOG.md"),
    "experimental-protocol": ("Experimental protocol v1.1 (superseded draft)", ROOT / "research" / "EXPERIMENTAL_PROTOCOL.md"),
    "multi-krum-decision": ("Multi-Krum parameter decision", ROOT / "MULTI_KRUM_PARAMETER_DECISION.md"),
    "pilot-reconciliation": ("Pilot reconciliation", ROOT / "reports" / "PILOT_RECONCILIATION.md"),
    "pilot-m6-validation": ("Multi-Krum m=6 pre-run validation", ROOT / "reports" / "PILOT_MK_M6_PRE-RUN_VALIDATION.md"),
    "statistical-analysis": ("Statistical analysis", ROOT / "reports" / "STATISTICAL_ANALYSIS.md"),
    "testing-reproducibility": ("Testing and reproducibility", ROOT / "reports" / "TESTING_AND_REPRODUCIBILITY.md"),
    "staged-experiment-plan": ("Staged experiment plan", ROOT / "reports" / "STAGED_EXPERIMENT_PLAN.md"),
    "literature-review": ("Literature review", ROOT / "research" / "LITERATURE_REVIEW.md"),
    "related-work": ("Related work", ROOT / "research" / "RELATED_WORK.md"),
    "novelty-assessment": ("Novelty assessment", ROOT / "research" / "NOVELTY_ASSESSMENT.md"),
    "dataset-hashes": ("Dataset SHA-256 manifest", ROOT / "reports" / "DATASET_SHA256SUMS.txt"),
    "source-manifest": ("Source revision manifest", ROOT / "reports" / "SOURCE_REVISION_MANIFEST.json"),
}

app = FastAPI(title="SecureFLResearch API", version="0.2.0")
cors_origins = [
    origin.strip()
    for origin in os.getenv(
        "SECUREFL_CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

_runs: dict[str, dict[str, Any]] = {}
_run_lock = threading.Lock()
_run_execution_lock = threading.Lock()
_summary_cache_lock = threading.Lock()
_summary_cache_expiry = 0.0
_summary_cache_rows: list[dict[str, Any]] = []


class ExperimentRequest(BaseModel):
    config: str = Field(..., min_length=1)


def _safe_config_path(name: str) -> Path:
    if not name or Path(name).is_absolute():
        raise HTTPException(status_code=400, detail="Invalid configuration name")
    path = (CONFIGS / name).resolve()
    if not path.is_relative_to(CONFIGS.resolve()) or path.suffix.lower() not in {".yaml", ".yml"}:
        raise HTTPException(status_code=400, detail="Invalid configuration name")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Configuration not found")
    return path


@lru_cache(maxsize=1)
def _config_index() -> dict[str, tuple[str, dict[str, Any]]]:
    index: dict[str, tuple[str, dict[str, Any]]] = {}
    for path in CONFIGS.rglob("*.yaml"):
        if not path.resolve().is_relative_to(CONFIGS.resolve()):
            continue
        try:
            config = yaml.safe_load(path.read_text(encoding="utf-8-sig")) or {}
        except (OSError, yaml.YAMLError):
            continue
        if not isinstance(config, dict):
            continue
        run = config.get("run")
        if isinstance(run, dict) and isinstance(run.get("name"), str):
            index[run["name"]] = (path.relative_to(CONFIGS).as_posix(), config)
    return index


def _config_by_run_name(name: str) -> tuple[str | None, dict[str, Any] | None]:
    return _config_index().get(name, (None, None))


def _run_readiness(config: dict[str, Any]) -> tuple[bool, str | None, Path | None]:
    run = config.get("run")
    if not isinstance(run, dict):
        return False, "Configuration is missing a run section", None
    run_name = run.get("name")
    output_name = run.get("output_dir")
    if not isinstance(run_name, str) or not run_name or Path(run_name).name != run_name:
        return False, "Run name must be a single safe path component", None
    if not isinstance(output_name, str) or not output_name:
        return False, "Configuration is missing a valid output directory", None
    output_root = (ROOT / output_name).resolve()
    if output_root.parent != ROOT or output_root == ROOT:
        return False, "Output directory must be a direct child of the project root", None

    federation = config.get("federation", {})
    if not isinstance(federation, dict):
        return False, "Federation settings must be a mapping", None
    aggregator = federation.get("aggregator")
    if aggregator in {"krum", "multi_krum"}:
        try:
            check_krum_feasibility(
                int(federation.get("clients_per_round", 0)),
                federation.get("f_assumed", 0),
                multi=aggregator == "multi_krum",
                m=federation.get("m"),
            )
        except (TypeError, ValueError) as exc:
            return False, f"Invalid {aggregator} configuration: {exc}", None

    destination = output_root / run_name
    if destination.exists():
        return False, f"Output already exists; refusing to overwrite {destination.relative_to(ROOT)}", destination
    if not output_root.exists():
        return True, None, destination
    if not output_root.is_dir():
        return False, "Output path exists and is not a directory", destination
    return True, None, destination


def _read_yaml(path: Path) -> dict[str, Any]:
    try:
        value = yaml.safe_load(path.read_text(encoding="utf-8-sig")) or {}
    except (OSError, yaml.YAMLError):
        return {}
    return value if isinstance(value, dict) else {}


def _safe_result_dirs() -> list[tuple[Path, str]]:
    directories: list[tuple[Path, str]] = []
    for root, label in RESULT_ROOTS:
        if not root.is_dir():
            continue
        resolved_root = root.resolve()
        for metrics_path in root.glob("*/metrics.csv"):
            run_dir = metrics_path.parent
            if run_dir.resolve().parent == resolved_root:
                directories.append((run_dir, label))
    return sorted(directories, key=lambda item: (item[0].name, item[1]), reverse=True)


def _last_evaluation(path: Path) -> dict[str, str] | None:
    if not path.is_file():
        return None
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    evaluations = [row for row in rows if row.get("accuracy") and row.get("macro_f1")]
    return evaluations[-1] if evaluations else None


def _build_experiment_summaries() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    known_names: set[str] = set()
    for run_dir, evidence_class in _safe_result_dirs():
        summary_path = run_dir / "summary.json"
        summary: dict[str, Any] = {}
        if summary_path.is_file():
            try:
                parsed = json.loads(summary_path.read_text(encoding="utf-8"))
                summary = parsed if isinstance(parsed, dict) else {}
            except (OSError, json.JSONDecodeError):
                summary = {}
        config_name, config = _config_by_run_name(run_dir.name)
        final = _last_evaluation(run_dir / "metrics.csv")
        attack = summary.get("attack_type")
        if not attack and config:
            attack = config.get("attack", {}).get("type")
        if not attack:
            attack = "clean" if "clean" in run_dir.name or "none" in run_dir.name else "unknown"
        federation = config.get("federation", {}) if config else {}
        run = config.get("run", {}) if config else {}
        training = config.get("training", {}) if config else {}
        rows.append({
            "name": run_dir.name,
            "status": "completed" if final is not None else "completed_without_metrics",
            "seed": summary.get("seed", run.get("seed")),
            "dataset": summary.get("dataset") or (config.get("data", {}).get("name") if config else None),
            "partition": summary.get("partition") or (config.get("data", {}).get("partition") if config else None),
            "aggregator": summary.get("aggregator", federation.get("aggregator", "")),
            "attack": attack,
            "accuracy": float(final["accuracy"]) if final else None,
            "macro_f1": float(final["macro_f1"]) if final else None,
            "malicious_clients": summary.get("malicious_clients", []),
            "evidence_class": evidence_class,
            "output_reference": run_dir.relative_to(ROOT).as_posix(),
            "config_reference": config_name,
            "multi_krum_m": federation.get("m", summary.get("m")),
            "f_assumed": federation.get("f_assumed", summary.get("assumed_byzantine_count")),
            "rounds": training.get("rounds"),
            "started_at_utc": summary.get("started_at_utc"),
            "finished_at_utc": summary.get("finished_at_utc"),
            "runtime_seconds": summary.get("runtime_seconds"),
            "source_sha256": summary.get("source_sha256"),
            "config_sha256": summary.get("config_sha256"),
        })
        known_names.add(run_dir.name)

    log_path = ROOT / "reports" / "PILOT_RUN_LOG.csv"
    if log_path.is_file():
        with log_path.open(encoding="utf-8-sig", newline="") as handle:
            for attempt in csv.DictReader(handle):
                if int(attempt.get("return_code") or 0) == 0:
                    continue
                config_name = attempt.get("config", "")
                run_name = Path(config_name).stem
                if not run_name or run_name in known_names:
                    continue
                relative_config, config = _config_by_run_name(run_name)
                federation = config.get("federation", {}) if config else {}
                run = config.get("run", {}) if config else {}
                attack = config.get("attack", {}) if config else {}
                data = config.get("data", {}) if config else {}
                rows.append({
                    "name": run_name,
                    "status": "failed",
                    "seed": run.get("seed"),
                    "dataset": data.get("name"),
                    "partition": data.get("partition"),
                    "aggregator": federation.get("aggregator", ""),
                    "attack": attack.get("type", "unknown"),
                    "accuracy": None,
                    "macro_f1": None,
                    "malicious_clients": [],
                    "evidence_class": "pilot",
                    "output_reference": None,
                    "config_reference": relative_config,
                    "multi_krum_m": federation.get("m"),
                    "f_assumed": federation.get("f_assumed"),
                    "rounds": config.get("training", {}).get("rounds") if config else None,
                    "started_at_utc": attempt.get("started_at_utc"),
                    "finished_at_utc": None,
                    "runtime_seconds": float(attempt.get("runtime_seconds", 0) or 0),
                    "source_sha256": None,
                    "config_sha256": None,
                    "error": attempt.get("output"),
                })
                known_names.add(run_name)
    return sorted(rows, key=lambda item: item.get("finished_at_utc") or item.get("started_at_utc") or "", reverse=True)


def _experiment_summaries() -> list[dict[str, Any]]:
    global _summary_cache_expiry, _summary_cache_rows
    with _summary_cache_lock:
        now = time.monotonic()
        if now >= _summary_cache_expiry:
            _summary_cache_rows = _build_experiment_summaries()
            _summary_cache_expiry = now + 1.5
        return [row.copy() for row in _summary_cache_rows]


def _session_runs() -> list[dict[str, Any]]:
    with _run_lock:
        return [
            {key: value for key, value in state.items() if key != "process"}
            for state in _runs.values()
        ]


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "root": str(ROOT)}


@app.get("/api/overview")
def overview() -> dict[str, Any]:
    experiments = _experiment_summaries()
    session_runs = _session_runs()
    completed = sum(item["status"] == "completed" for item in experiments)
    failed = sum(item["status"] == "failed" for item in experiments)
    pending = sum(item["status"] in {"queued", "running"} for item in session_runs)
    return {
        "total_experiments": len(experiments) + pending,
        "completed_experiments": completed,
        "failed_experiments": failed,
        "pending_experiments": pending,
        "available_aggregators": sorted({item["aggregator"] for item in experiments if item["aggregator"]}),
        "attack_scenarios": sorted({item["attack"] for item in experiments if item["attack"]}),
        "datasets": sorted({item["dataset"] for item in experiments if item["dataset"]}),
        "latest_experiment": experiments[0] if experiments else None,
        "recent_experiments": experiments[:8],
    }


@app.get("/api/experiments")
def experiments(
    q: str | None = None,
    status: str | None = None,
    aggregator: str | None = None,
    seed: int | None = None,
    attack: str | None = None,
    dataset: str | None = None,
    evidence_class: str | None = None,
) -> list[dict[str, Any]]:
    rows = _experiment_summaries()
    if q:
        needle = q.lower()
        rows = [row for row in rows if needle in json.dumps(row).lower()]
    for field, selected in (
        ("status", status),
        ("aggregator", aggregator),
        ("seed", seed),
        ("attack", attack),
        ("dataset", dataset),
        ("evidence_class", evidence_class),
    ):
        if selected is not None:
            rows = [row for row in rows if row.get(field) == selected]
    return rows


def _find_result_dir(name: str) -> Path | None:
    if not name or Path(name).name != name or name in {".", ".."}:
        raise HTTPException(status_code=400, detail="Invalid experiment name")
    for root, _ in RESULT_ROOTS:
        candidate = root / name
        if candidate.resolve().parent == root.resolve() and (candidate / "metrics.csv").is_file():
            return candidate
    return None


@app.get("/api/experiments/{name}")
def experiment_detail(name: str) -> dict[str, Any]:
    run_dir = _find_result_dir(name)
    if run_dir is None:
        failed = next(
            (item for item in _experiment_summaries() if item["name"] == name and item["status"] == "failed"),
            None,
        )
        if failed is None:
            raise HTTPException(status_code=404, detail="Experiment not found")
        _, config = _config_by_run_name(name)
        return {
            "summary": {
                "run_name": name,
                "seed": failed["seed"],
                "dataset": failed["dataset"],
                "partition": failed["partition"],
                "aggregator": failed["aggregator"],
                "attack_type": failed["attack"],
                "started_at_utc": failed["started_at_utc"],
                "runtime_seconds": failed["runtime_seconds"],
                "status": "failed",
                "error": failed.get("error"),
            },
            "metrics": [],
            "config": config,
            "config_reference": failed["config_reference"],
            "output_reference": "",
            "evidence_class": failed["evidence_class"],
        }
    summary_path = run_dir / "summary.json"
    try:
        summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.is_file() else {}
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=500, detail="Experiment summary is invalid") from exc
    with (run_dir / "metrics.csv").open(encoding="utf-8-sig", newline="") as handle:
        metrics = list(csv.DictReader(handle))
    config_reference, config = _config_by_run_name(name)
    evidence_class = next((label for root, label in RESULT_ROOTS if run_dir.parent == root), "unknown")
    return {
        "summary": summary,
        "metrics": metrics,
        "config": config,
        "config_reference": config_reference,
        "output_reference": run_dir.relative_to(ROOT).as_posix(),
        "evidence_class": evidence_class,
    }


@app.get("/api/experiments/{name}/clients")
def experiment_clients(name: str) -> dict[str, Any]:
    run_dir = _find_result_dir(name)
    if run_dir is None:
        failed = next(
            (item for item in _experiment_summaries() if item["name"] == name and item["status"] == "failed"),
            None,
        )
        if failed is not None:
            return {
                "clients": [],
                "selections": [],
                "aggregator": failed["aggregator"],
                "actual_malicious_fraction": None,
                "assumed_byzantine_count": failed["f_assumed"],
                "scores_available": False,
                "rejected_clients_available": False,
                "counterfactual_available": False,
                "selection_available": False,
            }
        raise HTTPException(status_code=404, detail="Experiment not found")
    summary_path = run_dir / "summary.json"
    try:
        summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.is_file() else {}
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=500, detail="Experiment summary is invalid") from exc
    malicious = set(summary.get("malicious_clients", []))
    selections: list[dict[str, Any]] = []
    with (run_dir / "metrics.csv").open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            selected_text = row.get("krum_selected_clients", "")
            if not selected_text:
                continue
            try:
                selected = json.loads(selected_text)
            except json.JSONDecodeError:
                continue
            selections.append({
                "round": int(row["round"]),
                "selected": selected,
                "malicious_selected": sorted(malicious.intersection(set(selected))),
            })
    scores: dict[int, dict[str, float]] = {}
    diagnostics_path = run_dir / "round_diagnostics.jsonl"
    if diagnostics_path.is_file():
        for record in _jsonl(diagnostics_path):
            if record.get("krum_scores"):
                scores[int(record["round"])] = record["krum_scores"]
        for item in selections:
            if item["round"] in scores:
                item["krum_scores"] = scores[item["round"]]
    clients = sorted(set(range(summary.get("num_clients", 10))) | malicious)
    return {
        "clients": [
            {
                "client_id": client_id,
                "malicious": client_id in malicious,
                "selected_rounds": [item["round"] for item in selections if client_id in item["selected"]],
            }
            for client_id in clients
        ],
        "selections": selections,
        "aggregator": summary.get("aggregator"),
        "actual_malicious_fraction": summary.get("actual_malicious_fraction"),
        "assumed_byzantine_count": summary.get("assumed_byzantine_count"),
        "scores_available": bool(scores),
        "rejected_clients_available": bool(scores),
        "counterfactual_available": bool(summary.get("shadow_aggregate_hashes"))
        or (run_dir / "counterfactual.jsonl").is_file(),
        "selection_available": bool(selections),
    }


@app.get("/api/configs")
def configs() -> list[dict[str, Any]]:
    result = []
    for path in sorted(CONFIGS.rglob("*.yaml")):
        if not path.resolve().is_relative_to(CONFIGS.resolve()):
            continue
        relative_name = path.relative_to(CONFIGS).as_posix()
        data = _read_yaml(path)
        runnable, reason, destination = _run_readiness(data)
        result.append({
            "name": relative_name,
            "config": data,
            "runnable": runnable,
            "validation_error": reason,
            "output_reference": destination.relative_to(ROOT).as_posix() if destination else None,
        })
    return result


@app.get("/api/analytics")
def analytics() -> dict[str, Any]:
    return {
        "metrics": [
            {
                "name": experiment["name"],
                "aggregator": experiment["aggregator"],
                "attack": experiment["attack"],
                "seed": experiment["seed"],
                "accuracy": experiment["accuracy"],
                "macro_f1": experiment["macro_f1"],
                "evidence_class": experiment["evidence_class"],
                "multi_krum_m": experiment["multi_krum_m"],
                "f_assumed": experiment["f_assumed"],
            }
            for experiment in _experiment_summaries()
            if experiment["accuracy"] is not None and experiment["macro_f1"] is not None
        ]
    }


@app.get("/api/reports")
def reports() -> list[dict[str, Any]]:
    items = []
    for report_id, (title, path) in REPORT_FILES.items():
        if path.is_file():
            items.append({
                "id": report_id,
                "title": title,
                "filename": path.name,
                "size_bytes": path.stat().st_size,
                "kind": path.suffix.lstrip(".") or "text",
            })
    return items


@app.get("/api/reports/{report_id}")
def report_detail(report_id: str) -> dict[str, str]:
    record = REPORT_FILES.get(report_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Report not found")
    title, path = record
    if not path.is_file() or not path.resolve().is_relative_to(ROOT.resolve()):
        raise HTTPException(status_code=404, detail="Report not found")
    return {"id": report_id, "title": title, "content": path.read_text(encoding="utf-8")}


def _metadata_version(package: str) -> str | None:
    try:
        return importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        return None


@app.get("/api/system")
def system_info() -> dict[str, Any]:
    dataset_manifest = ROOT / "reports" / "DATASET_SHA256SUMS.txt"
    source_manifest = ROOT / "reports" / "SOURCE_REVISION_MANIFEST.json"
    requirements_lock = ROOT / "requirements.lock.txt"
    frontend_lock = ROOT / "frontend" / "package-lock.json"
    test_report = ROOT / "reports" / "TESTING_AND_REPRODUCIBILITY.md"
    hash_count = 0
    if dataset_manifest.is_file():
        hash_count = sum(1 for line in dataset_manifest.read_text(encoding="utf-8").splitlines() if line.strip())
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "dependencies": {
            "torch": _metadata_version("torch"),
            "torchvision": _metadata_version("torchvision"),
            "fastapi": _metadata_version("fastapi"),
            "pydantic": _metadata_version("pydantic"),
            "numpy": _metadata_version("numpy"),
        },
        "integrity": {
            "dataset_manifest": dataset_manifest.is_file(),
            "dataset_hash_entries": hash_count,
            "source_manifest": source_manifest.is_file(),
            "python_lockfile": requirements_lock.is_file(),
            "frontend_lockfile": frontend_lock.is_file(),
            "testing_report": test_report.is_file(),
            "frontend_build": (ROOT / "frontend" / "dist" / "index.html").is_file(),
            "m6_config_manifest": (CONFIGS / "pilot_mk_m6" / "manifest.json").is_file(),
        },
    }


@app.get("/api/export/csv")
def export_csv() -> StreamingResponse:
    buffer = io.StringIO()
    rows = _experiment_summaries()
    fieldnames = list(dict.fromkeys(
        key
        for row in rows
        for key in row.keys()
    )) if rows else ["name"]
    writer = csv.DictWriter(buffer, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({key: json.dumps(value) if isinstance(value, (dict, list)) else value
                         for key, value in row.items()})
    buffer.seek(0)
    return StreamingResponse(
        io.StringIO(buffer.getvalue()),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=experiments.csv"},
    )


@app.get("/api/export/json")
def export_json() -> StreamingResponse:
    payload = json.dumps(_experiment_summaries(), indent=2)
    return StreamingResponse(
        io.StringIO(payload),
        media_type="application/json",
        headers={"Content-Disposition": "attachment; filename=experiments.json"},
    )


@app.post("/api/runs")
def start_run(request: ExperimentRequest) -> dict[str, Any]:
    config_path = _safe_config_path(request.config)
    config = _read_yaml(config_path)
    runnable, reason, destination = _run_readiness(config)
    if not runnable:
        raise HTTPException(status_code=409, detail=reason or "Configuration is not runnable")
    return _launch(request.config, config_path, destination)


def _launch(config_label: str, config_path: Path, destination: Path | None,
            extra: dict[str, Any] | None = None) -> dict[str, Any]:
    run_id = uuid.uuid4().hex
    state = {
        "run_id": run_id,
        "status": "queued",
        "config": config_label,
        "run_name": destination.name if destination else None,
        "output_reference": destination.relative_to(ROOT).as_posix() if destination else None,
        "submitted_at_unix": time.time(),
        "log": [],
        "process": None,
        **(extra or {}),
    }
    with _run_lock:
        _runs[run_id] = state

    def worker() -> None:
        if not _run_execution_lock.acquire(blocking=False):
            state["status"] = "failed"
            state["log"].append("Another experiment is already running")
            return
        try:
            if state["status"] == "cancelled":
                return
            state["status"] = "running"
            command = [sys.executable, "-m", "securefl.cli", "run", "--config", str(config_path)]
            process = subprocess.Popen(
                command,
                cwd=ROOT,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
            state["process"] = process
            assert process.stdout is not None
            for line in process.stdout:
                state["log"].append(line.rstrip())
            code = process.wait()
            state["return_code"] = code
            if state["status"] != "cancelled":
                state["status"] = "completed" if code == 0 else "failed"
        except Exception as exc:  # noqa: BLE001 - background thread must record any failure
            state["status"] = "failed"
            state["log"].append(str(exc))
        finally:
            _run_execution_lock.release()

    threading.Thread(target=worker, daemon=True).start()
    return {key: value for key, value in state.items() if key != "process"}


@app.get("/api/runs")
def run_list() -> list[dict[str, Any]]:
    return _session_runs()


@app.get("/api/runs/{run_id}")
def run_status(run_id: str) -> dict[str, Any]:
    with _run_lock:
        state = _runs.get(run_id)
        if state is None:
            raise HTTPException(status_code=404, detail="Run not found")
        return {key: value for key, value in state.items() if key != "process"}


@app.post("/api/runs/{run_id}/cancel")
def cancel_run(run_id: str) -> dict[str, Any]:
    with _run_lock:
        state = _runs.get(run_id)
        if state is None:
            raise HTTPException(status_code=404, detail="Run not found")
        process = state.get("process")
        if process is not None and process.poll() is None:
            process.terminate()
            state["status"] = "cancelled"
        elif state["status"] == "queued":
            state["status"] = "cancelled"
        return {key: value for key, value in state.items() if key != "process"}


# --------------------------------------------------------------------------- v2 additions
ALGORITHMS = {
    "aggregators": [
        {
            "id": "fedavg",
            "name": "FedAvg",
            "reference": "McMahan et al., AISTATS 2017",
            "definition": "Sample-count-weighted mean of the submitted client model states.",
            "formula": "w_{t+1} = sum_i (n_i / n) * w_i",
            "parameters": [],
            "robust": False,
        },
        {
            "id": "krum",
            "name": "Krum",
            "reference": "Blanchard et al., NeurIPS 2017",
            "definition": "Selects the single update whose summed squared L2 distance to its "
                          "n - f - 2 nearest neighbours is smallest.",
            "formula": "score(i) = sum_{j in N_i} ||w_i - w_j||^2, |N_i| = n - f - 2; "
                       "w_{t+1} = w_{argmin score}",
            "parameters": [{"name": "f_assumed", "constraint": "n > 2f + 2"}],
            "robust": True,
        },
        {
            "id": "multi_krum",
            "name": "Multi-Krum",
            "reference": "Blanchard et al., NeurIPS 2017",
            "definition": "Uniform mean of the m updates with the lowest Krum scores.",
            "formula": "w_{t+1} = (1/m) sum_{i in lowest-m scores} w_i",
            "parameters": [
                {"name": "f_assumed", "constraint": "n > 2f + 2"},
                {"name": "m", "constraint": "1 <= m <= n - f - 2"},
            ],
            "robust": True,
        },
        {
            "id": "fedprox",
            "name": "FedProx (local objective)",
            "reference": "Li et al., MLSys 2020",
            "definition": "FedAvg aggregation with a proximal term (mu/2)||w - w_t||^2 added "
                          "to each client's local loss. Not part of protocol v2.",
            "formula": "local loss = CE + (mu/2) ||w - w_t||^2",
            "parameters": [{"name": "mu", "constraint": "mu >= 0"}],
            "robust": False,
        },
    ],
    "attacks": [
        {"id": "none", "name": "Clean", "definition": "No malicious clients.",
         "formula": "-", "in_protocol_v2": True},
        {"id": "scale", "name": "Model scaling (boosting)",
         "definition": "Malicious client submits its honest update multiplied by a factor.",
         "formula": "w_t + s * (w_i - w_t), s = scale_factor (10)", "in_protocol_v2": True},
        {"id": "sign_flip", "name": "Sign flip",
         "definition": "Malicious client submits the negated honest update.",
         "formula": "w_t - (w_i - w_t)", "in_protocol_v2": True},
        {"id": "label_flip", "name": "Targeted label flip",
         "definition": "Malicious client trains on local data whose source-class labels are "
                       "replaced by the target class.",
         "formula": "y = flip_target if y == flip_source (1 -> 7)", "in_protocol_v2": True},
        {"id": "scaled_sign_flip", "name": "Scaled sign flip",
         "definition": "Negated honest update multiplied by scale_factor.",
         "formula": "w_t - s * (w_i - w_t)", "in_protocol_v2": False},
        {"id": "alie", "name": "A Little Is Enough",
         "definition": "Coordinate-wise mean minus z times std of honest updates.",
         "formula": "mu - z * sigma", "in_protocol_v2": False},
        {"id": "ipm", "name": "Inner-product manipulation",
         "definition": "Negative multiple of the mean honest update.",
         "formula": "w_t - eps * mean(Delta)", "in_protocol_v2": False},
    ],
    "interactive_run_attacks": ["none", "scale", "sign_flip", "label_flip"],
    "interactive_run_aggregators": ["fedavg", "krum", "multi_krum"],
}

INTERACTIVE_OUTPUT = "results_api"
INTERACTIVE_REQUESTS = ROOT / INTERACTIVE_OUTPUT / "_requests"
RUN_ARTIFACTS = {
    "config.json": "application/json",
    "summary.json": "application/json",
    "run_status.json": "application/json",
    "metrics.csv": "text/csv",
    "round_diagnostics.jsonl": "application/x-ndjson",
    "counterfactual.jsonl": "application/x-ndjson",
}
ANALYSIS_DIR = ROOT / "reports" / "protocol_v2"
FIGURE_DIR = ROOT / "reports" / "figures" / "protocol_v2"
ANALYSIS_TABLES = (
    "confirmatory_tests", "cell_summary", "attack_impact", "selection_summary",
    "pairs_summary", "reproducibility_check", "krum_identical_selection_check",
    "exploratory_noniid_tests",
)
_FIGURE_NAME = re.compile(r"^[a-z0-9_]+\.(png|pdf)$")
_provenance_cache: dict[str, Any] = {"expires": 0.0, "value": None}
_provenance_lock = threading.Lock()


@app.get("/api/algorithms")
def algorithms() -> dict[str, Any]:
    return ALGORITHMS


class CustomRunRequest(BaseModel):
    aggregator: Literal["fedavg", "krum", "multi_krum"]
    attack: Literal["none", "scale", "sign_flip", "label_flip"]
    partition: Literal["iid", "dirichlet"] = "iid"
    dirichlet_alpha: float = Field(0.5, gt=0, le=100)
    seed: int = Field(43, ge=0, le=2**31 - 1)
    rounds: int = Field(3, ge=1, le=30)
    local_epochs: int = Field(1, ge=1, le=5)
    num_clients: int = Field(10, ge=4, le=30)
    malicious_fraction: float = Field(0.2, ge=0, lt=0.5)
    f_assumed: int = Field(2, ge=0, le=14)
    m: int | None = Field(None, ge=1)
    scale_factor: float = Field(10.0, gt=0, le=1000)
    flip_source: int = Field(1, ge=0, le=9)
    flip_target: int = Field(7, ge=0, le=9)
    learning_rate: float = Field(0.01, gt=0, le=1)
    batch_size: int = Field(64, ge=8, le=1024)
    device: Literal["auto", "cpu", "cuda"] = "auto"


def build_custom_config(request: CustomRunRequest, name: str) -> dict[str, Any]:
    """Map a request onto the protocol-v2 base settings; raises ValueError if invalid."""
    if request.attack == "label_flip" and request.flip_source == request.flip_target:
        raise ValueError("flip_source and flip_target must differ")
    fraction = 0.0 if request.attack == "none" else request.malicious_fraction
    if request.attack != "none" and int(fraction * request.num_clients) < 1:
        raise ValueError("The malicious fraction selects no client; raise it or use attack 'none'")
    m = request.m
    if request.aggregator == "multi_krum" and m is None:
        m = request.num_clients - request.f_assumed - 2
    config = {
        "run": {"name": name, "seed": request.seed, "output_dir": INTERACTIVE_OUTPUT,
                "device": request.device, "rng_scheme": "per_client_stream"},
        "data": {"name": "mnist", "root": "data/raw", "download": False,
                 "num_clients": request.num_clients, "partition": request.partition,
                 "dirichlet_alpha": request.dirichlet_alpha, "min_samples_per_client": 10,
                 "validation_size": 5000, "validation_seed": 0, "in_memory": True},
        "model": {"name": "mnist_cnn"},
        "training": {"rounds": request.rounds, "local_epochs": request.local_epochs,
                     "batch_size": request.batch_size, "learning_rate": request.learning_rate,
                     "momentum": 0.0, "mu": 0.01},
        "federation": {"clients_per_round": request.num_clients,
                       "aggregator": request.aggregator, "f_assumed": request.f_assumed,
                       "m": m if request.aggregator == "multi_krum" else None},
        "attack": {"type": request.attack, "malicious_fraction": fraction,
                   "scale_factor": request.scale_factor, "flip_source": request.flip_source,
                   "flip_target": request.flip_target},
    }
    validate_config(config)
    if request.aggregator in {"krum", "multi_krum"}:
        check_krum_feasibility(request.num_clients, request.f_assumed,
                               multi=request.aggregator == "multi_krum", m=m)
    return config


@app.post("/api/runs/custom")
def start_custom_run(request: CustomRunRequest) -> dict[str, Any]:
    """Validate a parameterised run, write its config outside the source manifest scope
    (``results_api/_requests``) and execute it in the background."""
    name = (f"api_{request.aggregator}_{request.attack}_{request.partition}_s{request.seed}_"
            f"{uuid.uuid4().hex[:8]}")
    try:
        config = build_custom_config(request, name)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    runnable, reason, destination = _run_readiness(config)
    if not runnable:
        raise HTTPException(status_code=409, detail=reason or "Configuration is not runnable")
    INTERACTIVE_REQUESTS.mkdir(parents=True, exist_ok=True)
    config_path = INTERACTIVE_REQUESTS / f"{name}.yaml"
    config_path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return _launch(config_path.relative_to(ROOT).as_posix(), config_path, destination,
                   {"custom": True, "parameters": request.model_dump()})


@app.get("/api/runs/{run_id}/log")
def run_log(run_id: str, offset: int = 0) -> dict[str, Any]:
    if offset < 0:
        raise HTTPException(status_code=400, detail="offset must be non-negative")
    with _run_lock:
        state = _runs.get(run_id)
        if state is None:
            raise HTTPException(status_code=404, detail="Run not found")
        lines = list(state["log"])
        status = state["status"]
    return {"run_id": run_id, "status": status, "offset": offset,
            "lines": lines[offset:], "next_offset": len(lines)}


def _jsonl(path: Path) -> list[dict[str, Any]]:
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise HTTPException(status_code=500, detail=f"Invalid JSONL in {path.name}") from exc
    return records


@app.get("/api/experiments/{name}/rounds")
def experiment_rounds(name: str) -> dict[str, Any]:
    """Per-round diagnostics: selections, Krum scores, update norms and state hashes."""
    run_dir = _find_result_dir(name)
    if run_dir is None:
        raise HTTPException(status_code=404, detail="Experiment not found")
    path = run_dir / "round_diagnostics.jsonl"
    if not path.is_file():
        return {"name": name, "available": False, "rounds": [],
                "reason": "This run predates per-round diagnostics (historical schema)."}
    return {"name": name, "available": True, "rounds": _jsonl(path)}


@app.get("/api/experiments/{name}/files")
def experiment_files(name: str) -> list[dict[str, Any]]:
    run_dir = _find_result_dir(name)
    if run_dir is None:
        raise HTTPException(status_code=404, detail="Experiment not found")
    return [
        {"filename": filename, "size_bytes": (run_dir / filename).stat().st_size,
         "media_type": media}
        for filename, media in RUN_ARTIFACTS.items() if (run_dir / filename).is_file()
    ]


@app.get("/api/experiments/{name}/files/{filename}")
def experiment_file(name: str, filename: str) -> FileResponse:
    media = RUN_ARTIFACTS.get(filename)
    if media is None:
        raise HTTPException(status_code=404, detail="File not available for download")
    run_dir = _find_result_dir(name)
    if run_dir is None:
        raise HTTPException(status_code=404, detail="Experiment not found")
    path = (run_dir / filename).resolve()
    if path.parent != run_dir.resolve() or not path.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(path, media_type=media, filename=f"{name}__{filename}")


def _git_head() -> str | None:
    head = ROOT / ".git" / "HEAD"
    try:
        ref = head.read_text(encoding="utf-8").strip()
        if ref.startswith("ref: "):
            target = ROOT / ".git" / ref[5:]
            if target.is_file():
                return target.read_text(encoding="utf-8").strip()
            packed = ROOT / ".git" / "packed-refs"
            for line in packed.read_text(encoding="utf-8").splitlines():
                if line.endswith(ref[5:]):
                    return line.split()[0]
            return None
        return ref
    except OSError:
        return None


def _paths(entries: list[Any]) -> list[str]:
    return [str(entry.get("path")) if isinstance(entry, dict) else str(entry) for entry in entries]


def _build_provenance() -> dict[str, Any]:
    from securefl.data.datasets import verify_dataset_identity
    from securefl.provenance import verify_source_manifest

    source = verify_source_manifest(ROOT)
    manifest_meta: dict[str, Any] = {}
    manifest_path = ROOT / "reports" / "SOURCE_REVISION_MANIFEST.json"
    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_meta = {key: raw.get(key) for key in (
            "schema_version", "created_at_utc", "source_revision", "line_ending_normalization",
            "aggregate_sha256")}
        manifest_meta["file_count"] = len(raw.get("files", []))
        manifest_meta["source_revision_sha256"] = source.get("source_revision_sha256")
    except (OSError, json.JSONDecodeError):
        pass
    dataset = verify_dataset_identity(ROOT / "data" / "mnist_dataset_identity.json",
                                      ROOT / "data" / "raw")
    dataset.pop("identity", None)
    protocol: dict[str, Any] = {"available": False}
    protocol_manifest = CONFIGS / "protocol_v2" / "manifest.json"
    if protocol_manifest.is_file():
        raw = json.loads(protocol_manifest.read_text(encoding="utf-8"))
        groups: dict[str, int] = {}
        for entry in raw.get("configs", []):
            groups[entry.get("group", "?")] = groups.get(entry.get("group", "?"), 0) + 1
        protocol = {"available": True, "protocol_version": raw.get("protocol_version"),
                    "generated_at_utc": raw.get("generated_at_utc"),
                    "config_count": len(raw.get("configs", [])), "configs_by_group": groups}
    return {
        "git_head": _git_head(),
        "source_manifest": {
            **manifest_meta,
            "valid": source.get("valid"),
            "errors": source.get("errors", [])[:20],
            "changed_files": _paths(source.get("changed_files", []))[:50],
            "missing_files": _paths(source.get("missing_files", []))[:50],
            "unexpected_files": _paths(source.get("unexpected_files", []))[:50],
            "note": ("Experiments refuse to start unless this manifest verifies. Editing any "
                     "tracked source/doc/config file invalidates it until it is regenerated."),
        },
        "dataset_identity": {key: dataset.get(key) for key in (
            "valid", "errors", "manifest_sha256", "dataset", "artifact_count")
            if key in dataset},
        "protocol_v2": protocol,
        "checked_at_unix": time.time(),
    }


@app.get("/api/provenance")
def provenance() -> dict[str, Any]:
    with _provenance_lock:
        if _provenance_cache["value"] is None or time.monotonic() >= _provenance_cache["expires"]:
            _provenance_cache["value"] = _build_provenance()
            _provenance_cache["expires"] = time.monotonic() + 30.0
        return _provenance_cache["value"]


def _csv_records(path: Path) -> list[dict[str, Any]]:
    def convert(value: str) -> Any:
        if value == "":
            return None
        if value in {"True", "False"}:
            return value == "True"
        try:
            number = float(value)
        except ValueError:
            return value
        if math.isnan(number) or math.isinf(number):
            return None
        return int(number) if number.is_integer() and "." not in value and "e" not in value else number

    with path.open(encoding="utf-8-sig", newline="") as handle:
        return [{key: convert(value) for key, value in row.items()} for row in csv.DictReader(handle)]


@app.get("/api/analysis")
def analysis() -> dict[str, Any]:
    """Outputs of scripts/analyze_protocol_v2.py (statistics computed from saved runs)."""
    overview_path = ANALYSIS_DIR / "analysis_overview.json"
    if not overview_path.is_file():
        return {"available": False, "reason": "Run scripts/analyze_protocol_v2.py first."}
    tables = {name: _csv_records(ANALYSIS_DIR / f"{name}.csv")
              for name in ANALYSIS_TABLES if (ANALYSIS_DIR / f"{name}.csv").is_file()}
    figures = []
    manifest = FIGURE_DIR / "figure_manifest.json"
    if manifest.is_file():
        figures = [Path(item["figure"]).name for item in
                   json.loads(manifest.read_text(encoding="utf-8"))]
    return {"available": True,
            "overview": json.loads(overview_path.read_text(encoding="utf-8")),
            "tables": tables, "figures": figures}


@app.get("/api/analysis/rounds")
def analysis_rounds(experiment: str = "E1-4_iid") -> dict[str, Any]:
    """Per-round metrics aggregated over seeds (mean and SD) for curve plots."""
    path = ANALYSIS_DIR / "rounds_long.csv"
    if not path.is_file():
        return {"available": False, "series": []}
    rows = [row for row in _csv_records(path) if row.get("experiment") == experiment
            and row.get("condition") in (None, "")]
    groups: dict[tuple, dict[int, list[dict[str, Any]]]] = {}
    for row in rows:
        key = (row["aggregator"], row["attack"])
        groups.setdefault(key, {}).setdefault(int(row["round"]), []).append(row)
    series = []
    for (aggregator, attack), by_round in sorted(groups.items()):
        points = []
        for round_index, items in sorted(by_round.items()):
            point: dict[str, Any] = {"round": round_index, "n": len(items)}
            for metric in ("accuracy", "macro_f1", "test_loss", "val_loss", "train_loss",
                           "targeted_flip_rate"):
                values = [float(item[metric]) for item in items if item.get(metric) is not None]
                if values:
                    mean = sum(values) / len(values)
                    sd = (math.sqrt(sum((v - mean) ** 2 for v in values) / (len(values) - 1))
                          if len(values) > 1 else None)
                    point[metric] = mean
                    point[f"{metric}_sd"] = sd
            points.append(point)
        series.append({"aggregator": aggregator, "attack": attack, "points": points})
    return {"available": True, "experiment": experiment, "series": series}


@app.get("/api/figures/{filename}")
def figure(filename: str) -> FileResponse:
    if not _FIGURE_NAME.match(filename):
        raise HTTPException(status_code=400, detail="Invalid figure name")
    path = (FIGURE_DIR / filename).resolve()
    if path.parent != FIGURE_DIR.resolve() or not path.is_file():
        raise HTTPException(status_code=404, detail="Figure not found")
    return FileResponse(path, media_type="image/png" if filename.endswith(".png")
                        else "application/pdf")


@app.get("/api/campaign")
def campaign() -> dict[str, Any]:
    """Protocol-v2 execution progress from the config manifest and run log."""
    manifest_path = CONFIGS / "protocol_v2" / "manifest.json"
    if not manifest_path.is_file():
        return {"available": False}
    entries = json.loads(manifest_path.read_text(encoding="utf-8")).get("configs", [])
    items: dict[str, dict[str, Any]] = {}
    for entry in entries:
        # Repro items reuse a main-matrix run name, so the key includes the group.
        key = f"{entry['group']}:{entry['item']}"
        item = items.setdefault(key, {"item": entry["item"], "group": entry["group"],
                                      "kind": entry["kind"]})
        item.setdefault("configs", []).append(entry["path"])
    log_path = ANALYSIS_DIR / "run_log.csv"
    attempts: list[dict[str, Any]] = []
    if log_path.is_file():
        with log_path.open(encoding="utf-8-sig", newline="") as handle:
            attempts = list(csv.DictReader(handle))
    latest = {}
    for attempt in attempts:
        latest[f"{attempt.get('group')}:{attempt.get('item')}"] = attempt
    groups: dict[str, dict[str, int]] = {}
    for key, item in items.items():
        status = latest.get(key, {}).get("status", "pending")
        counts = groups.setdefault(item["group"], {"total": 0})
        counts["total"] += 1
        counts[status] = counts.get(status, 0) + 1
    return {"available": True, "items": len(items), "attempts": len(attempts),
            "groups": groups,
            "status_counts": {status: sum(g.get(status, 0) for g in groups.values())
                              for status in {k for g in groups.values() for k in g} - {"total"}},
            "recent_attempts": attempts[-15:][::-1]}

from __future__ import annotations

import csv
import importlib.metadata
import io
import json
import platform
import subprocess
import sys
import threading
import time
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from securefl.aggregators.aggregation import check_krum_feasibility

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
    "experimental-protocol": ("Experimental protocol", ROOT / "research" / "EXPERIMENTAL_PROTOCOL.md"),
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
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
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
        "scores_available": False,
        "rejected_clients_available": False,
        "counterfactual_available": bool(summary.get("shadow_aggregate_hashes")),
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
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0].keys()) if rows else ["name"])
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
    run_id = uuid.uuid4().hex
    state = {
        "run_id": run_id,
        "status": "queued",
        "config": request.config,
        "output_reference": destination.relative_to(ROOT).as_posix() if destination else None,
        "log": [],
        "process": None,
    }
    with _run_lock:
        _runs[run_id] = state

    def worker() -> None:
        if not _run_execution_lock.acquire(blocking=False):
            state["status"] = "failed"
            state["log"].append("Another experiment is already running")
            return
        try:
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
            state["status"] = "completed" if code == 0 else "failed"
            state["return_code"] = code
        except Exception as exc:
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

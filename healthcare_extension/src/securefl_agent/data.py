"""Typed, validated, read-only access to the original project's research records.

All reads go through :class:`~securefl_agent.sandbox.ProjectSandbox`. Every parsed
row keeps a ``ref`` of the form ``FILE#L<line>`` so results can be cited.
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
from dataclasses import dataclass, field
from typing import Any

from .errors import DataInvalid, DataUnavailable
from .sandbox import RUN_ROOTS, ProjectSandbox

RUN_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]{0,119}$")
AGGREGATOR_NAMES = {"fedavg": "FedAvg", "krum": "Krum", "multi_krum": "Multi-Krum"}
FINAL_RESULTS_COLUMNS = (
    "run", "result_root", "experiment", "partition", "aggregator", "attack", "seed",
    "malicious_clients", "f_assumed", "multi_krum_m", "counterfactual_condition", "rounds",
    "test_accuracy", "test_macro_f1", "test_loss", "val_accuracy", "val_macro_f1",
    "targeted_flip_rate_1to7", "config_sha256", "final_global_sha256",
)


def _float(value: str, ref: str, column: str, *, optional: bool = False) -> float | None:
    if value is None or value.strip() == "":
        if optional:
            return None
        raise DataInvalid(f"{ref}: column '{column}' is empty")
    try:
        number = float(value)
    except ValueError as exc:
        raise DataInvalid(f"{ref}: column '{column}' is not a number: {value!r}") from exc
    if not math.isfinite(number):
        raise DataInvalid(f"{ref}: column '{column}' is not finite: {value!r}")
    return number


def _int(value: str, ref: str, column: str, *, optional: bool = False) -> int | None:
    number = _float(value, ref, column, optional=optional)
    if number is None:
        return None
    if number != int(number):
        raise DataInvalid(f"{ref}: column '{column}' is not an integer: {value!r}")
    return int(number)


def _bool(value: str, ref: str, column: str) -> bool:
    if value in ("True", "true", "1"):
        return True
    if value in ("False", "false", "0"):
        return False
    raise DataInvalid(f"{ref}: column '{column}' is not a boolean: {value!r}")


@dataclass(frozen=True)
class RunRow:
    run: str
    result_root: str
    experiment: str
    partition: str
    aggregator: str
    attack: str
    seed: int
    malicious_clients: tuple[int, ...]
    f_assumed: int | None
    multi_krum_m: int | None
    condition: str | None
    rounds: int
    test_accuracy: float
    test_macro_f1: float
    test_loss: float
    val_accuracy: float
    val_macro_f1: float
    targeted_flip_rate: float | None
    config_sha256: str
    ref: str

    @property
    def n_malicious(self) -> int:
        return len(self.malicious_clients)

    @property
    def arm(self) -> tuple[str, int | None]:
        return (self.aggregator, self.multi_krum_m)

    @property
    def arm_label(self) -> str:
        name = AGGREGATOR_NAMES.get(self.aggregator, self.aggregator)
        return name if self.multi_krum_m is None else f"{name} (m={self.multi_krum_m})"

    @property
    def run_dir(self) -> str:
        return f"{self.result_root}/{self.run}"

    def public(self) -> dict[str, Any]:
        return {
            "run": self.run,
            "experiment": self.experiment,
            "partition": self.partition,
            "aggregator": self.aggregator,
            "multi_krum_m": self.multi_krum_m,
            "attack": self.attack,
            "seed": self.seed,
            "n_malicious_configured": self.n_malicious,
            "f_assumed": self.f_assumed,
            "counterfactual_condition": self.condition,
            "rounds": self.rounds,
            "test_accuracy": self.test_accuracy,
            "test_macro_f1": self.test_macro_f1,
            "test_loss": self.test_loss,
            "val_accuracy": self.val_accuracy,
            "val_macro_f1": self.val_macro_f1,
            "targeted_flip_rate_1to7": self.targeted_flip_rate,
            "config_sha256": self.config_sha256,
            "run_record": self.run_dir,
            "source": self.ref,
        }


@dataclass
class Table:
    path: str
    columns: list[str]
    rows: list[dict[str, Any]] = field(default_factory=list)


class ResearchData:
    def __init__(self, sandbox: ProjectSandbox):
        self.sandbox = sandbox

    # ------------------------------------------------------------- generic
    def csv_table(self, path: str, required: tuple[str, ...] = ()) -> Table:
        text = self.sandbox.read_text(path)
        reader = csv.DictReader(io.StringIO(text))
        columns = list(reader.fieldnames or [])
        if not columns:
            raise DataInvalid(f"{path} has no header row")
        missing = [c for c in required if c not in columns]
        if missing:
            raise DataInvalid(f"{path} is missing required column(s): {', '.join(missing)}")
        table = Table(path, columns)
        for index, row in enumerate(reader):
            if None in row or any(v is None for v in row.values()):
                raise DataInvalid(f"{path}#L{index + 2}: wrong number of fields")
            row["_ref"] = f"{path}#L{index + 2}"
            table.rows.append(row)
        return table

    def json_file(self, path: str) -> Any:
        try:
            return json.loads(self.sandbox.read_text(path))
        except json.JSONDecodeError as exc:
            raise DataInvalid(f"{path} is not valid JSON: {exc.msg} (line {exc.lineno})") from exc

    def jsonl_file(self, path: str, limit: int = 10_000) -> list[dict[str, Any]]:
        records = []
        for number, line in enumerate(self.sandbox.read_text(path).splitlines(), start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise DataInvalid(f"{path}#L{number} is not valid JSON") from exc
            if not isinstance(record, dict):
                raise DataInvalid(f"{path}#L{number} is not a JSON object")
            record["_ref"] = f"{path}#L{number}"
            records.append(record)
            if len(records) >= limit:
                break
        return records

    # ------------------------------------------------------------- release tables
    def final_results(self) -> list[RunRow]:
        table = self.csv_table("FINAL_RESULTS.csv", FINAL_RESULTS_COLUMNS)
        rows = []
        for raw in table.rows:
            ref = raw["_ref"]
            run = raw["run"].strip()
            if not RUN_NAME.match(run):
                raise DataInvalid(f"{ref}: invalid run name {run!r}")
            if raw["result_root"] not in RUN_ROOTS:
                raise DataInvalid(f"{ref}: unexpected result_root {raw['result_root']!r}")
            try:
                malicious = tuple(int(x) for x in raw["malicious_clients"].split())
            except ValueError as exc:
                raise DataInvalid(f"{ref}: malformed malicious_clients") from exc
            rows.append(
                RunRow(
                    run=run,
                    result_root=raw["result_root"],
                    experiment=raw["experiment"],
                    partition=raw["partition"],
                    aggregator=raw["aggregator"],
                    attack=raw["attack"],
                    seed=_int(raw["seed"], ref, "seed"),  # type: ignore[arg-type]
                    malicious_clients=malicious,
                    f_assumed=_int(raw["f_assumed"], ref, "f_assumed", optional=True),
                    multi_krum_m=_int(raw["multi_krum_m"], ref, "multi_krum_m", optional=True),
                    condition=raw["counterfactual_condition"] or None,
                    rounds=_int(raw["rounds"], ref, "rounds"),  # type: ignore[arg-type]
                    test_accuracy=_float(raw["test_accuracy"], ref, "test_accuracy"),  # type: ignore[arg-type]
                    test_macro_f1=_float(raw["test_macro_f1"], ref, "test_macro_f1"),  # type: ignore[arg-type]
                    test_loss=_float(raw["test_loss"], ref, "test_loss"),  # type: ignore[arg-type]
                    val_accuracy=_float(raw["val_accuracy"], ref, "val_accuracy"),  # type: ignore[arg-type]
                    val_macro_f1=_float(raw["val_macro_f1"], ref, "val_macro_f1"),  # type: ignore[arg-type]
                    targeted_flip_rate=_float(
                        raw["targeted_flip_rate_1to7"], ref, "targeted_flip_rate_1to7", optional=True
                    ),
                    config_sha256=raw["config_sha256"],
                    ref=ref,
                )
            )
        if not rows:
            raise DataInvalid("FINAL_RESULTS.csv has no data rows")
        return rows

    def find_run(self, run: str) -> RunRow:
        if not RUN_NAME.match(run):
            raise DataInvalid(f"Invalid run name {run!r}")
        for row in self.final_results():
            if row.run == run:
                return row
        raise DataUnavailable(f"Run '{run}' is not in FINAL_RESULTS.csv (release runs only)")

    def aggregator_comparison(self) -> list[dict[str, Any]]:
        table = self.csv_table(
            "AGGREGATOR_COMPARISON.csv",
            ("experiment", "attack", "contrast", "n_seeds", "mean_diff_pp", "sd_diff_pp",
             "cohens_dz", "seeds_positive", "p_exact_signflip", "p_holm",
             "significant_holm_0_05"),
        )
        out = []
        for r in table.rows:
            ref = r["_ref"]
            out.append({
                "experiment": r["experiment"], "attack": r["attack"], "contrast": r["contrast"],
                "n_seeds": _int(r["n_seeds"], ref, "n_seeds"),
                "mean_diff_pp": _float(r["mean_diff_pp"], ref, "mean_diff_pp"),
                "sd_diff_pp": _float(r["sd_diff_pp"], ref, "sd_diff_pp"),
                "cohens_dz": _float(r["cohens_dz"], ref, "cohens_dz", optional=True),
                "seeds_positive": _int(r["seeds_positive"], ref, "seeds_positive"),
                "p_exact_signflip": _float(r["p_exact_signflip"], ref, "p_exact_signflip"),
                "p_holm": _float(r["p_holm"], ref, "p_holm"),
                "significant_holm_0_05": _bool(r["significant_holm_0_05"], ref, "significant"),
                "source": ref,
            })
        return out

    def attack_analysis(self) -> list[dict[str, Any]]:
        numeric = ("accuracy_mean_pct", "accuracy_sd_pct", "accuracy_min_pct", "accuracy_max_pct",
                   "macro_f1_mean_pct", "macro_f1_sd_pct", "degradation_vs_own_clean_pp",
                   "paired_impact_ci95_low_pp", "paired_impact_ci95_high_pp",
                   "paired_impact_p_exact")
        table = self.csv_table("ATTACK_ANALYSIS.csv",
                               ("experiment", "attack", "aggregator", "n_seeds", *numeric))
        out = []
        for r in table.rows:
            row = {"experiment": r["experiment"], "attack": r["attack"],
                   "aggregator": r["aggregator"],
                   "n_seeds": _int(r["n_seeds"], r["_ref"], "n_seeds"), "source": r["_ref"]}
            for column in numeric:
                row[column] = _float(r[column], r["_ref"], column, optional=True)
            out.append(row)
        return out

    def client_selection(self) -> list[dict[str, Any]]:
        table = self.csv_table(
            "CLIENT_SELECTION_ANALYSIS.csv",
            ("experiment", "partition", "aggregator", "attack", "malicious_fraction", "m", "runs",
             "rounds", "selections", "malicious_selections", "malicious_selection_share",
             "rounds_with_malicious_selected", "mean_malicious_submitted_l2",
             "mean_honest_submitted_l2"),
        )
        out = []
        for r in table.rows:
            ref = r["_ref"]
            out.append({
                "experiment": r["experiment"], "partition": r["partition"],
                "aggregator": r["aggregator"], "attack": r["attack"],
                "malicious_fraction": _float(r["malicious_fraction"], ref, "malicious_fraction"),
                "m": _int(r["m"], ref, "m", optional=True),
                "runs": _int(r["runs"], ref, "runs"),
                "rounds": _int(r["rounds"], ref, "rounds"),
                "selections": _int(r["selections"], ref, "selections"),
                "malicious_selections": _int(r["malicious_selections"], ref, "malicious_selections"),
                "malicious_selection_share": _float(r["malicious_selection_share"], ref, "share",
                                                    optional=True),
                "rounds_with_malicious_selected": _int(r["rounds_with_malicious_selected"], ref,
                                                       "rounds_with_malicious_selected"),
                "mean_malicious_submitted_l2": _float(r["mean_malicious_submitted_l2"], ref,
                                                      "mean_malicious_submitted_l2", optional=True),
                "mean_honest_submitted_l2": _float(r["mean_honest_submitted_l2"], ref,
                                                   "mean_honest_submitted_l2", optional=True),
                "source": ref,
            })
        return out

    # ------------------------------------------------------------- per-run records
    def run_metrics(self, row: RunRow) -> list[dict[str, Any]]:
        path = f"{row.run_dir}/metrics.csv"
        table = self.csv_table(path, ("round", "accuracy", "macro_f1", "test_loss"))
        out = []
        for r in table.rows:
            ref = r["_ref"]
            out.append({
                "round": _int(r["round"], ref, "round"),
                "accuracy": _float(r["accuracy"], ref, "accuracy"),
                "macro_f1": _float(r["macro_f1"], ref, "macro_f1"),
                "test_loss": _float(r["test_loss"], ref, "test_loss"),
                "val_accuracy": _float(r.get("val_accuracy", ""), ref, "val_accuracy",
                                       optional=True),
                "val_macro_f1": _float(r.get("val_macro_f1", ""), ref, "val_macro_f1",
                                       optional=True),
                "train_loss": _float(r.get("train_loss", ""), ref, "train_loss", optional=True),
                "num_malicious_selected": _int(r.get("num_malicious_selected", ""), ref,
                                               "num_malicious_selected", optional=True),
                "source": ref,
            })
        if not out:
            raise DataInvalid(f"{path} has no rounds")
        rounds = [r["round"] for r in out]
        if rounds != sorted(rounds) or len(set(rounds)) != len(rounds):
            raise DataInvalid(f"{path}: rounds are not strictly increasing")
        return out

    def run_config(self, row: RunRow) -> dict[str, Any]:
        config = self.json_file(f"{row.run_dir}/config.json")
        if not isinstance(config, dict):
            raise DataInvalid(f"{row.run_dir}/config.json is not an object")
        return config

    def run_summary(self, row: RunRow) -> dict[str, Any]:
        summary = self.json_file(f"{row.run_dir}/summary.json")
        if not isinstance(summary, dict):
            raise DataInvalid(f"{row.run_dir}/summary.json is not an object")
        return summary

    def run_status(self, row: RunRow) -> dict[str, Any]:
        status = self.json_file(f"{row.run_dir}/run_status.json")
        if not isinstance(status, dict):
            raise DataInvalid(f"{row.run_dir}/run_status.json is not an object")
        return status

    def run_diagnostics(self, row: RunRow) -> list[dict[str, Any]]:
        return self.jsonl_file(f"{row.run_dir}/round_diagnostics.jsonl")

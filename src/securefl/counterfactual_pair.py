from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import re
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml
from yaml.constructor import ConstructorError

from securefl.validation import validate_config

PAIR_SCHEMA_VERSION = "securefl-c1-c2-pair-validation/v1"
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

_ALLOWED_DIFFERENCES = {
    "counterfactual.condition": (
        "C1 and C2 identify different counterfactual conditions by design."
    ),
    "run.name": (
        "Each run needs a distinct run identity so outputs and provenance cannot collide."
    ),
    "run.output_dir": (
        "Output roots are operational destinations and may differ; resolved run destinations "
        "must still be distinct."
    ),
}

_DERIVED_FIELDS = {
    "designated_malicious_clients": (
        "Derived from client count, attack.malicious_fraction, and run.seed."
    ),
    "participant_schedule": (
        "Derived from active client IDs, federation.clients_per_round, run.seed, and round."
    ),
    "local_training_streams": (
        "Derived from run.seed, round, and client ID; verified from run diagnostics after execution."
    ),
    "effective_f": (
        "Derived from observed malicious participants when f_assumed is absent; C1/C2 validation "
        "requires an explicit f_assumed."
    ),
}

_PAIR_CONFIG_FIELDS = {
    "run": {
        "required": {"name", "seed", "device", "output_dir"},
        "optional": {"rng_scheme"},
    },
    "data": {
        "required": {"name", "root", "download", "num_clients", "partition"},
        "optional": {
            "dirichlet_alpha",
            "min_samples_per_client",
            "validation_size",
            "validation_seed",
            "in_memory",
        },
    },
    "model": {"required": {"name"}, "optional": set()},
    "training": {
        "required": {"rounds", "local_epochs", "batch_size", "learning_rate"},
        "optional": {"momentum", "mu"},
    },
    "federation": {
        "required": {"clients_per_round", "aggregator", "f_assumed"},
        "optional": {"m"},
    },
    "attack": {
        "required": {"type", "malicious_fraction"},
        "optional": {"scale_factor", "flip_source", "flip_target", "z", "epsilon"},
    },
    "counterfactual": {"required": {"condition", "pair_id"}, "optional": set()},
}


class _UniqueKeySafeLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        seen: set[Any] = set()
        for key_node, _ in node.value:
            if key_node.tag == "tag:yaml.org,2002:merge":
                raise ConstructorError(
                    "while constructing a paired configuration",
                    node.start_mark,
                    "YAML merge keys are not supported because they obscure effective values",
                    key_node.start_mark,
                )
            key = self.construct_object(key_node, deep=deep)
            try:
                duplicate = key in seen
                seen.add(key)
            except TypeError as exc:
                raise ConstructorError(
                    "while constructing a paired configuration",
                    node.start_mark,
                    "mapping keys must be hashable",
                    key_node.start_mark,
                ) from exc
            if duplicate:
                raise ConstructorError(
                    "while constructing a paired configuration",
                    node.start_mark,
                    f"duplicate mapping key {key!r}",
                    key_node.start_mark,
                )
        return super().construct_mapping(node, deep=deep)


class PairValidationError(ValueError):
    def __init__(self, report: dict[str, Any]):
        self.report = report
        details = "; ".join(report["validation"]["errors"])
        super().__init__(details or "C1/C2 configuration pair is invalid")


class PairExecutionError(RuntimeError):
    def __init__(self, report: dict[str, Any]):
        self.report = report
        errors = report.get("execution", {}).get("errors", [])
        super().__init__("C1/C2 pair execution did not complete: " + "; ".join(errors))


def _canonical_config_hash(config: dict[str, Any]) -> str:
    serialized = json.dumps(config, sort_keys=True, separators=(",", ":"), allow_nan=False).encode(
        "utf-8"
    )
    return hashlib.sha256(serialized).hexdigest()


def _load_config(path: Path, condition: str, errors: list[str]) -> tuple[dict | None, dict]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        errors.append(f"{condition}: cannot read configuration: {exc}")
        return None, {
            "path": str(path.resolve(strict=False)),
            "file_sha256": None,
            "canonical_config_sha256": None,
            "run_name": None,
        }

    identity: dict[str, Any] = {
        "path": str(path.resolve(strict=False)),
        "file_sha256": hashlib.sha256(raw).hexdigest(),
        "canonical_config_sha256": None,
        "run_name": None,
    }
    try:
        config = yaml.load(raw.decode("utf-8-sig"), Loader=_UniqueKeySafeLoader)
    except (UnicodeDecodeError, yaml.YAMLError) as exc:
        errors.append(f"{condition}: malformed YAML: {exc}")
        return None, identity

    if not isinstance(config, dict):
        errors.append(f"{condition}: YAML root must be a mapping")
        return None, identity

    try:
        validate_config(config)
    except (ValueError, TypeError, KeyError) as exc:
        errors.append(f"{condition}: invalid simulation configuration: {exc}")

    run = config.get("run")
    if isinstance(run, dict):
        identity["run_name"] = run.get("name")

    try:
        identity["canonical_config_sha256"] = _canonical_config_hash(config)
    except (TypeError, ValueError) as exc:
        errors.append(
            f"{condition}: configuration contains non-canonical or non-finite values: {exc}"
        )

    return config, identity


def _remove_allowed_differences(config: dict[str, Any]) -> dict[str, Any]:
    comparable = json.loads(
        json.dumps(config, sort_keys=True, separators=(",", ":"), allow_nan=False)
    )
    comparable["counterfactual"].pop("condition", None)
    comparable["run"].pop("name", None)
    comparable["run"].pop("output_dir", None)
    return comparable


def _compare_values(left: Any, right: Any, path: str = "") -> tuple[list[str], list[str]]:
    if isinstance(left, dict) and isinstance(right, dict):
        matching = []
        differences = []
        keys = sorted(set(left) | set(right))
        for key in keys:
            child_path = f"{path}.{key}" if path else key
            if key not in left:
                differences.append(f"{child_path}: missing from C1; present in C2")
            elif key not in right:
                differences.append(f"{child_path}: present in C1; missing from C2")
            else:
                child_matching, child_differences = _compare_values(
                    left[key], right[key], child_path
                )
                matching.extend(child_matching)
                differences.extend(child_differences)
        if not keys and path:
            matching.append(path)
        return matching, differences
    if type(left) is not type(right):
        return [], [
            (
                f"{path}: C1 type={type(left).__name__}, value={left!r}; "
                f"C2 type={type(right).__name__}, value={right!r}"
            )
        ]
    if isinstance(left, list):
        if len(left) != len(right):
            return [], [f"{path}: C1 list length={len(left)}; C2 list length={len(right)}"]
        matching = []
        differences = []
        for index, (left_item, right_item) in enumerate(zip(left, right)):
            child_matching, child_differences = _compare_values(
                left_item, right_item, f"{path}[{index}]"
            )
            matching.extend(child_matching)
            differences.extend(child_differences)
        if not left and path:
            matching.append(path)
        return matching, differences
    if left != right:
        return [], [f"{path}: C1={left!r}; C2={right!r}"]
    return [path], []


def _destination(config: dict[str, Any]) -> str | None:
    run = config.get("run")
    if not isinstance(run, dict):
        return None
    name = run.get("name")
    output_dir = run.get("output_dir")
    if not isinstance(name, str) or not name or not isinstance(output_dir, str) or not output_dir:
        return None
    if name in {".", ".."} or Path(name).name != name or "/" in name or "\\" in name:
        return None
    return os.path.normcase(str((Path(output_dir) / name).resolve(strict=False)))


def _validate_pair_schema(label: str, config: dict[str, Any], errors: list[str]) -> None:
    unexpected_sections = sorted(set(config) - set(_PAIR_CONFIG_FIELDS))
    for section in unexpected_sections:
        errors.append(f"{label}: unexpected top-level field {section!r}")

    for section, rules in _PAIR_CONFIG_FIELDS.items():
        value = config.get(section)
        if not isinstance(value, dict):
            continue
        missing = sorted(rules["required"] - set(value))
        unexpected = sorted(set(value) - rules["required"] - rules["optional"])
        for field in missing:
            errors.append(f"{label}: missing required field {section}.{field}")
        for field in unexpected:
            errors.append(f"{label}: unexpected field {section}.{field}")


def _validate_pair_files(
    c1_path: str | Path, c2_path: str | Path
) -> tuple[dict[str, Any], dict | None, dict | None]:
    errors: list[str] = []
    c1, c1_identity = _load_config(Path(c1_path), "C1", errors)
    c2, c2_identity = _load_config(Path(c2_path), "C2", errors)
    pair_id: str | None = None
    matching_fields: list[str] = []
    mismatched_fields: list[str] = []
    allowed_values: dict[str, dict[str, Any]] = {}

    for label, config in (("C1", c1), ("C2", c2)):
        if config is None:
            continue
        _validate_pair_schema(label, config, errors)
        counterfactual = config.get("counterfactual")
        if not isinstance(counterfactual, dict):
            errors.append(f"{label}: counterfactual must be a mapping with condition and pair_id")
            continue
        unexpected = sorted(set(counterfactual) - {"condition", "pair_id"})
        if unexpected:
            errors.append(f"{label}: unexpected counterfactual field(s): {', '.join(unexpected)}")
        current_condition = counterfactual.get("condition")
        expected_condition = label
        if current_condition != expected_condition:
            errors.append(
                f"{label}: counterfactual.condition must be {expected_condition!r}, "
                f"got {current_condition!r}"
            )
        current_pair_id = counterfactual.get("pair_id")
        if (
            not isinstance(current_pair_id, str)
            or not current_pair_id
            or current_pair_id.strip() != current_pair_id
        ):
            errors.append(f"{label}: counterfactual.pair_id must be a nonempty, trimmed string")

    if c1 is not None and isinstance(c1.get("counterfactual"), dict):
        c1_pair_id_value = c1["counterfactual"].get("pair_id")
        if (
            isinstance(c1_pair_id_value, str)
            and c1_pair_id_value
            and c1_pair_id_value.strip() == c1_pair_id_value
        ):
            pair_id = c1_pair_id_value

    if c1 is not None and c2 is not None:
        c1_pair_id = (
            c1.get("counterfactual", {}).get("pair_id")
            if isinstance(c1.get("counterfactual"), dict)
            else None
        )
        c2_pair_id = (
            c2.get("counterfactual", {}).get("pair_id")
            if isinstance(c2.get("counterfactual"), dict)
            else None
        )
        if isinstance(c1_pair_id, str) and isinstance(c2_pair_id, str) and c1_pair_id != c2_pair_id:
            errors.append(f"counterfactual.pair_id: C1={c1_pair_id!r}; C2={c2_pair_id!r}")

        for label, config in (("C1", c1), ("C2", c2)):
            run = config.get("run")
            if (
                not isinstance(run, dict)
                or not isinstance(run.get("output_dir"), str)
                or not run["output_dir"]
            ):
                errors.append(f"{label}: run.output_dir must be an explicit nonempty string")
            if _destination(config) is None:
                errors.append(
                    f"{label}: run.name and run.output_dir must form a valid run destination; "
                    "run.name must be one safe path component"
                )

        try:
            comparable_c1 = _remove_allowed_differences(c1)
            comparable_c2 = _remove_allowed_differences(c2)
        except (KeyError, TypeError, ValueError) as exc:
            errors.append(f"Pair configurations cannot be canonically compared: {exc}")
        else:
            matching_fields, differences = _compare_values(comparable_c1, comparable_c2)
            matching_fields = sorted(matching_fields)
            mismatched_fields = sorted(
                {difference.split(":", maxsplit=1)[0] for difference in differences}
            )
            errors.extend(
                f"Unexpected configuration difference: {difference}" for difference in differences
            )

        c1_destination = _destination(c1)
        c2_destination = _destination(c2)
        if c1_destination is not None and c1_destination == c2_destination:
            errors.append(
                "run destination: C1 and C2 resolve to the same output directory; "
                "use distinct run.name and/or run.output_dir"
            )
        for label, destination in (("C1", c1_destination), ("C2", c2_destination)):
            if destination is not None and Path(destination).exists():
                errors.append(
                    f"{label}: run destination already exists; refusing paired execution: "
                    f"{destination}"
                )

        for path in sorted(_ALLOWED_DIFFERENCES):
            if path == "counterfactual.condition":
                left = c1.get("counterfactual", {}).get("condition")
                right = c2.get("counterfactual", {}).get("condition")
            elif path == "run.name":
                left = c1.get("run", {}).get("name")
                right = c2.get("run", {}).get("name")
            else:
                left = c1.get("run", {}).get("output_dir")
                right = c2.get("run", {}).get("output_dir")
            allowed_values[path] = {
                "C1": left,
                "C2": right,
                "rationale": _ALLOWED_DIFFERENCES[path],
            }

    errors = sorted(set(errors))
    report = {
        "schema_version": PAIR_SCHEMA_VERSION,
        "validator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "pair_id": pair_id,
        "configurations": {"C1": c1_identity, "C2": c2_identity},
        "matching_fields": matching_fields,
        "mismatched_fields": mismatched_fields,
        "derived_fields": _DERIVED_FIELDS,
        "intentionally_different_fields": allowed_values,
        "validation": {"valid": not errors, "errors": errors},
    }
    if errors:
        raise PairValidationError(report)
    return report, c1, c2


def validate_pair_configs(c1_path: str | Path, c2_path: str | Path) -> dict[str, Any]:
    """Validate a C1/C2 pair and return a deterministic, hash-linked validation record.

    The only permitted configuration differences are ``counterfactual.condition``,
    ``run.name``, and ``run.output_dir``. Every other effective value must match exactly.
    """
    report, _, _ = _validate_pair_files(c1_path, c2_path)
    return report


def write_pair_manifest(report: dict[str, Any], manifest_path: str | Path) -> Path:
    """Write a validation report without ever replacing an existing file."""
    path = Path(manifest_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(_manifest_bytes(report))
    return path


def _manifest_bytes(report: dict[str, Any]) -> bytes:
    return (json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode(
        "utf-8"
    )


def _update_pair_manifest(
    manifest_path: str | Path,
    report: dict[str, Any],
    expected_sha256: str | None = None,
) -> str:
    """Replace the pair manifest after verifying ownership; return the new bytes' SHA-256.

    When ``expected_sha256`` is given, the on-disk bytes must still equal the bytes this
    execution last wrote (checked before writing the temporary file and again
    immediately before ``os.replace``). This narrows, but cannot eliminate on all
    platforms, the window in which a concurrent writer could be overwritten.
    """
    path = Path(manifest_path)

    def _ownership_failure(message: str) -> PairExecutionError:
        return PairExecutionError(
            {**report, "execution": {"status": "failed", "errors": [message]}}
        )

    def _current_sha256() -> str | None:
        try:
            return hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            return None

    if expected_sha256 is not None and _current_sha256() != expected_sha256:
        raise _ownership_failure("Pair manifest bytes changed since this execution last wrote them")
    try:
        existing = _strict_json_loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        failed_report = {
            **report,
            "pair_status": "failed",
            "execution": {
                **report.get("execution", {}),
                "status": "failed",
                "errors": [
                    *report.get("execution", {}).get("errors", []),
                    f"Pair manifest could not be verified before update: {type(exc).__name__}: {exc}",
                ],
            },
        }
        raise PairExecutionError(failed_report) from exc
    if (
        not isinstance(existing, dict)
        or existing.get("schema_version") != PAIR_SCHEMA_VERSION
        or existing.get("validator_sha256") != report.get("validator_sha256")
        or existing.get("pair_id") != report.get("pair_id")
        or existing.get("configurations") != report.get("configurations")
        or existing.get("execution_id") != report.get("execution_id")
    ):
        raise PairExecutionError(
            {
                **report,
                "execution": {
                    "status": "failed",
                    "errors": ["Pair manifest ownership/provenance changed during execution"],
                },
            }
        )
    temporary = path.with_name(f".{path.name}.{report['execution_id']}.tmp")
    content = _manifest_bytes(report)
    with temporary.open("xb") as stream:
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())
    if expected_sha256 is not None and _current_sha256() != expected_sha256:
        temporary.unlink(missing_ok=True)
        raise _ownership_failure("Pair manifest bytes changed while this execution was updating them")
    os.replace(temporary, path)
    return hashlib.sha256(content).hexdigest()


def _read_json_artifact(path: Path, label: str, errors: list[str]) -> dict[str, Any] | None:
    try:
        value = _strict_json_loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        errors.append(f"{label}: missing or invalid JSON artifact {path.name}: {exc}")
        return None
    if not isinstance(value, dict):
        errors.append(f"{label}: {path.name} must contain a JSON object")
        return None
    return value


def _strict_json_loads(text: str) -> Any:
    def object_without_duplicates(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key {key!r}")
            result[key] = value
        return result

    return json.loads(text, object_pairs_hook=object_without_duplicates)


def _is_sha256(value: Any) -> bool:
    return isinstance(value, str) and _SHA256_RE.fullmatch(value) is not None


def dataset_root_matches(recorded: Any, configured: Any) -> bool:
    """Return True when a run's recorded absolute dataset root agrees with its config.

    An absolute configured root must equal the recorded root exactly. A relative
    configured root (the normal case, e.g. ``data/raw``) was resolved against the
    working directory of the execution, so it must equal the trailing components
    of the recorded root. This keeps validation independent of where the
    repository is checked out; dataset byte identity is enforced separately by
    ``dataset_manifest_sha256``.
    """
    if not isinstance(recorded, str) or not recorded or not isinstance(configured, str):
        return False
    configured_path = Path(configured)
    recorded_path = Path(recorded)
    if configured_path.is_absolute():
        return recorded_path == configured_path.resolve(strict=False)
    if not recorded_path.is_absolute():
        return False
    relative_parts = [part for part in configured_path.parts if part not in ("", ".")]
    if not relative_parts or ".." in relative_parts:
        return recorded_path == configured_path.resolve(strict=False)
    tail = recorded_path.parts[-len(relative_parts):]
    if os.name == "nt":
        return [p.lower() for p in tail] == [p.lower() for p in relative_parts]
    return list(tail) == relative_parts


def _validate_run_artifacts(
    label: str,
    run_dir: Path,
    expected_config_identity: dict[str, Any],
    expected_pair_id: str,
    errors: list[str],
    expected_execution_id: str | None = None,
) -> dict[str, Any] | None:
    from securefl.attacks.attacks import choose_malicious_clients
    from securefl.counterfactual import derive_stream_seed, stream_identifier

    required = (
        "config.json",
        "run_status.json",
        "summary.json",
        "metrics.csv",
        "counterfactual.jsonl",
    )
    missing = [name for name in required if not (run_dir / name).is_file()]
    if missing:
        errors.append(f"{label}: incomplete run directory; missing artifacts: {', '.join(missing)}")
        return None

    try:
        config = _read_json_artifact(run_dir / "config.json", label, errors)
        status = _read_json_artifact(run_dir / "run_status.json", label, errors)
        summary = _read_json_artifact(run_dir / "summary.json", label, errors)
    except OSError as exc:
        errors.append(f"{label}: cannot read run artifacts: {exc}")
        return None
    if config is None or status is None or summary is None:
        return None

    try:
        config_hash = _canonical_config_hash(config)
    except (TypeError, ValueError) as exc:
        errors.append(f"{label}: persisted config is not canonical: {exc}")
        return None

    if config_hash != expected_config_identity.get("canonical_config_sha256"):
        errors.append(f"{label}: persisted config hash is stale or mismatched")
        return None
    if summary.get("config_sha256") != config_hash:
        errors.append(f"{label}: summary config_sha256 does not match config.json")
    if status.get("status") != "completed":
        errors.append(f"{label}: run status is {status.get('status')!r}, not 'completed'")

    cf = config.get("counterfactual")
    run = config.get("run")
    data = config.get("data")
    federation = config.get("federation")
    training = config.get("training")
    expected_condition = label
    if not isinstance(cf, dict) or cf.get("condition") != expected_condition:
        errors.append(f"{label}: persisted config has incorrect counterfactual condition")
    if not isinstance(run, dict) or not isinstance(data, dict):
        errors.append(f"{label}: persisted config is missing run/data mappings")
        return None
    expected_run_dir = _destination(config)
    if (
        expected_run_dir is None
        or os.path.normcase(str(run_dir.resolve(strict=False))) != expected_run_dir
    ):
        errors.append(f"{label}: artifact directory does not match configured output destination")
    if cf.get("pair_id") != expected_pair_id:
        errors.append(f"{label}: persisted config pair_id does not match the validated pair")
    if status.get("pair_id") != expected_pair_id or summary.get("pair_id") != expected_pair_id:
        errors.append(f"{label}: pair_id is missing or inconsistent in run status/summary")
    if (
        status.get("counterfactual_condition") != label
        or summary.get("counterfactual_condition") != label
    ):
        errors.append(f"{label}: condition is missing or inconsistent in run status/summary")
    if status.get("run_name") != run.get("name") or summary.get("run_name") != run.get("name"):
        errors.append(f"{label}: run identity does not match persisted configuration")
    if status.get("seed") != run.get("seed") or summary.get("seed") != run.get("seed"):
        errors.append(f"{label}: seed does not match persisted configuration")
    if expected_execution_id is not None and (
        status.get("execution_id") != expected_execution_id
        or summary.get("execution_id") != expected_execution_id
    ):
        errors.append(
            f"{label}: run artifacts are not bound to this pair execution "
            "(execution_id missing or different; stale or replaced output?)"
        )
    attack_section = config.get("attack") if isinstance(config.get("attack"), dict) else {}
    if summary.get("attack_type") != attack_section.get("type"):
        errors.append(f"{label}: summary attack_type does not match persisted configuration")
    if summary.get("attack_execution") != "applied_to_designated_clients":
        errors.append(f"{label}: summary attack_execution is not 'applied_to_designated_clients'")
    if not isinstance(summary.get("device"), str) or not summary.get("device"):
        errors.append(f"{label}: summary device is missing")
    if summary.get("dataset") != data.get("name") or summary.get("partition") != data.get(
        "partition"
    ):
        errors.append(f"{label}: dataset identity does not match persisted configuration")
    if not dataset_root_matches(summary.get("dataset_root"), data.get("root", "")):
        errors.append(f"{label}: dataset root does not match persisted configuration")
    if summary.get("model") != config.get("model", {}).get("name"):
        errors.append(f"{label}: model identity does not match persisted configuration")
    if not isinstance(federation, dict) or not isinstance(training, dict):
        errors.append(f"{label}: persisted config is missing federation/training mappings")
        return None
    if summary.get("aggregator") != str(federation.get("aggregator", "")).lower():
        errors.append(f"{label}: aggregator does not match persisted configuration")
    if summary.get("num_clients") != data.get("num_clients"):
        errors.append(f"{label}: client count does not match persisted configuration")
    if summary.get("clients_per_round") != federation.get("clients_per_round"):
        errors.append(f"{label}: clients_per_round does not match persisted configuration")
    if summary.get("rounds") != training.get("rounds"):
        errors.append(f"{label}: round count does not match persisted configuration")
    if summary.get("random_stream_scheme") != (
        "sha256(seed:namespace:round:client_id)->64-bit seed; isolated Python/NumPy/Torch RNGs"
    ):
        errors.append(f"{label}: RNG scheme metadata is missing or inconsistent")
    if not _is_sha256(summary.get("dataset_manifest_sha256")):
        errors.append(f"{label}: malformed dataset manifest hash")
    dataset_identity = summary.get("dataset_identity")
    if not isinstance(dataset_identity, dict):
        errors.append(f"{label}: dataset byte identity metadata is missing")
    else:
        identity_bytes = (
            json.dumps(dataset_identity, indent=2, sort_keys=True, ensure_ascii=True) + "\n"
        ).encode("utf-8")
        if hashlib.sha256(identity_bytes).hexdigest() != summary.get("dataset_manifest_sha256"):
            errors.append(f"{label}: dataset identity does not match dataset_manifest_sha256")
        if dataset_identity.get("dataset") != data.get("name"):
            errors.append(f"{label}: dataset byte identity name does not match configuration")
        artifacts = dataset_identity.get("artifacts")
        if not isinstance(artifacts, list) or not artifacts:
            errors.append(f"{label}: dataset byte identity has no artifact hashes")
        elif any(
            not isinstance(item, dict)
            or not isinstance(item.get("bytes"), int)
            or not _is_sha256(item.get("sha256"))
            for item in artifacts
        ):
            errors.append(f"{label}: dataset byte identity contains malformed artifact metadata")
    if not _is_sha256(summary.get("dataset_split_sha256")):
        errors.append(f"{label}: missing or malformed dataset_split_sha256")
    split_identity = summary.get("dataset_split")
    if not isinstance(split_identity, dict):
        errors.append(f"{label}: dataset split provenance is missing")
    elif (
        split_identity.get("assignments_sha256") != summary.get("dataset_split_sha256")
        or split_identity.get("seed") != run.get("seed")
        or split_identity.get("mode") != data.get("partition")
        or split_identity.get("num_clients") != data.get("num_clients")
    ):
        errors.append(f"{label}: dataset split provenance is inconsistent with configuration")
    else:
        boundary = split_identity.get("train_test_boundary")
        if (
            not isinstance(boundary, dict)
            or not isinstance(boundary.get("training_samples"), int)
            or isinstance(boundary.get("training_samples"), bool)
            or not isinstance(boundary.get("validation_samples"), int)
            or isinstance(boundary.get("validation_samples"), bool)
            or not isinstance(boundary.get("test_samples"), int)
            or isinstance(boundary.get("test_samples"), bool)
            or boundary.get("training_samples") != split_identity.get("training_samples")
            or boundary.get("validation_samples") != split_identity.get("validation_samples")
            or boundary.get("test_samples") != split_identity.get("test_samples")
        ):
            errors.append(f"{label}: train/validation/test boundary metadata is malformed")
    if not _is_sha256(summary.get("source_manifest_sha256")):
        errors.append(f"{label}: missing or malformed source_manifest_sha256")
    if not _is_sha256(summary.get("source_revision_sha256")):
        errors.append(f"{label}: missing or malformed source_revision_sha256")
    if summary.get("source_manifest_verified") is not True:
        errors.append(f"{label}: source manifest was not verified before execution")
    if not _is_sha256(summary.get("source_sha256")):
        errors.append(f"{label}: missing or malformed source_sha256")

    records: list[dict[str, Any]] = []
    try:
        with (run_dir / "counterfactual.jsonl").open(encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, start=1):
                try:
                    record = _strict_json_loads(line)
                except (json.JSONDecodeError, ValueError) as exc:
                    errors.append(f"{label}: malformed diagnostics line {line_number}: {exc}")
                    continue
                if not isinstance(record, dict):
                    errors.append(f"{label}: diagnostics line {line_number} is not an object")
                    continue
                records.append(record)
    except OSError as exc:
        errors.append(f"{label}: cannot read diagnostics: {exc}")
        return None

    if not records:
        errors.append(f"{label}: counterfactual diagnostics are empty")
        return None
    for record in records:
        if record.get("pair_id") != expected_pair_id:
            errors.append(f"{label}: diagnostic record has missing or incorrect pair_id")
        if record.get("condition") != label:
            errors.append(f"{label}: diagnostic record has missing or incorrect condition")
        if record.get("seed") != run.get("seed"):
            errors.append(f"{label}: diagnostic record seed does not match config")
        if expected_execution_id is not None and record.get("execution_id") != expected_execution_id:
            errors.append(f"{label}: diagnostic record is not bound to this pair execution")
        if record.get("record_type") == "execution_failure":
            errors.append(f"{label}: diagnostics contain an execution_failure record")
        elif record.get("record_type") not in {"client_update", "round_state", "shadow_replay"}:
            errors.append(
                f"{label}: unexpected diagnostic record type {record.get('record_type')!r}"
            )

    round_states: dict[int, dict[str, Any]] = {}
    client_updates: dict[tuple[int, int], dict[str, Any]] = {}
    shadow_replays: dict[tuple[int, int], dict[str, Any]] = {}
    for record in records:
        record_type = record.get("record_type")
        round_index = record.get("round_index")
        if isinstance(round_index, bool) or not isinstance(round_index, int) or round_index < 1:
            if record_type != "execution_failure":
                errors.append(f"{label}: invalid round_index in {record_type!r} diagnostic")
            continue
        if record_type == "round_state":
            if round_index in round_states:
                errors.append(f"{label}: duplicate round_state artifact for round {round_index}")
            round_states[round_index] = record
        elif record_type in {"client_update", "shadow_replay"}:
            client_id = record.get("client_id")
            if isinstance(client_id, bool) or not isinstance(client_id, int):
                errors.append(f"{label}: invalid client_id in {record_type!r} diagnostic")
                continue
            target = client_updates if record_type == "client_update" else shadow_replays
            key = (round_index, client_id)
            if key in target:
                errors.append(f"{label}: duplicate {record_type} artifact for round/client {key}")
            target[key] = record

    rounds = training.get("rounds")
    num_clients = data.get("num_clients")
    designated_ids = summary.get("designated_malicious_clients")
    if (
        not isinstance(designated_ids, list)
        or any(
            isinstance(client_id, bool)
            or not isinstance(client_id, int)
            or client_id < 0
            or client_id >= num_clients
            for client_id in designated_ids
        )
        or len(designated_ids) != len(set(designated_ids))
    ):
        errors.append(f"{label}: malformed designated malicious-client identities")
        designated_ids = []
    else:
        expected_designated = sorted(
            choose_malicious_clients(
                num_clients,
                float(config["attack"].get("malicious_fraction", 0.0)),
                run["seed"],
            )
        )
        if designated_ids != expected_designated:
            errors.append(
                f"{label}: designated malicious clients do not match seed/config derivation"
            )
    if isinstance(rounds, int) and not isinstance(rounds, bool):
        expected_rounds = set(range(1, rounds + 1))
        if set(round_states) != expected_rounds:
            errors.append(f"{label}: round_state rounds are incomplete or unexpected")
        artifact_rounds = {key[0] for key in client_updates}
        if artifact_rounds != expected_rounds:
            errors.append(f"{label}: client-update records contain missing or stale rounds")

    for round_index, round_record in round_states.items():
        participants = round_record.get("participants")
        if not isinstance(participants, list) or any(
            isinstance(client_id, bool)
            or not isinstance(client_id, int)
            or client_id < 0
            or client_id >= num_clients
            for client_id in participants
        ):
            errors.append(f"{label}: round {round_index} has malformed participants")
            continue
        if len(participants) != len(set(participants)):
            errors.append(f"{label}: round {round_index} lists duplicate participants")
        active_malicious = round_record.get("active_malicious_clients")
        if (
            not isinstance(active_malicious, list)
            or any(client_id not in participants for client_id in active_malicious)
            or len(active_malicious) != len(set(active_malicious))
        ):
            errors.append(f"{label}: round {round_index} has malformed active malicious clients")
            active_malicious = []
        if round_record.get("designated_malicious_clients") != designated_ids:
            errors.append(
                f"{label}: round {round_index} designated malicious clients do not match summary"
            )
        expected_active_malicious = set(participants) & set(designated_ids)
        if set(active_malicious) != expected_active_malicious:
            errors.append(
                f"{label}: round {round_index} active malicious clients do not match designation"
            )
        expected_client_keys = {(round_index, client_id) for client_id in participants}
        actual_client_keys = {key for key in client_updates if key[0] == round_index}
        if expected_client_keys != actual_client_keys:
            errors.append(
                f"{label}: round {round_index} client-update records do not match participants"
            )
        expected_stream_ids = {
            str(client_id): client_updates[(round_index, client_id)].get("random_stream_id")
            for client_id in participants
            if (round_index, client_id) in client_updates
        }
        if round_record.get("random_stream_ids") != expected_stream_ids:
            errors.append(
                f"{label}: round {round_index} RNG stream index does not match client records"
            )
        if not _is_sha256(round_record.get("global_state_before_sha256")) or not _is_sha256(
            round_record.get("global_state_after_sha256")
        ):
            errors.append(
                f"{label}: round {round_index} has missing or malformed global-state hashes"
            )
        for client_id in participants:
            update = client_updates.get((round_index, client_id))
            if update is None:
                continue
            for hash_field in (
                "global_state_sha256",
                "local_model_state_sha256",
                "client_update_sha256",
                "submitted_model_state_sha256",
                "submitted_update_sha256",
            ):
                if not _is_sha256(update.get(hash_field)):
                    errors.append(
                        f"{label}: round {round_index} client {client_id} has invalid {hash_field}"
                    )
            if update.get("global_state_sha256") != round_record.get("global_state_before_sha256"):
                errors.append(f"{label}: round/client global-state hash join failed")
            stream_id = update.get("random_stream_id")
            expected_stream = stream_identifier(
                run["seed"], "local_training", round_index, client_id
            )
            expected_stream_seed = derive_stream_seed(
                run["seed"], "local_training", round_index, client_id
            )
            if (
                stream_id != expected_stream
                or update.get("random_stream_seed") != expected_stream_seed
            ):
                errors.append(
                    f"{label}: incorrect RNG provenance for round/client {(round_index, client_id)}"
                )
            if update.get("client_role") not in {"honest", "malicious"}:
                errors.append(
                    f"{label}: invalid client role for round/client {(round_index, client_id)}"
                )
            expected_role = "malicious" if client_id in expected_active_malicious else "honest"
            if update.get("client_role") != expected_role:
                errors.append(
                    f"{label}: client role does not match round designation for {(round_index, client_id)}"
                )

    if sorted(summary.get("malicious_clients") or []) != sorted(designated_ids) or not isinstance(
        summary.get("malicious_clients"), list
    ):
        errors.append(f"{label}: summary malicious_clients does not match designated identities")
    for round_index in sorted(round_states):
        following = round_states.get(round_index + 1)
        if following is not None and following.get("global_state_before_sha256") != round_states[
            round_index
        ].get("global_state_after_sha256"):
            errors.append(
                f"{label}: global-state chain broken between rounds {round_index} and "
                f"{round_index + 1}"
            )

    if label == "C2":
        if any(record.get("trajectory_preserved") is not True for record in round_states.values()):
            errors.append("C2: a round does not assert trajectory preservation")
        expected_shadow_keys = {
            key
            for key, update in client_updates.items()
            if update.get("client_role") == "malicious"
        }
        if set(shadow_replays) != expected_shadow_keys:
            errors.append("C2: shadow replay records do not match malicious client updates")
        for key, replay in shadow_replays.items():
            if (
                not _is_sha256(replay.get("actual_update_sha256"))
                or not _is_sha256(replay.get("honest_update_sha256"))
                or not _is_sha256(replay.get("shadow_aggregate_sha256"))
            ):
                errors.append(f"C2: malformed shadow hashes for round/client {key}")
            update = client_updates.get(key)
            round_state = round_states.get(key[0])
            if update is None or round_state is None:
                errors.append(f"C2: shadow replay has no corresponding actual update/round {key}")
                continue
            if replay.get("actual_random_stream_id") != update.get("random_stream_id"):
                errors.append(f"C2: actual/replay stream mismatch for round/client {key}")
            if replay.get("honest_replay_random_stream_id") != update.get("random_stream_id"):
                errors.append(f"C2: replay stream provenance mismatch for round/client {key}")
            if replay.get("stream_match") is not True:
                errors.append(f"C2: replay stream-match flag is false for round/client {key}")
            if replay.get("actual_update_sha256") != update.get("submitted_update_sha256"):
                errors.append(f"C2: replay actual-update hash does not join for round/client {key}")
            if replay.get("round_global_state_before_sha256") != round_state.get(
                "global_state_before_sha256"
            ):
                errors.append(f"C2: replay round-start hash does not join for round/client {key}")
            if (
                replay.get("trajectory_preserved") is not True
                or replay.get("c1_global_state_sha256_before_shadow")
                != replay.get("c1_global_state_sha256_after_shadow")
                or replay.get("c1_global_state_sha256_after_shadow")
                != round_state.get("global_state_after_sha256")
            ):
                errors.append(f"C2: actual trajectory mutation reported for round/client {key}")
            if replay.get("shadow_aggregate_sha256") != round_state.get("shadow_aggregate_sha256"):
                errors.append(
                    f"C2: replay shadow aggregate hash does not join for round/client {key}"
                )
            if not _is_sha256(replay.get("shadow_update_sha256")) or replay.get(
                "shadow_update_sha256"
            ) != round_state.get("shadow_update_sha256"):
                errors.append(f"C2: replay shadow update hash does not join for round/client {key}")
        shadow_hashes = [
            round_states[index].get("shadow_aggregate_sha256") for index in sorted(round_states)
        ]
        shadow_update_hashes = [
            round_states[index].get("shadow_update_sha256") for index in sorted(round_states)
        ]
        if any(not _is_sha256(value) for value in shadow_hashes):
            errors.append("C2: missing or malformed per-round shadow aggregate hash")
        if any(not _is_sha256(value) for value in shadow_update_hashes):
            errors.append("C2: missing or malformed per-round shadow update hash")
        if summary.get("shadow_aggregate_hashes") != shadow_hashes:
            errors.append("C2: summary shadow hashes do not match round diagnostics")
        for round_index, round_record in round_states.items():
            expected_shadow_streams = {
                str(client_id): replay.get("honest_replay_random_stream_id")
                for (replay_round, client_id), replay in shadow_replays.items()
                if replay_round == round_index
            }
            if round_record.get("shadow_random_stream_ids") != expected_shadow_streams:
                errors.append(
                    f"C2: round {round_index} shadow RNG index does not match replay records"
                )
    else:
        if shadow_replays or summary.get("shadow_aggregate_hashes") not in ([], None):
            errors.append("C1: unexpected C2 shadow artifacts are present")

    try:
        with (run_dir / "metrics.csv").open(encoding="utf-8-sig", newline="") as stream:
            metric_rows = list(csv.DictReader(stream))
    except OSError as exc:
        errors.append(f"{label}: cannot read metrics.csv: {exc}")
        metric_rows = []
    evaluation_rounds = []
    for row in metric_rows:
        if row.get("accuracy") in (None, ""):
            continue
        try:
            round_value = int(row["round"])
            accuracy = float(row["accuracy"])
            macro_f1 = float(row["macro_f1"])
        except (KeyError, TypeError, ValueError):
            errors.append(f"{label}: malformed evaluation metrics row")
            continue
        if not math.isfinite(accuracy) or not math.isfinite(macro_f1):
            errors.append(f"{label}: non-finite evaluation metric")
        evaluation_rounds.append(round_value)
    if evaluation_rounds != list(range(1, len(round_states) + 1)):
        errors.append(f"{label}: evaluation metric rows are missing, duplicated, or out of order")

    return {
        "run_dir": str(run_dir.resolve(strict=False)),
        "run_name": run.get("name"),
        "condition": label,
        "pair_id": expected_pair_id,
        "config_sha256": config_hash,
        "config_file_sha256": hashlib.sha256((run_dir / "config.json").read_bytes()).hexdigest(),
        "status": status.get("status"),
        "status_sha256": hashlib.sha256((run_dir / "run_status.json").read_bytes()).hexdigest(),
        "seed": run.get("seed"),
        "dataset": data.get("name"),
        "dataset_root": summary.get("dataset_root"),
        "dataset_manifest_sha256": summary.get("dataset_manifest_sha256"),
        "dataset_split_sha256": summary.get("dataset_split_sha256"),
        "source_sha256": summary.get("source_sha256"),
        "source_manifest_sha256": summary.get("source_manifest_sha256"),
        "source_revision_sha256": summary.get("source_revision_sha256"),
        "rounds": len(round_states),
        "client_update_count": len(client_updates),
        "shadow_replay_count": len(shadow_replays),
        "diagnostics_sha256": hashlib.sha256(
            (run_dir / "counterfactual.jsonl").read_bytes()
        ).hexdigest(),
        "summary_sha256": hashlib.sha256((run_dir / "summary.json").read_bytes()).hexdigest(),
        "metrics_sha256": hashlib.sha256((run_dir / "metrics.csv").read_bytes()).hexdigest(),
    }


def validate_pair_artifacts(
    c1_run_dir: str | Path,
    c2_run_dir: str | Path,
    expected_report: dict[str, Any],
) -> dict[str, Any]:
    """Validate persisted C1/C2 outputs and return a hash-linked artifact report."""
    errors: list[str] = []
    pair_id = expected_report.get("pair_id")
    if not isinstance(pair_id, str) or not pair_id:
        raise ValueError("expected_report must contain a valid pair_id")
    run_details = {}
    for label, run_dir in (("C1", Path(c1_run_dir)), ("C2", Path(c2_run_dir))):
        identity = expected_report.get("configurations", {}).get(label)
        if not isinstance(identity, dict):
            errors.append(f"{label}: expected config identity missing from pair report")
            continue
        run_details[label] = _validate_run_artifacts(
            label,
            run_dir,
            identity,
            pair_id,
            errors,
            expected_execution_id=expected_report.get("execution_id"),
        )

    c1, c2 = run_details.get("C1"), run_details.get("C2")
    if c1 is not None and c2 is not None:
        for field in (
            "pair_id",
            "seed",
            "dataset",
            "dataset_root",
            "dataset_manifest_sha256",
            "dataset_split_sha256",
            "source_manifest_sha256",
            "source_revision_sha256",
            "rounds",
        ):
            if c1.get(field) != c2.get(field):
                errors.append(
                    f"Runtime pair mismatch in {field}: C1={c1.get(field)!r}; C2={c2.get(field)!r}"
                )
        if c1.get("source_sha256") != c2.get("source_sha256"):
            errors.append("C1/C2 source code fingerprints differ")

        prior_validation = expected_report.get("artifact_validation", {})
        prior_runs = prior_validation.get("runs", {}) if isinstance(prior_validation, dict) else {}
        for label in ("C1", "C2"):
            prior = prior_runs.get(label) if isinstance(prior_runs, dict) else None
            current = run_details.get(label)
            if not isinstance(prior, dict) or not isinstance(current, dict):
                continue
            for field in (
                "config_file_sha256",
                "status_sha256",
                "summary_sha256",
                "metrics_sha256",
                "diagnostics_sha256",
            ):
                if prior.get(field) != current.get(field):
                    errors.append(
                        f"{label}: persisted {field} changed since prior artifact validation"
                    )

        c1_records = _load_diagnostics_for_pair(Path(c1_run_dir), "C1", errors)
        c2_records = _load_diagnostics_for_pair(Path(c2_run_dir), "C2", errors)
        if c1_records is not None and c2_records is not None:
            c1_updates = {
                (record["round_index"], record["client_id"]): record
                for record in c1_records
                if record.get("record_type") == "client_update"
                and isinstance(record.get("round_index"), int)
                and isinstance(record.get("client_id"), int)
            }
            c2_updates = {
                (record["round_index"], record["client_id"]): record
                for record in c2_records
                if record.get("record_type") == "client_update"
                and isinstance(record.get("round_index"), int)
                and isinstance(record.get("client_id"), int)
            }
            if set(c1_updates) != set(c2_updates):
                errors.append("C1/C2 actual client update records have different round/client keys")
            for key in sorted(set(c1_updates) & set(c2_updates)):
                for field in (
                    "random_stream_id",
                    "random_stream_seed",
                    "global_state_sha256",
                    "local_model_state_sha256",
                    "client_update_sha256",
                    "submitted_model_state_sha256",
                    "submitted_update_sha256",
                ):
                    if c1_updates[key].get(field) != c2_updates[key].get(field):
                        errors.append(f"C1/C2 round/client {key} mismatch in {field}")
            c1_rounds = {
                record["round_index"]: record
                for record in c1_records
                if record.get("record_type") == "round_state"
                and isinstance(record.get("round_index"), int)
            }
            c2_rounds = {
                record["round_index"]: record
                for record in c2_records
                if record.get("record_type") == "round_state"
                and isinstance(record.get("round_index"), int)
            }
            if set(c1_rounds) != set(c2_rounds):
                errors.append("C1/C2 round-state records have different round keys")
            for round_index in sorted(set(c1_rounds) & set(c2_rounds)):
                for field in (
                    "participants",
                    "active_malicious_clients",
                    "global_state_before_sha256",
                    "global_state_after_sha256",
                ):
                    if c1_rounds[round_index].get(field) != c2_rounds[round_index].get(field):
                        errors.append(f"C1/C2 round {round_index} mismatch in {field}")

    if c1 is not None and c2 is not None:
        c1_dataset_hash = c1.get("dataset_manifest_sha256")
        if c1_dataset_hash is None:
            warnings = [
                "Dataset configuration identity matched, but no runtime dataset manifest hash was recorded."
            ]
        else:
            warnings = []
    else:
        warnings = []
    errors = sorted(set(errors))
    return {
        "schema_version": "securefl-c1-c2-artifact-validation/v1",
        "pair_id": pair_id,
        "runs": run_details,
        "validation": {"valid": not errors, "errors": errors, "warnings": warnings},
    }


def _load_diagnostics_for_pair(
    run_dir: Path, label: str, errors: list[str]
) -> list[dict[str, Any]] | None:
    try:
        with (run_dir / "counterfactual.jsonl").open(encoding="utf-8") as stream:
            values = [_strict_json_loads(line) for line in stream]
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        errors.append(f"{label}: cannot reload diagnostics for pair comparison: {exc}")
        return None
    return [value for value in values if isinstance(value, dict)]


def _call_runner(runner: Callable[..., Any], config: dict[str, Any], execution_id: str) -> Any:
    """Call ``runner`` with ``execution_id`` when it accepts that keyword argument."""
    import inspect

    try:
        parameters = inspect.signature(runner).parameters
    except (TypeError, ValueError):
        parameters = {}
    accepts = "execution_id" in parameters or any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD for parameter in parameters.values()
    )
    return runner(config, execution_id=execution_id) if accepts else runner(config)


def run_validated_pair(
    c1_path: str | Path,
    c2_path: str | Path,
    manifest_path: str | Path,
    runner: Callable[..., Any],
) -> tuple[dict[str, Any], Any, Any]:
    """Validate, persist provenance, execute both runs, then validate their artifacts.

    The pair's ``execution_id`` is passed to runners that accept it, and artifact
    validation then requires every run artifact to carry that same token. Ordinary
    exceptions mark the pair ``failed``/``partial``; ``KeyboardInterrupt`` and other
    ``BaseException`` interruptions mark it ``interrupted`` before re-raising. A hard
    process kill cannot be recorded; such a manifest remains ``running`` and must be
    treated as incomplete (see ``reconcile_pair_manifest``).
    """
    try:
        report, c1_config, c2_config = _validate_pair_files(c1_path, c2_path)
    except PairValidationError as exc:
        write_pair_manifest(exc.report, manifest_path)
        raise
    report["pair_status"] = "validated"
    report["execution_id"] = uuid.uuid4().hex
    report["execution"] = {
        "status": "not_started",
        "C1": {"status": "pending", "run_dir": None},
        "C2": {"status": "pending", "run_dir": None},
        "errors": [],
    }
    write_pair_manifest(report, manifest_path)
    manifest_sha = hashlib.sha256(Path(manifest_path).read_bytes()).hexdigest()
    assert c1_config is not None and c2_config is not None
    report["pair_status"] = "running"
    report["execution"]["status"] = "running"
    manifest_sha = _update_pair_manifest(manifest_path, report, manifest_sha)

    results: dict[str, Any] = {}
    for label, config in (("C1", c1_config), ("C2", c2_config)):
        try:
            result = _call_runner(runner, config, report["execution_id"])
        except Exception as exc:
            report["execution"][label] = {
                "status": "failed",
                "run_dir": str(_destination(config)),
                "error_type": type(exc).__name__,
                "error": str(exc),
            }
            report["execution"]["errors"].append(
                f"{label} execution failed: {type(exc).__name__}: {exc}"
            )
            report["execution"]["status"] = "partial" if label == "C2" else "failed"
            report["pair_status"] = "partial" if label == "C2" else "failed"
            _update_pair_manifest(manifest_path, report, manifest_sha)
            raise PairExecutionError(report) from exc
        except BaseException as exc:
            report["execution"][label] = {
                "status": "interrupted",
                "run_dir": str(_destination(config)),
                "error_type": type(exc).__name__,
                "error": str(exc),
            }
            report["execution"]["errors"].append(
                f"{label} execution interrupted: {type(exc).__name__}"
            )
            report["execution"]["status"] = "interrupted"
            report["pair_status"] = "interrupted"
            try:
                _update_pair_manifest(manifest_path, report, manifest_sha)
            except Exception:  # noqa: BLE001 - never mask the interruption itself
                pass
            raise exc
        results[label] = result
        report["execution"][label] = {"status": "completed", "run_dir": str(result)}
        manifest_sha = _update_pair_manifest(manifest_path, report, manifest_sha)

    try:
        artifact_report = validate_pair_artifacts(results["C1"], results["C2"], report)
    except Exception as exc:
        report["pair_status"] = "invalid"
        report["execution"]["status"] = "invalid"
        report["execution"]["errors"].append(
            f"Artifact validation failed unexpectedly: {type(exc).__name__}: {exc}"
        )
        _update_pair_manifest(manifest_path, report, manifest_sha)
        raise PairExecutionError(report) from exc
    report["artifact_validation"] = artifact_report
    if not artifact_report["validation"]["valid"]:
        report["pair_status"] = "invalid"
        report["execution"]["status"] = "invalid"
        report["execution"]["errors"].extend(artifact_report["validation"]["errors"])
        _update_pair_manifest(manifest_path, report, manifest_sha)
        raise PairExecutionError(report)

    report["pair_status"] = "completed"
    report["execution"]["status"] = "completed"
    _update_pair_manifest(manifest_path, report, manifest_sha)
    return report, results["C1"], results["C2"]


def reconcile_pair_manifest(manifest_path: str | Path) -> dict[str, Any]:
    """Classify a pair manifest left behind by an earlier invocation (read-only).

    Returns ``{"pair_status": ..., "classification": ..., "reasons": [...]}`` where the
    classification is ``completed`` only when the manifest says ``completed`` and a
    fresh artifact validation of both run directories against the manifest succeeds.
    A manifest still marked ``running``/``validated`` is ``incomplete`` (the process
    was killed or is still running); nothing is modified or deleted.
    """
    path = Path(manifest_path)
    report = _strict_json_loads(path.read_text(encoding="utf-8"))
    status = report.get("pair_status")
    reasons: list[str] = []
    if status in {"running", "validated"}:
        reasons.append(
            "Manifest was never finalized; the execution was killed or is still running"
        )
        return {"pair_status": status, "classification": "incomplete", "reasons": reasons}
    if status != "completed":
        reasons.extend(report.get("execution", {}).get("errors", []))
        return {"pair_status": status, "classification": "not_completed", "reasons": reasons}
    execution = report.get("execution", {})
    c1_dir = execution.get("C1", {}).get("run_dir")
    c2_dir = execution.get("C2", {}).get("run_dir")
    revalidation = validate_pair_artifacts(c1_dir, c2_dir, report)
    if not revalidation["validation"]["valid"]:
        return {
            "pair_status": status,
            "classification": "completed_but_artifacts_changed",
            "reasons": revalidation["validation"]["errors"],
        }
    return {"pair_status": status, "classification": "completed", "reasons": []}

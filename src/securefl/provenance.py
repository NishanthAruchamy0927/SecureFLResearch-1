from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SOURCE_MANIFEST_SCHEMA_VERSION = 2
# Schema 1 hashed raw bytes, so the same Git content checked out with CRLF (Windows
# core.autocrlf=true) and LF produced different digests. Schema 2 hashes text with
# CRLF normalized to LF. Schema-1 manifests remain verifiable with raw-byte hashing.
SUPPORTED_SOURCE_MANIFEST_SCHEMAS = {1, 2}
SOURCE_MANIFEST_NAME = "SOURCE_REVISION_MANIFEST.json"
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SOURCE_EXTENSIONS = {
    ".cfg",
    ".css",
    ".html",
    ".ini",
    ".js",
    ".jsx",
    ".json",
    ".lock",
    ".md",
    ".ps1",
    ".py",
    ".pyi",
    ".sh",
    ".toml",
    ".ts",
    ".tsx",
    ".txt",
    ".yaml",
    ".yml",
}
_EXCLUDED_DIRECTORIES = {
    ".git",
    ".idea",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    ".vscode",
    "__pycache__",
    "build",
    "coverage",
    "dist",
    "env",
    "mypy_cache",
    "node_modules",
    "target",
    ".tox",
    "venv",
}
_EXCLUDED_SUFFIXES = {".bak", ".key", ".log", ".pem", ".p12", ".pfx", ".tmp"}
_EXCLUDED_NAMES = {
    "credentials",
    "credentials.json",
    "id_rsa",
    "id_ed25519",
    "secrets",
    "secrets.json",
}


def _file_sha256(path: Path, schema_version: int = SOURCE_MANIFEST_SCHEMA_VERSION) -> str:
    data = path.read_bytes()
    if schema_version >= 2:
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def _excluded_source_path(relative: Path) -> bool:
    parts = tuple(part.casefold() for part in relative.parts)
    name = relative.name.casefold()
    if any(part in _EXCLUDED_DIRECTORIES for part in parts):
        return True
    if parts and (
        parts[0].startswith("results") or parts[0].startswith("backups") or parts[0] == "outputs"
    ):
        return True
    if parts[:2] == ("reports", "generated"):
        return True
    if any(part.endswith(".egg-info") for part in parts):
        return True
    if len(parts) > 1 and parts[0] == "data" and parts[1] in {"raw", "processed"}:
        return True
    if name == ".env" or name.startswith(".env."):
        return True
    if (
        name in _EXCLUDED_NAMES
        or name.startswith(("credentials.", "secrets."))
        or ".local." in name
        or name.endswith(tuple(_EXCLUDED_SUFFIXES))
    ):
        return True
    if name.startswith("source_revision_manifest") and name.endswith(".json"):
        return True
    if name == "manifest.json" and parts and parts[0] == "data":
        return True
    if name.endswith("_dataset_identity.json"):
        return True
    return relative.as_posix() == "reports/SOURCE_DATASET_REPRODUCIBILITY_REPORT.md"


def _source_files(root: Path) -> list[Path]:
    files = []
    for current, directories, filenames in os.walk(root, topdown=True, followlinks=False):
        current_path = Path(current)
        relative_directory = current_path.relative_to(root)
        directories[:] = sorted(
            name
            for name in directories
            if not (current_path / name).is_symlink()
            and not _excluded_source_path(relative_directory / name)
        )
        for name in sorted(filenames):
            path = current_path / name
            if path.is_symlink() or path.suffix.lower() not in _SOURCE_EXTENSIONS:
                continue
            relative = path.relative_to(root)
            if not _excluded_source_path(relative):
                files.append(path)
    return sorted(files, key=lambda path: path.relative_to(root).as_posix())


def _aggregate_digest(files: list[dict[str, str]]) -> str:
    digest = hashlib.sha256()
    for entry in files:
        digest.update(entry["path"].encode("utf-8"))
        digest.update(b"\0")
        digest.update(entry["sha256"].encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def _vcs_revision(root: Path) -> str:
    """Return a description of the Git commit when available (informational only)."""
    import subprocess

    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, timeout=10
        )
    except (OSError, subprocess.SubprocessError):
        return "content-addressed snapshot; no VCS revision available"
    if commit.returncode != 0 or not commit.stdout.strip():
        return "content-addressed snapshot; no VCS revision available"
    return (
        f"content-addressed snapshot; working tree based on git commit {commit.stdout.strip()} "
        "(uncommitted changes, if any, are captured by the per-file hashes)"
    )


def build_source_manifest(root: str | Path, *, created_at_utc: str | None = None) -> dict[str, Any]:
    root_path = Path(root).resolve()
    files = []
    for path in _source_files(root_path):
        relative = path.relative_to(root_path).as_posix()
        files.append(
            {
                "path": relative,
                "sha256": _file_sha256(path),
            }
        )
    return {
        "manifest_type": "SecureFLResearch source-content revision",
        "schema_version": SOURCE_MANIFEST_SCHEMA_VERSION,
        "created_at_utc": created_at_utc or datetime.now(timezone.utc).isoformat(),
        "source_revision": _vcs_revision(root_path),
        "line_ending_normalization": "CRLF->LF before hashing (schema 2)",
        "scope": {
            "included_extensions": sorted(_SOURCE_EXTENSIONS),
            "excluded_categories": [
                "version-control, editor, cache, build, and virtual-environment directories",
                "root-level result and backup trees, generated output trees, and reports/generated",
                "raw and processed dataset bytes",
                "secret-named and machine-local files, including environment files and key material",
                "dataset/source manifest snapshots and the self-referential reproducibility report",
            ],
        },
        "aggregate_sha256": _aggregate_digest(files),
        "files": files,
    }


def source_manifest_path(root: str | Path) -> Path:
    return Path(root).resolve() / "reports" / SOURCE_MANIFEST_NAME


def verify_source_manifest(
    root: str | Path, manifest_path: str | Path | None = None
) -> dict[str, Any]:
    root_path = Path(root).resolve()
    manifest_file = (
        Path(manifest_path).resolve()
        if manifest_path is not None
        else source_manifest_path(root_path)
    )
    errors: list[str] = []
    try:
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {
            "valid": False,
            "manifest_path": str(manifest_file),
            "errors": [f"Cannot read source manifest: {exc}"],
            "changed_files": [],
            "missing_files": [],
            "unexpected_files": [],
        }

    if not isinstance(manifest, dict):
        return {
            "valid": False,
            "manifest_path": str(manifest_file),
            "errors": ["Source manifest must be a JSON object"],
            "changed_files": [],
            "missing_files": [],
            "unexpected_files": [],
        }
    schema_version = manifest.get("schema_version")
    if schema_version not in SUPPORTED_SOURCE_MANIFEST_SCHEMAS:
        errors.append(
            f"Unsupported source manifest schema_version: {manifest.get('schema_version')!r}"
        )
    if not isinstance(manifest.get("files"), list):
        errors.append("Source manifest files must be a list")
        manifest_entries: list[dict[str, str]] = []
    else:
        manifest_entries = manifest["files"]

    expected: dict[str, str] = {}
    for index, entry in enumerate(manifest_entries):
        if not isinstance(entry, dict):
            errors.append(f"Manifest entry {index} must be an object")
            continue
        relative = entry.get("path")
        digest = entry.get("sha256")
        if not isinstance(relative, str) or not relative or "\\" in relative:
            errors.append(f"Manifest entry {index} has an invalid relative path")
            continue
        candidate = Path(relative)
        if candidate.is_absolute() or ".." in candidate.parts:
            errors.append(f"Manifest entry {index} escapes the project root")
            continue
        if relative in expected:
            errors.append(f"Duplicate manifest path: {relative}")
            continue
        if not isinstance(digest, str) or not _SHA256_RE.fullmatch(digest):
            errors.append(f"Manifest entry {index} has an invalid SHA-256")
            continue
        expected[relative] = digest

    current: dict[str, str] = {}
    for path in _source_files(root_path):
        relative = path.relative_to(root_path).as_posix()
        current[relative] = _file_sha256(
            path, schema_version if schema_version in SUPPORTED_SOURCE_MANIFEST_SCHEMAS else 2
        )

    manifest_paths = set(expected)
    current_paths = set(current)
    missing_files = sorted(manifest_paths - current_paths)
    unexpected_files = sorted(current_paths - manifest_paths)
    changed_files = [
        {
            "path": relative,
            "expected_sha256": expected[relative],
            "actual_sha256": current[relative],
        }
        for relative in sorted(manifest_paths & current_paths)
        if expected[relative] != current[relative]
    ]
    if missing_files:
        errors.append(f"Manifest lists {len(missing_files)} missing project file(s)")
    if unexpected_files:
        errors.append(f"Project has {len(unexpected_files)} unmanifested source file(s)")
    if changed_files:
        errors.append(f"{len(changed_files)} source file hash(es) changed")
    if manifest.get("aggregate_sha256") != _aggregate_digest(
        [{"path": path, "sha256": expected[path]} for path in sorted(expected)]
    ):
        errors.append("Source manifest aggregate_sha256 does not match its entries")

    return {
        "valid": not errors,
        "manifest_path": str(manifest_file),
        "manifest_sha256": (
            hashlib.sha256(manifest_file.read_bytes()).hexdigest()
            if manifest_file.is_file()
            else None
        ),
        "source_revision_sha256": manifest.get("aggregate_sha256"),
        "file_count": len(expected),
        "errors": errors,
        "changed_files": changed_files,
        "missing_files": missing_files,
        "unexpected_files": unexpected_files,
    }


def write_source_manifest(
    root: str | Path,
    manifest_path: str | Path | None = None,
    *,
    preserve_existing_to: str | Path | None = None,
) -> Path:
    root_path = Path(root).resolve()
    output = (
        Path(manifest_path).resolve()
        if manifest_path is not None
        else source_manifest_path(root_path)
    )
    output.parent.mkdir(parents=True, exist_ok=True)

    if output.exists():
        if preserve_existing_to is None:
            raise FileExistsError(
                f"Refusing to overwrite existing source manifest without an archive: {output}"
            )
        archive = Path(preserve_existing_to).resolve()
        if archive == output or archive.exists():
            raise FileExistsError(
                f"Source manifest archive already exists or aliases output: {archive}"
            )
        archive.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(output, archive)

    manifest = build_source_manifest(root_path)
    content = json.dumps(manifest, indent=2, ensure_ascii=True) + "\n"
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=output.parent,
            prefix=f".{output.name}.",
            suffix=".tmp",
            delete=False,
        ) as stream:
            temporary_path = Path(stream.name)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_path, output)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()
    return output

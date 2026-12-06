from __future__ import annotations

import hashlib
import json
import os
import re
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

from torch.utils.data import Dataset
from torchvision import datasets, transforms

DATASET_IDENTITY_SCHEMA_VERSION = 1
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_DATASET_SOURCES = {
    "mnist": {
        "loader": "torchvision.datasets.MNIST",
        "dataset_version": None,
        "version_note": "The inspected upstream loader lists IDX resources but no release version.",
        "official_source_urls": [
            "https://ossci-datasets.s3.amazonaws.com/mnist/",
            "http://yann.lecun.com/exdb/mnist/",
        ],
        "transform": (
            "torchvision.transforms.Compose(ToTensor, Normalize(mean=(0.1307,), std=(0.3081,)))"
        ),
    },
    "cifar10": {
        "loader": "torchvision.datasets.CIFAR10",
        "dataset_version": None,
        "version_note": "The inspected upstream loader does not expose a release version.",
        "official_source_urls": ["https://www.cs.toronto.edu/~kriz/cifar-10-python.tar.gz"],
        "transform": (
            "torchvision.transforms.Compose(ToTensor, "
            "Normalize(mean=(0.4914,0.4822,0.4465), "
            "std=(0.2470,0.2435,0.2616)))"
        ),
    },
}


class MaterializedDataset(Dataset):
    """In-memory tensors produced by applying a deterministic transform once.

    ``ToTensor`` followed by ``Normalize`` is a deterministic, per-sample function, so
    materializing it once yields exactly the tensors that per-item transformation
    would produce; it only removes repeated PIL decoding from every training epoch.
    ``targets`` is kept so that partitioners can read labels.
    """

    def __init__(self, inputs, targets):
        import torch

        if len(inputs) != len(targets):
            raise ValueError("inputs and targets must have the same length")
        self.inputs = inputs
        self.targets = torch.as_tensor(targets, dtype=torch.int64)

    def __len__(self) -> int:
        return len(self.targets)

    def __getitem__(self, index):
        return self.inputs[index], int(self.targets[index])


def materialize(dataset) -> MaterializedDataset:
    """Apply the dataset's transform to every sample once and keep the tensors."""
    import torch

    inputs, targets = [], []
    for index in range(len(dataset)):
        x, y = dataset[index]
        inputs.append(x)
        targets.append(int(y))
    return MaterializedDataset(torch.stack(inputs), targets)


_MATERIALIZED_CACHE: dict[tuple[str, str], tuple[Dataset, Dataset]] = {}


def load_dataset(
    name: str, root: str | Path, download: bool = True, *, in_memory: bool = False
) -> tuple[Dataset, Dataset]:
    """Load the official train/test sets.

    With ``in_memory=True`` the transformed tensors are materialized once per process and
    cached; values are identical to on-the-fly transformation.
    """
    if in_memory:
        key = (name.lower(), str(Path(root).resolve(strict=False)))
        if key not in _MATERIALIZED_CACHE:
            train, test = load_dataset(name, root, download, in_memory=False)
            _MATERIALIZED_CACHE[key] = (materialize(train), materialize(test))
        return _MATERIALIZED_CACHE[key]
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    name = name.lower()
    if name == "mnist":
        tfm = transforms.Compose(
            [transforms.ToTensor(), transforms.Normalize((0.1307,), (0.3081,))]
        )
        train = datasets.MNIST(root, train=True, download=download, transform=tfm)
        test = datasets.MNIST(root, train=False, download=download, transform=tfm)
    elif name == "cifar10":
        tfm_train = transforms.Compose(
            [
                transforms.ToTensor(),
                transforms.Normalize((0.4914, 0.4822, 0.4465), (0.2470, 0.2435, 0.2616)),
            ]
        )
        train = datasets.CIFAR10(root, train=True, download=download, transform=tfm_train)
        test = datasets.CIFAR10(root, train=False, download=download, transform=tfm_train)
    else:
        raise ValueError(f"Unsupported dataset: {name}. Supported: mnist, cifar10")
    return train, test


def dataset_identity_path(dataset_name: str, root: str | Path) -> Path:
    return Path(root).resolve(strict=False).parent / f"{dataset_name.lower()}_dataset_identity.json"


def _dataset_directory(dataset_name: str, root: Path) -> Path:
    if dataset_name.lower() == "mnist":
        candidates = [root / "MNIST", root / "mnist"]
    elif dataset_name.lower() == "cifar10":
        candidates = [root / "cifar-10-batches-py", root / "CIFAR10", root / "cifar10"]
    else:
        raise ValueError(f"Unsupported dataset: {dataset_name}")
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    expected = ", ".join(str(candidate) for candidate in candidates)
    raise FileNotFoundError(
        f"No local {dataset_name} dataset directory found; expected one of: {expected}"
    )


def _torchvision_version() -> str | None:
    try:
        return version("torchvision")
    except PackageNotFoundError:
        return None


def build_dataset_identity(dataset_name: str, root: str | Path) -> dict[str, Any]:
    dataset_key = dataset_name.lower()
    metadata = _DATASET_SOURCES.get(dataset_key)
    if metadata is None:
        raise ValueError(f"Unsupported dataset: {dataset_name}")
    root_path = Path(root).resolve(strict=False)
    dataset_dir = _dataset_directory(dataset_key, root_path)
    artifacts = []
    for path in sorted(
        dataset_dir.rglob("*"), key=lambda item: item.relative_to(dataset_dir).as_posix()
    ):
        if path.is_symlink():
            raise ValueError(f"Dataset identity does not follow symlinks: {path}")
        if not path.is_file():
            continue
        artifacts.append(
            {
                "relative_path": path.relative_to(dataset_dir).as_posix(),
                "bytes": path.stat().st_size,
                "sha256": _hash_file(path),
            }
        )
    if not artifacts:
        raise ValueError(f"No dataset artifacts found under {dataset_dir}")

    return {
        "manifest_type": "SecureFLResearch dataset-byte identity",
        "schema_version": DATASET_IDENTITY_SCHEMA_VERSION,
        "dataset": dataset_key,
        "dataset_version": metadata["dataset_version"],
        "version_note": metadata["version_note"],
        "loader": metadata["loader"],
        "torchvision_version": _torchvision_version(),
        "official_source_urls": metadata["official_source_urls"],
        "acquisition_url": None,
        "acquisition_note": (
            "The local artifact bytes were hashed; the URL used for this local copy was not recorded."
        ),
        "artifact_directory": dataset_dir.name,
        "artifacts": artifacts,
        "processing": {
            "mode": "runtime transform",
            "transform": metadata["transform"],
            "processed_artifact_note": (
                "Any local legacy processed-cache files are included in the artifact inventory; "
                "no separate hash of transformed in-memory tensors is asserted."
            ),
        },
    }


def validate_dataset_identity(
    identity: dict[str, Any], artifact_root: str | Path | None = None
) -> dict[str, Any]:
    errors: list[str] = []
    if not isinstance(identity, dict):
        return {"valid": False, "errors": ["Dataset identity must be a JSON object"]}
    if identity.get("schema_version") != DATASET_IDENTITY_SCHEMA_VERSION:
        errors.append(
            f"Unsupported dataset identity schema_version: {identity.get('schema_version')!r}"
        )
    if identity.get("dataset") not in _DATASET_SOURCES:
        errors.append(f"Unsupported dataset identity name: {identity.get('dataset')!r}")
    if not isinstance(identity.get("loader"), str) or not identity["loader"]:
        errors.append("Dataset loader metadata is missing")
    source_urls = identity.get("official_source_urls")
    if (
        not isinstance(source_urls, list)
        or not source_urls
        or any(not isinstance(url, str) or not url for url in source_urls)
    ):
        errors.append("Official source URL metadata is missing")
    if identity.get("dataset_version") is not None and not isinstance(
        identity.get("dataset_version"), str
    ):
        errors.append("Dataset version metadata must be a string or null")
    if not isinstance(identity.get("version_note"), str) or not identity["version_note"]:
        errors.append("Dataset version limitation must be documented")
    processing = identity.get("processing")
    if not isinstance(processing, dict) or not isinstance(processing.get("transform"), str):
        errors.append("Dataset processing/transform metadata is missing")
    artifacts = identity.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        errors.append("Dataset artifact inventory is missing or empty")
        artifacts = []

    seen_paths: set[str] = set()
    root = Path(artifact_root) if artifact_root is not None else None
    for index, artifact in enumerate(artifacts):
        if not isinstance(artifact, dict):
            errors.append(f"Dataset artifact {index} must be an object")
            continue
        relative = artifact.get("relative_path")
        size = artifact.get("bytes")
        digest = artifact.get("sha256")
        if not isinstance(relative, str) or not relative or "\\" in relative:
            errors.append(f"Dataset artifact {index} has an invalid relative path")
            continue
        relative_path = Path(relative)
        if relative_path.is_absolute() or ".." in relative_path.parts:
            errors.append(f"Dataset artifact {index} escapes its artifact directory")
            continue
        if relative in seen_paths:
            errors.append(f"Duplicate dataset artifact path: {relative}")
            continue
        seen_paths.add(relative)
        if not isinstance(size, int) or isinstance(size, bool) or size < 0:
            errors.append(f"Dataset artifact {relative} has an invalid byte size")
            continue
        if not isinstance(digest, str) or not _SHA256_RE.fullmatch(digest):
            errors.append(f"Dataset artifact {relative} has an invalid SHA-256")
            continue
        if root is not None:
            artifact_path = root / relative_path
            if not artifact_path.is_file():
                errors.append(f"Dataset artifact is missing: {relative}")
            else:
                if artifact_path.stat().st_size != size:
                    errors.append(f"Dataset artifact size mismatch: {relative}")
                if _hash_file(artifact_path) != digest:
                    errors.append(f"Dataset artifact SHA-256 mismatch: {relative}")
    if [a.get("relative_path") for a in artifacts if isinstance(a, dict)] != sorted(seen_paths):
        errors.append("Dataset artifacts must be ordered by relative_path")
    if root is not None:
        symlinks = [path for path in root.rglob("*") if path.is_symlink()]
        if symlinks:
            errors.append(
                f"Dataset contains symlinked artifacts: {[str(path) for path in symlinks[:10]]}"
            )
        current_paths = {
            path.relative_to(root).as_posix()
            for path in root.rglob("*")
            if path.is_file() and not path.is_symlink()
        }
        missing = sorted(seen_paths - current_paths)
        unexpected = sorted(current_paths - seen_paths)
        if missing:
            errors.append(f"Dataset artifacts missing from local inventory: {missing[:10]}")
        if unexpected:
            errors.append(
                f"Unexpected local dataset artifacts are not fingerprinted: {unexpected[:10]}"
            )
    return {"valid": not errors, "errors": errors}


def verify_dataset_identity(manifest_path: str | Path, root: str | Path) -> dict[str, Any]:
    path = Path(manifest_path)
    try:
        identity = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {
            "valid": False,
            "manifest_path": str(path),
            "manifest_sha256": None,
            "errors": [f"Cannot read dataset identity manifest: {exc}"],
        }
    if not isinstance(identity, dict) or not isinstance(identity.get("dataset"), str):
        return {
            "valid": False,
            "manifest_path": str(path),
            "manifest_sha256": _hash_file(path),
            "errors": ["Dataset identity has no valid dataset name"],
        }
    try:
        dataset_dir = _dataset_directory(identity["dataset"], Path(root))
    except (FileNotFoundError, ValueError) as exc:
        return {
            "valid": False,
            "manifest_path": str(path),
            "manifest_sha256": _hash_file(path),
            "errors": [str(exc)],
        }
    result = validate_dataset_identity(identity, dataset_dir)
    result["manifest_path"] = str(path)
    result["manifest_sha256"] = _hash_file(path)
    result["identity"] = identity
    return result


def write_manifest(dataset_name: str, root: str | Path) -> Path:
    identity = build_dataset_identity(dataset_name, root)
    validation = validate_dataset_identity(identity, _dataset_directory(dataset_name, Path(root)))
    if not validation["valid"]:
        raise ValueError("Invalid dataset identity: " + "; ".join(validation["errors"]))
    output = dataset_identity_path(dataset_name, root)
    content = json.dumps(identity, indent=2, sort_keys=True, ensure_ascii=True) + "\n"
    try:
        with output.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        existing = output.read_text(encoding="utf-8")
        if existing != content:
            # The identity file is the frozen reference. Environment metadata such as the
            # installed torchvision version may legitimately differ; what must not differ
            # is the set of local artifact bytes. Accept the existing reference only when
            # every recorded artifact hash verifies against the local files.
            try:
                recorded = json.loads(existing)
            except json.JSONDecodeError:
                recorded = None
            recorded_check = (
                validate_dataset_identity(recorded, _dataset_directory(dataset_name, Path(root)))
                if isinstance(recorded, dict)
                else {"valid": False}
            )
            same_artifacts = isinstance(recorded, dict) and recorded.get("artifacts") == identity[
                "artifacts"
            ]
            if not (recorded_check["valid"] and same_artifacts):
                raise FileExistsError(
                    "Dataset identity already exists with different artifact bytes; refusing to "
                    f"overwrite: {output}"
                )
    return output


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

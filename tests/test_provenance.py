from __future__ import annotations

import hashlib
import json

import pytest
from torch.utils.data import Dataset, Subset

from securefl.data.datasets import (
    build_dataset_identity,
    validate_dataset_identity,
    verify_dataset_identity,
    write_manifest,
)
from securefl.data.partition import build_partition_identity, partition_dataset
from securefl.provenance import build_source_manifest, verify_source_manifest, write_source_manifest


class LabeledSamples(Dataset):
    def __init__(self, size: int = 24):
        self.targets = [index % 4 for index in range(size)]

    def __len__(self):
        return len(self.targets)

    def __getitem__(self, index):
        return index, self.targets[index]


def _write_source_tree(root):
    (root / "src").mkdir(parents=True)
    (root / "reports").mkdir()
    (root / "src" / "module.py").write_text("VALUE = 1\n", encoding="utf-8")
    (root / "reports" / "protocol.md").write_text("# Protocol\n", encoding="utf-8")
    (root / ".venv" / "Lib").mkdir(parents=True)
    (root / ".venv" / "Lib" / "ignored.py").write_text("secret = True\n", encoding="utf-8")
    (root / ".env").write_text("TOKEN=do-not-hash\n", encoding="utf-8")
    (root / "configs").mkdir()
    (root / "configs" / "secrets.yaml").write_text("api_key: private\n", encoding="utf-8")
    (root / ".vscode").mkdir()
    (root / ".vscode" / "settings.json").write_text(
        '{"python.defaultInterpreterPath":"C:/local"}', encoding="utf-8"
    )
    (root / "data" / "raw").mkdir(parents=True)
    (root / "data" / "raw" / "dataset.bin").write_bytes(b"generated data")
    (root / "reports" / "generated").mkdir()
    (root / "reports" / "generated" / "analysis.md").write_text("generated\n", encoding="utf-8")


def _write_dataset(root):
    raw = root / "MNIST" / "raw"
    raw.mkdir(parents=True)
    (raw / "train-images-idx3-ubyte").write_bytes(b"raw-train")
    (raw / "t10k-images-idx3-ubyte").write_bytes(b"raw-test")


def test_source_manifest_generation_is_sorted_and_deterministic(tmp_path):
    _write_source_tree(tmp_path)
    timestamp = "2026-12-05T00:00:00+00:00"
    first = build_source_manifest(tmp_path, created_at_utc=timestamp)
    second = build_source_manifest(tmp_path, created_at_utc=timestamp)
    later = build_source_manifest(tmp_path, created_at_utc="2026-12-06T00:00:00+00:00")

    assert first == second
    assert first["aggregate_sha256"] == later["aggregate_sha256"]
    assert first["schema_version"] == 2
    assert first["created_at_utc"] == timestamp
    assert "platform" not in first
    paths = [entry["path"] for entry in first["files"]]
    assert paths == sorted(paths)
    assert paths == ["reports/protocol.md", "src/module.py"]
    assert (
        first["aggregate_sha256"]
        == hashlib.sha256(
            b"reports/protocol.md\0"
            + first["files"][0]["sha256"].encode("ascii")
            + b"\nsrc/module.py\0"
            + first["files"][1]["sha256"].encode("ascii")
            + b"\n"
        ).hexdigest()
    )


def test_source_manifest_verification_detects_changed_missing_and_extra_files(tmp_path):
    _write_source_tree(tmp_path)
    manifest_path = write_source_manifest(
        tmp_path, tmp_path / "reports" / "SOURCE_REVISION_MANIFEST.json"
    )
    assert verify_source_manifest(tmp_path, manifest_path)["valid"]

    (tmp_path / "src" / "module.py").write_text("VALUE = 2\n", encoding="utf-8")
    changed = verify_source_manifest(tmp_path, manifest_path)
    assert not changed["valid"]
    assert [item["path"] for item in changed["changed_files"]] == ["src/module.py"]

    (tmp_path / "src" / "module.py").unlink()
    missing = verify_source_manifest(tmp_path, manifest_path)
    assert missing["missing_files"] == ["src/module.py"]

    (tmp_path / "src" / "new.py").write_text("VALUE = 3\n", encoding="utf-8")
    unexpected = verify_source_manifest(tmp_path, manifest_path)
    assert unexpected["unexpected_files"] == ["src/new.py"]


def test_source_manifest_refuses_unarchived_overwrite(tmp_path):
    _write_source_tree(tmp_path)
    manifest_path = write_source_manifest(tmp_path)
    with pytest.raises(FileExistsError, match="without an archive"):
        write_source_manifest(tmp_path)

    archive_path = tmp_path / "reports" / "SOURCE_REVISION_MANIFEST_PREVIOUS.json"
    write_source_manifest(tmp_path, preserve_existing_to=archive_path)
    assert json.loads(archive_path.read_text(encoding="utf-8"))["schema_version"] == 2
    assert verify_source_manifest(tmp_path, manifest_path)["valid"]


def test_dataset_identity_hashes_local_bytes_and_detects_changes(tmp_path):
    _write_dataset(tmp_path)
    identity = build_dataset_identity("mnist", tmp_path)
    assert validate_dataset_identity(identity, tmp_path / "MNIST")["valid"]
    manifest_path = write_manifest("mnist", tmp_path)
    verified = verify_dataset_identity(manifest_path, tmp_path)
    assert verified["valid"]
    assert verified["manifest_sha256"] == hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    assert verified["identity"]["acquisition_url"] is None
    assert len(verified["identity"]["artifacts"]) == 2

    (tmp_path / "MNIST" / "raw" / "train-images-idx3-ubyte").write_bytes(b"changed")
    changed = verify_dataset_identity(manifest_path, tmp_path)
    assert not changed["valid"]
    assert any("SHA-256 mismatch" in error for error in changed["errors"])
    with pytest.raises(FileExistsError, match="refusing to overwrite"):
        write_manifest("mnist", tmp_path)

    malformed = build_dataset_identity("mnist", tmp_path)
    malformed["artifacts"][0]["sha256"] = "not-a-hash"
    assert not validate_dataset_identity(malformed)["valid"]


def test_dataset_identity_detects_missing_and_unexpected_artifacts(tmp_path):
    _write_dataset(tmp_path)
    manifest_path = write_manifest("mnist", tmp_path)
    raw_directory = tmp_path / "MNIST" / "raw"
    (raw_directory / "extra-artifact.bin").write_bytes(b"unexpected")
    extra = verify_dataset_identity(manifest_path, tmp_path)
    assert any("Unexpected local dataset artifacts" in error for error in extra["errors"])

    (raw_directory / "t10k-images-idx3-ubyte").unlink()
    missing = verify_dataset_identity(manifest_path, tmp_path)
    assert any("Dataset artifact is missing" in error for error in missing["errors"])


@pytest.mark.parametrize("mode", ["iid", "dirichlet"])
def test_partition_identity_is_reproducible_and_covers_each_sample_once(mode):
    dataset = LabeledSamples()
    kwargs = {"alpha": 0.4, "seed": 19, "min_samples_per_client": 2}
    first = partition_dataset(dataset, 4, mode, **kwargs)
    replay = partition_dataset(dataset, 4, mode, **kwargs)
    first_identity = build_partition_identity(dataset, first, mode, **kwargs)
    replay_identity = build_partition_identity(dataset, replay, mode, **kwargs)
    assert first_identity == replay_identity
    assert first_identity["training_samples"] == len(dataset)
    assert sum(first_identity["client_sample_counts"].values()) == len(dataset)


def test_partition_identity_rejects_overlapping_or_incomplete_indices():
    dataset = LabeledSamples(4)
    overlap = {
        0: Subset(dataset, [0, 1, 2]),
        1: Subset(dataset, [2, 3]),
    }
    with pytest.raises(ValueError, match="overlap"):
        build_partition_identity(dataset, overlap, "iid", seed=1)

    incomplete = {0: Subset(dataset, [0, 1]), 1: Subset(dataset, [2])}
    with pytest.raises(ValueError, match="cover the training dataset"):
        build_partition_identity(dataset, incomplete, "iid", seed=1)


def test_partition_identity_changes_when_seed_changes():
    dataset = LabeledSamples()
    first = partition_dataset(dataset, 4, "iid", seed=19)
    second = partition_dataset(dataset, 4, "iid", seed=20)
    assert (
        build_partition_identity(dataset, first, "iid", seed=19)["assignments_sha256"]
        != (build_partition_identity(dataset, second, "iid", seed=20)["assignments_sha256"])
    )


def test_existing_dataset_identity_is_reused_when_only_environment_metadata_differs(tmp_path):
    _write_dataset(tmp_path)
    manifest_path = write_manifest("mnist", tmp_path)
    recorded = json.loads(manifest_path.read_text(encoding="utf-8"))
    recorded["torchvision_version"] = "0.0.0-other-environment"
    original = json.dumps(recorded, indent=2, sort_keys=True, ensure_ascii=True) + "\n"
    manifest_path.write_text(original, encoding="utf-8")
    assert write_manifest("mnist", tmp_path) == manifest_path
    assert manifest_path.read_text(encoding="utf-8") == original  # reference not rewritten
    assert verify_dataset_identity(manifest_path, tmp_path)["valid"]

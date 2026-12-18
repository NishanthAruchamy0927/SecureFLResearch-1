"""Local embedding provider: consistency, integrity, download failures, offline use."""

import shutil
import socket
from pathlib import Path

import numpy as np
import pytest

from securefl_agent.rag.config import load_rag_config
from securefl_agent.rag.embeddings import (
    ModelDownloadError,
    ModelIntegrityError,
    ModelUnavailable,
    OnnxBgeProvider,
    download_model,
    model_dir,
    verify_model_files,
)

SPEC = load_rag_config().embedding_model


def test_pinned_model_is_documented():
    assert SPEC.name == "BAAI/bge-small-en-v1.5"
    assert SPEC.revision == "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
    assert SPEC.dimension == 384 and SPEC.pooling == "cls" and SPEC.normalize


def test_embeddings_consistent_normalised_and_offline(provider, monkeypatch):
    def deny(*a, **k):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket, "socket", deny)
    monkeypatch.setattr(socket, "create_connection", deny)
    texts = ["Krum selects the update with the lowest score.", "FedAvg averages client models.",
             "x"]
    a = provider.embed_documents(texts)
    b = provider.embed_documents(texts)
    assert a.shape == (3, 384) and a.dtype == np.float32
    assert np.array_equal(a, b), "same input must give identical vectors"
    np.testing.assert_allclose(np.linalg.norm(a, axis=1), 1.0, atol=1e-5)
    single = provider.embed_documents([texts[0]])[0]
    np.testing.assert_allclose(single, a[0], atol=1e-5)  # batch padding does not change result
    q = provider.embed_query(texts[0])
    assert not np.allclose(q, a[0])  # query instruction is applied
    assert float(q @ a[0]) > float(q @ a[1])


def test_semantic_similarity_beyond_word_overlap(provider):
    q = provider.embed_query("Why can a few dishonest participants wreck a simple average?")
    related = provider.embed_documents(
        [("FedAvg trusts every client, so a small number of malicious participants can corrupt "
         "the global model.")])[0]
    unrelated = provider.embed_documents(["The dashboard runs on port 5173 with Vite."])[0]
    assert float(q @ related) > float(q @ unrelated) + 0.1


def test_missing_model_is_a_clear_error(tmp_path: Path):
    provider = OnnxBgeProvider(SPEC, tmp_path / "models")
    assert not provider.available()
    with pytest.raises(ModelUnavailable, match="download-model"):
        provider.embed_documents(["text"])


def test_tampered_model_is_refused(models_root: Path, tmp_path: Path):
    copy_root = tmp_path / "models"
    shutil.copytree(model_dir(SPEC, models_root), model_dir(SPEC, copy_root))
    tok = model_dir(SPEC, copy_root) / "tokenizer.json"
    data = bytearray(tok.read_bytes())
    data[100] ^= 1  # same size, different content
    tok.write_bytes(bytes(data))
    assert verify_model_files(SPEC, copy_root)["tokenizer.json"] == "hash mismatch"
    with pytest.raises(ModelIntegrityError):
        OnnxBgeProvider(SPEC, copy_root).embed_documents(["text"])


def test_download_network_failure_leaves_no_partial_file(tmp_path: Path):
    with pytest.raises(ModelDownloadError, match="failed"):
        download_model(SPEC, tmp_path, timeout=2, base_url="http://127.0.0.1:9")
    assert not list(tmp_path.rglob("*.part"))
    assert verify_model_files(SPEC, tmp_path)["onnx/model.onnx"] == "missing"


def test_download_hash_mismatch_is_rejected(tmp_path: Path):
    server = tmp_path / "server" / SPEC.revision
    for name in SPEC.files:
        (server / name).parent.mkdir(parents=True, exist_ok=True)
        (server / name).write_bytes(b"not the real model")
    with pytest.raises(ModelDownloadError, match="does not match the pinned"):
        download_model(SPEC, tmp_path / "models",
                       base_url=(tmp_path / "server").resolve().as_uri())
    assert not list((tmp_path / "models").rglob("*")) or \
        all(p.is_dir() for p in (tmp_path / "models").rglob("*"))


def test_download_skips_verified_files(models_root: Path, tmp_path: Path):
    copy_root = tmp_path / "models"
    shutil.copytree(model_dir(SPEC, models_root), model_dir(SPEC, copy_root))
    result = download_model(SPEC, copy_root, base_url="http://127.0.0.1:9")  # never contacted
    assert set(result.values()) == {"already present"}

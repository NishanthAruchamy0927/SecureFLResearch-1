"""Local embedding providers behind a provider-independent interface.

The default provider runs the pinned ``BAAI/bge-small-en-v1.5`` ONNX model on the CPU
(onnxruntime + tokenizers; no API key, no torch). Model files are fetched only by the
explicit ``download_model`` step, from a pinned revision, and every file is checked
against its pinned SHA-256 both after download and before loading. Loading and
embedding never touch the network, so the engine works offline once the files exist.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Protocol

import numpy as np

from .config import EmbeddingModelSpec


class EmbeddingError(RuntimeError):
    """Base class for embedding problems."""


class ModelUnavailable(EmbeddingError):
    """Model files are missing; run the explicit download step."""


class ModelIntegrityError(EmbeddingError):
    """Model files exist but do not match their pinned SHA-256."""


class ModelDownloadError(EmbeddingError):
    """The explicit download failed (network, HTTP or hash mismatch)."""


class EmbeddingProvider(Protocol):
    @property
    def fingerprint(self) -> str: ...

    @property
    def dimension(self) -> int: ...

    def describe(self) -> dict: ...

    def embed_documents(self, texts: list[str]) -> np.ndarray: ...

    def embed_query(self, text: str) -> np.ndarray: ...


def model_dir(spec: EmbeddingModelSpec, models_root: Path) -> Path:
    return models_root / spec.name.replace("/", "--") / spec.revision


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_model_files(spec: EmbeddingModelSpec, models_root: Path) -> dict[str, str]:
    """Return {file: 'ok' | 'missing' | 'hash mismatch' | 'size mismatch'}."""
    base = model_dir(spec, models_root)
    status = {}
    for name, pin in spec.files.items():
        path = base / name
        if not path.is_file():
            status[name] = "missing"
        elif path.stat().st_size != pin.bytes:
            status[name] = "size mismatch"
        elif _sha256_file(path) != pin.sha256:
            status[name] = "hash mismatch"
        else:
            status[name] = "ok"
    return status


def download_model(spec: EmbeddingModelSpec, models_root: Path, *, timeout: float = 60.0,
                   base_url: str | None = None) -> dict[str, str]:
    """Explicitly fetch the pinned files. Existing verified files are kept."""
    base = model_dir(spec, models_root)
    results = {}
    for name, pin in spec.files.items():
        target = base / name
        if target.is_file() and target.stat().st_size == pin.bytes \
                and _sha256_file(target) == pin.sha256:
            results[name] = "already present"
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(target.name + ".part")
        url = f"{(base_url or spec.base_url).rstrip('/')}/{spec.revision}/{name}"
        digest = hashlib.sha256()
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "securefl-agent-rag"})
            with urllib.request.urlopen(request, timeout=timeout) as response, \
                    open(partial, "wb") as out:
                for block in iter(lambda: response.read(1 << 20), b""):
                    digest.update(block)
                    out.write(block)
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            partial.unlink(missing_ok=True)
            raise ModelDownloadError(f"Download of {name} from {url} failed: {exc}") from exc
        if digest.hexdigest() != pin.sha256:
            partial.unlink(missing_ok=True)
            raise ModelDownloadError(
                f"{name}: SHA-256 {digest.hexdigest()} does not match the pinned {pin.sha256}; "
                "the file was discarded")
        os.replace(partial, target)
        results[name] = "downloaded and verified"
    return results


class OnnxBgeProvider:
    """CLS-pooled, L2-normalised BGE embeddings with onnxruntime on the CPU."""

    def __init__(self, spec: EmbeddingModelSpec, models_root: Path):
        self.spec = spec
        self.models_root = Path(models_root)
        self._session = None
        self._tokenizer = None
        self._lock = threading.Lock()

    @property
    def fingerprint(self) -> str:
        return self.spec.fingerprint()

    @property
    def dimension(self) -> int:
        return self.spec.dimension

    def describe(self) -> dict:
        return {"provider": self.spec.provider, "name": self.spec.name,
                "revision": self.spec.revision, "dimension": self.spec.dimension,
                "pooling": self.spec.pooling, "normalize": self.spec.normalize,
                "fingerprint": self.fingerprint,
                "files": {k: v.sha256 for k, v in self.spec.files.items()}}

    def available(self) -> bool:
        return all(v == "ok" for v in verify_model_files(self.spec, self.models_root).values())

    def _load(self) -> None:
        with self._lock:
            if self._session is not None:
                return
            status = verify_model_files(self.spec, self.models_root)
            missing = [k for k, v in status.items() if v == "missing"]
            if missing:
                raise ModelUnavailable(
                    f"Embedding model files missing: {', '.join(missing)}. Run "
                    "'python -m securefl_agent.rag download-model' once (needs network).")
            bad = {k: v for k, v in status.items() if v != "ok"}
            if bad:
                raise ModelIntegrityError(f"Embedding model files fail verification: {bad}. "
                                          "Re-run download-model; no other model is used.")
            base = model_dir(self.spec, self.models_root)
            pooling = base / "1_Pooling" / "config.json"
            if pooling.is_file():
                cfg = json.loads(pooling.read_text(encoding="utf-8"))
                if not cfg.get("pooling_mode_cls_token") or \
                        cfg.get("word_embedding_dimension") != self.spec.dimension:
                    raise ModelIntegrityError("Pooling config does not match the pinned spec")
            import onnxruntime as ort
            from tokenizers import Tokenizer

            tokenizer = Tokenizer.from_file(str(base / "tokenizer.json"))
            tokenizer.enable_truncation(max_length=self.spec.max_tokens)
            tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
            options = ort.SessionOptions()
            options.use_deterministic_compute = True
            options.log_severity_level = 3
            session = ort.InferenceSession(str(base / "onnx" / "model.onnx"), options,
                                           providers=["CPUExecutionProvider"])
            self._tokenizer, self._session = tokenizer, session

    def _embed(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.spec.dimension), dtype=np.float32)
        self._load()
        inputs = {i.name for i in self._session.get_inputs()}
        out = np.zeros((len(texts), self.spec.dimension), dtype=np.float32)
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
        bs = self.spec.batch_size
        for start in range(0, len(order), bs):
            idx = order[start: start + bs]
            encodings = self._tokenizer.encode_batch([texts[i] for i in idx])
            feed = {
                "input_ids": np.array([e.ids for e in encodings], dtype=np.int64),
                "attention_mask": np.array([e.attention_mask for e in encodings], dtype=np.int64),
                "token_type_ids": np.array([e.type_ids for e in encodings], dtype=np.int64),
            }
            hidden = self._session.run(None, {k: v for k, v in feed.items() if k in inputs})[0]
            vectors = hidden[:, 0, :].astype(np.float32)
            if self.spec.normalize:
                vectors /= np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-12)
            out[idx] = vectors
        if out.shape[1] != self.spec.dimension:
            raise ModelIntegrityError("Model output dimension differs from the pinned spec")
        return out

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        return self._embed(texts)

    def embed_query(self, text: str) -> np.ndarray:
        return self._embed([self.spec.query_instruction + text])[0]


def remove_model(spec: EmbeddingModelSpec, models_root: Path) -> None:
    """Delete downloaded files of this model (extension data dir only)."""
    shutil.rmtree(model_dir(spec, models_root), ignore_errors=True)

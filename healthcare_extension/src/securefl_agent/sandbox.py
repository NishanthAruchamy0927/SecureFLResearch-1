"""Read-only filesystem sandbox over the original SecureFLResearch project.

Every read of the original project goes through :class:`ProjectSandbox`. It
offers no write, delete, rename or execute operation. A path is readable only if

* it is a relative POSIX path without ``..``, ``.``, empty segments, backslashes,
  drive letters, colons or control characters;
* it matches an entry of :data:`APPROVED_PATTERNS` segment by segment
  (``*`` never crosses a ``/``);
* it resolves to a regular file at exactly ``root/<path>`` (no symlink or junction
  redirection) and is no larger than ``max_file_bytes``.

Each read records ``(path, sha256)`` in the active :class:`SourceRecorder`, so
tool results can cite the exact bytes they used.
"""

from __future__ import annotations

import contextvars
import hashlib
import os
import re
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from fnmatch import fnmatchcase
from pathlib import Path

from .errors import AccessDenied, DataInvalid, DataUnavailable

RUN_ROOTS = ("results_v2", "results_v2_pairs", "results_v2_sensitivity", "results_v2_repro")
RUN_FILES = (
    "config.json",
    "summary.json",
    "metrics.csv",
    "round_diagnostics.jsonl",
    "run_status.json",
)
RELEASE_TABLES = (
    "FINAL_RESULTS.csv",
    "AGGREGATOR_COMPARISON.csv",
    "ATTACK_ANALYSIS.csv",
    "CLIENT_SELECTION_ANALYSIS.csv",
)
ROOT_DOCUMENTS = (
    "README.md",
    "METHODOLOGY.md",
    "EXPERIMENTAL_PROTOCOL.md",
    "FINAL_RESEARCH_PAPER.md",
    "RESEARCH_FINDINGS.md",
    "RESULTS_ANALYSIS.md",
    "FINAL_STATISTICAL_ANALYSIS.md",
    "LIMITATIONS.md",
    "SYSTEM_ARCHITECTURE.md",
    "REPRODUCIBILITY.md",
    "REPRODUCIBILITY_GUIDE.md",
    "MULTI_KRUM_PARAMETER_DECISION.md",
    "FINAL_VERIFICATION_REPORT.md",
    "PROJECT_COMPLETION_AUDIT.md",
    "API_DOCUMENTATION.md",
    "CHANGELOG.md",
)
DOCUMENT_PATTERNS = (*ROOT_DOCUMENTS, "research/*.md")
LOG_FILES = {
    "run_log": "reports/protocol_v2/run_log.csv",
    "campaign_console": "reports/protocol_v2/campaign_console.log",
    "runs_not_completed": "reports/protocol_v2/runs_not_completed.csv",
    "reproducibility_check": "reports/protocol_v2/reproducibility_check.csv",
}

APPROVED_PATTERNS: tuple[str, ...] = (
    *RELEASE_TABLES,
    *DOCUMENT_PATTERNS,
    "research/REFERENCES.bib",
    "reports/protocol_v2/*.csv",
    "reports/protocol_v2/analysis_overview.json",
    "reports/protocol_v2/campaign_console.log",
    "reports/FINAL_INDEPENDENT_VERIFICATION.json",
    "reports/SOURCE_REVISION_MANIFEST.json",
    "configs/protocol_v2/manifest.json",
    *(f"{root}/*/{name}" for root in RUN_ROOTS for name in RUN_FILES),
)

_RUN_DIR_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]{0,119}$")
_FORBIDDEN_CHARS = re.compile(r"[\x00-\x1f\x7f\\:*?\"<>|~]")
DEFAULT_MAX_FILE_BYTES = 25 * 1024 * 1024


class SourceRecorder:
    """Collects the files read during one tool call (path -> sha256)."""

    def __init__(self) -> None:
        self.files: dict[str, str] = {}

    def add(self, path: str, digest: str) -> None:
        self.files.setdefault(path, digest)


_ACTIVE_RECORDER: contextvars.ContextVar[SourceRecorder | None] = contextvars.ContextVar(
    "securefl_agent_source_recorder", default=None
)


@contextmanager
def record_sources() -> Iterator[SourceRecorder]:
    recorder = SourceRecorder()
    token = _ACTIVE_RECORDER.set(recorder)
    try:
        yield recorder
    finally:
        _ACTIVE_RECORDER.reset(token)


def active_sources() -> dict[str, str]:
    """Files read so far in the current tool call (path -> sha256)."""
    recorder = _ACTIVE_RECORDER.get()
    return dict(recorder.files) if recorder else {}


def _pattern_matches(pattern: str, parts: list[str]) -> bool:
    pattern_parts = pattern.split("/")
    return len(pattern_parts) == len(parts) and all(
        fnmatchcase(part, pat) for part, pat in zip(parts, pattern_parts, strict=True)
    )


class ProjectSandbox:
    def __init__(self, root: str | Path, *, max_file_bytes: int = DEFAULT_MAX_FILE_BYTES):
        self.root = Path(root).resolve(strict=True)
        if not self.root.is_dir():
            raise DataUnavailable(f"Project root {self.root} is not a directory")
        self.max_file_bytes = max_file_bytes
        self._cache: dict[str, tuple[int, int, bytes, str]] = {}

    # ------------------------------------------------------------------ checks
    @staticmethod
    def split_relative(relative: str) -> list[str]:
        if not isinstance(relative, str) or not 0 < len(relative) <= 300:
            raise AccessDenied("Path must be a non-empty string of at most 300 characters")
        if _FORBIDDEN_CHARS.search(relative):
            raise AccessDenied("Path contains a forbidden character")
        if relative.startswith("/"):
            raise AccessDenied("Absolute paths are not allowed")
        parts = relative.split("/")
        if any(part in ("", ".", "..") for part in parts):
            raise AccessDenied("Path segments '', '.' and '..' are not allowed")
        return parts

    def is_approved(self, relative: str) -> bool:
        try:
            parts = self.split_relative(relative)
        except AccessDenied:
            return False
        return any(_pattern_matches(pattern, parts) for pattern in APPROVED_PATTERNS)

    def _resolve(self, relative: str) -> Path:
        parts = self.split_relative(relative)
        if not any(_pattern_matches(pattern, parts) for pattern in APPROVED_PATTERNS):
            raise AccessDenied(f"'{relative}' is not an approved research file")
        candidate = self.root.joinpath(*parts)
        current = self.root
        for part in parts:
            current = current / part
            try:
                info = os.lstat(current)
            except FileNotFoundError as exc:
                raise DataUnavailable(f"Approved file '{relative}' does not exist") from exc
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", 0):
                raise AccessDenied(f"'{relative}' goes through a link; links are not followed")
        resolved = candidate.resolve(strict=True)
        if os.path.normcase(str(resolved)) != os.path.normcase(str(candidate)):
            raise AccessDenied(f"'{relative}' resolves outside its approved location")
        if not resolved.is_file():
            raise DataUnavailable(f"'{relative}' is not a regular file")
        return resolved

    # ------------------------------------------------------------------ reads
    def read_bytes(self, relative: str) -> bytes:
        path = self._resolve(relative)
        info = path.stat()
        if info.st_size > self.max_file_bytes:
            raise DataInvalid(
                f"'{relative}' is {info.st_size} bytes; the limit is {self.max_file_bytes}"
            )
        cached = self._cache.get(relative)
        if cached and cached[0] == info.st_mtime_ns and cached[1] == info.st_size:
            data, digest = cached[2], cached[3]
        else:
            with open(path, "rb") as handle:  # read-only by construction
                data = handle.read(self.max_file_bytes + 1)
            if len(data) > self.max_file_bytes:
                raise DataInvalid(f"'{relative}' exceeds the size limit")
            digest = hashlib.sha256(data).hexdigest()
            self._cache[relative] = (info.st_mtime_ns, info.st_size, data, digest)
        recorder = _ACTIVE_RECORDER.get()
        if recorder is not None:
            recorder.add(relative, digest)
        return data

    def read_text(self, relative: str) -> str:
        try:
            return self.read_bytes(relative).decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise DataInvalid(f"'{relative}' is not valid UTF-8") from exc

    def sha256(self, relative: str) -> str:
        self.read_bytes(relative)
        return self._cache[relative][3]

    def exists(self, relative: str) -> bool:
        try:
            self._resolve(relative)
        except (DataUnavailable, AccessDenied):
            return False
        return True

    # ------------------------------------------------------------------ listing
    def list_run_dirs(self, run_root: str) -> list[str]:
        """Names of run folders directly under an approved run root (no recursion)."""
        if run_root not in RUN_ROOTS:
            raise AccessDenied(f"'{run_root}' is not an approved run root")
        base = self.root / run_root
        if not base.is_dir() or base.is_symlink():
            return []
        names = []
        with os.scandir(base) as entries:
            for entry in entries:
                if entry.is_symlink() or entry.is_junction():  # links are never followed
                    continue
                if entry.is_dir(follow_symlinks=False) and _RUN_DIR_NAME.match(entry.name):
                    names.append(entry.name)
        return sorted(names)

    def list_documents(self) -> list[str]:
        """Approved Markdown documents that exist."""
        found = [name for name in ROOT_DOCUMENTS if self.exists(name)]
        research = self.root / "research"
        if research.is_dir() and not research.is_symlink():
            with os.scandir(research) as entries:
                for entry in sorted(entries, key=lambda e: e.name):
                    rel = f"research/{entry.name}"
                    if entry.is_file(follow_symlinks=False) and self.is_approved(rel) and rel.endswith(".md"):
                        found.append(rel)
        return found

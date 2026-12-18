"""Citation ledger and answer validation.

The ledger records, per conversation, every citation the tools actually returned:
knowledge-base passages (renamed to conversation-unique ids such as ``K2.E3``), the files
read (path -> SHA-256) and every ``FILE#Lx[-Ly]`` reference that appeared in tool output.
``validate_answer`` checks the model's answer against it. Nothing in the answer is
rewritten; unverifiable citations and risky statements are reported.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

FILE_CITE = _FILE_CITE = re.compile(
    r"(?<![\w/.\-])((?:[A-Za-z0-9_\-]+/)*[A-Za-z0-9_\-.]+\.(?:md|csv|json|jsonl|log|bib))"
    r"#L(\d+)(?:\s*-\s*L?(\d+))?")
_EVIDENCE_ID = re.compile(r"\bK(\d+)\.E(\d+)\b")
_NUMBER = re.compile(r"\b\d+\.\d+\b|\b\d+(?:\.\d+)?\s?%|\bp\s*[=<≤]\s*\d")
_CLINICAL = re.compile(
    r"clinically[ -]validated|clinical(?:ly)? (?:validation|evidence|use|deploy\w*|accuracy|"
    r"performance)|\bdiagnos\w*|real[ -](?:world )?hospitals?|patient (?:data|records|outcomes)",
    re.IGNORECASE)
_NEGATION = re.compile(
    r"\b(?:not|no|never|cannot|can't|isn't|aren't|doesn't|don't|without|neither|nor|"
    r"rather than|instead of|unable)\b", re.IGNORECASE)


@dataclass
class Passage:
    evidence_id: str
    citation: str
    path: str
    line_start: int
    line_end: int
    source_sha256: str
    chunk_id: str
    heading: str


@dataclass
class CitationLedger:
    passages: dict[str, Passage] = field(default_factory=dict)
    files: dict[str, str] = field(default_factory=dict)          # path -> sha256
    ranges: dict[str, list[tuple[int, int]]] = field(default_factory=dict)
    searches: int = 0

    def next_search(self) -> int:
        self.searches += 1
        return self.searches

    def add_source(self, path: str, sha256: str) -> None:
        self.files[path] = sha256

    def add_range(self, path: str, start: int, end: int) -> None:
        spans = self.ranges.setdefault(path, [])
        if (start, end) not in spans:
            spans.append((start, end))

    def add_passage(self, p: Passage) -> None:
        self.passages[p.evidence_id] = p
        self.add_source(p.path, p.source_sha256)
        self.add_range(p.path, p.line_start, p.line_end)

    def scan_text(self, text: str) -> None:
        """Register every FILE#L citation that a tool result contains."""
        for m in _FILE_CITE.finditer(text):
            start = int(m.group(2))
            end = int(m.group(3) or start)
            self.add_range(m.group(1), start, end)

    def knows_range(self, path: str, start: int, end: int) -> bool:
        return any(s <= start and end <= e for s, e in self.ranges.get(path, []))

    def summary(self) -> dict[str, Any]:
        return {"passages": len(self.passages), "files": len(self.files),
                "cited_ranges": sum(len(v) for v in self.ranges.values())}


def validate_answer(answer: str, ledger: CitationLedger, *, tools_used: bool) -> dict[str, Any]:
    verified, unverified = [], []
    for m in _EVIDENCE_ID.finditer(answer):
        eid = m.group(0)
        p = ledger.passages.get(eid)
        (verified if p else unverified).append(
            {"citation": eid, "resolves_to": p.citation if p else None})
    for m in _FILE_CITE.finditer(answer):
        path, start = m.group(1), int(m.group(2))
        end = int(m.group(3) or start)
        cite = f"{path}#L{start}" + (f"-L{end}" if end != start else "")
        ok = end >= start and ledger.knows_range(path, start, end)
        (verified if ok else unverified).append({"citation": cite, "resolves_to": cite if ok
                                                 else None})
    # de-duplicate while keeping order
    verified = list({v["citation"]: v for v in verified}.values())
    unverified = list({u["citation"]: u for u in unverified}.values())

    warnings: list[str] = []
    if unverified:
        warnings.append(
            "The answer contains citations that no tool returned in this conversation: "
            + ", ".join(u["citation"] for u in unverified[:10])
            + ". Treat the statements they support as unverified.")
    if _NUMBER.search(answer) and not verified:
        warnings.append("The answer states numbers but cites no verified evidence; check them "
                        "against the tool results before use.")
    clinical = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", answer):
        if _CLINICAL.search(sentence) and not _NEGATION.search(sentence):
            clinical.append(sentence.strip()[:200])
    if clinical:
        warnings.append("Possible clinical claim detected; this project is an MNIST simulation "
                        "and supports no clinical conclusion: " + " | ".join(clinical[:3]))
    return {
        "citations_found": len(verified) + len(unverified),
        "verified": verified,
        "unverified": unverified,
        "grounded": bool(verified) and not unverified,
        "tools_used": tools_used,
        "warnings": warnings,
    }

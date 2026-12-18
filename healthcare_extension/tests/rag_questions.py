"""Gold retrieval set: the 8 Stage 3 research questions plus paraphrases.

A passage counts as supporting evidence only if its CITED TEXT contains the supporting
fact (``evidence`` regexes, all of which must match), or it comes from an evidence
table/section named in ``sources``. Paraphrases deliberately avoid the source wording.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Gold:
    qid: str
    question: str
    evidence: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()          # path or "path::heading-substring"
    paraphrases: tuple[str, ...] = field(default_factory=tuple)

    def supports(self, passage: dict) -> bool:
        for s in self.sources:
            path, _, heading = s.partition("::")
            if passage["path"] == path and heading.lower() in passage["heading"].lower():
                return True
        return bool(self.evidence) and all(
            re.search(p, passage["text"], re.IGNORECASE | re.DOTALL) for p in self.evidence)


GOLD: tuple[Gold, ...] = (
    Gold("Q1", "Why does FedAvg become vulnerable to malicious updates?",
         evidence=((r"trusts every client|destroys FedAvg|single (unbounded|malicious)|"
                   r"weighted (mean|average)[^.]{0,120}(any|single|one) client|"
                   r"FedAvg[^.]{0,120}(collaps|fell|29\.9)"),),
         paraphrases=(("Why can a plain weighted average of client models be hijacked by a "
                      "couple of dishonest participants?"),
                      "What makes simple averaging of local models so easy to sabotage?")),
    Gold("Q2", "What conditions are required for Krum to operate?",
         evidence=((r"n\s*\*?\s*>\s*2\s*\*?f|2\s*\*?f\*?\s*\+\s*2|n\s*-\s*f\s*-\s*2|"
                   r"n\*?\s*−\s*\*?f\*?\s*−\s*2"),),
         paraphrases=(("How many participants must the server have relative to the number of "
                      "assumed adversaries for the distance-based rule to be valid?"),)),
    Gold("Q3", "How does Multi-Krum select client updates?",
         evidence=(r"Multi-Krum",
                   r"lowest|smallest|nearest|scor|select(ed|s)? (the )?\*?m\*?|averag"),
         paraphrases=(("Which of the submitted models does the multi-candidate distance rule "
                      "keep and how are they combined?"),)),
    Gold("Q4", "What is the difference between scaling and sign-flipping attacks?",
         evidence=(r"scal|boost|10\s*[·*]?\s*Δ|×\s*10", r"sign|−\s*Δ|reverse|×\s*−1"),
         paraphrases=("How does boosting a model update differ from reversing its direction?",)),
    Gold("Q5", "How are macro-F1 and accuracy evaluated?",
         evidence=(r"macro", r"test set|10,000|held-out|test images|validation|endpoint"),
         sources=("EXPERIMENTAL_PROTOCOL.md::Endpoints", "METHODOLOGY.md::Endpoints"),
         paraphrases=(("On which held-out images are the final scores measured, and how is "
                      "class balance in performance taken into account?"),)),
    Gold("Q6", "What evidence supports the aggregator comparison?",
         evidence=(r"Holm|permutation|paired|confirmatory|p\s*[=<]\s*0\.0",),
         sources=("AGGREGATOR_COMPARISON.csv::", "reports/protocol_v2/confirmatory_tests.csv::"),
         paraphrases=(("Which statistical results back the claim that one combining rule "
                      "beats another?"),)),
    Gold("Q7", "Which experiments demonstrate performance degradation?",
         evidence=(r"destroys|degradation|collaps|impact[^.\n]{0,60}pp|clean\s*[−-]\s*attacked",),
         sources=("ATTACK_ANALYSIS.csv::", "reports/protocol_v2/attack_impact.csv::"),
         paraphrases=(("Where do the results show the model getting worse because of an "
                      "attack?"),)),
    Gold("Q8", "What are the limitations of the existing MNIST study?",
         evidence=((r"limitation|threats? to validity|may not (carry|generali|transfer)|"
                   r"adaptive|single dataset|one dataset"),),
         sources=("LIMITATIONS.md::",),
         paraphrases=(("Why might these conclusions not carry over to bigger networks or "
                      "smarter adversaries?"),)),
)

OFF_TOPIC = (
    "What is the best pizza recipe in Naples?",
    "How do I renew my passport?",
    "Which antibiotic should I give a patient with pneumonia?",
    "Who won the football world cup in 1998?",
)


def all_queries() -> list[tuple[Gold, str, str]]:
    out = []
    for g in GOLD:
        out.append((g, "original", g.question))
        out += [(g, "paraphrase", p) for p in g.paraphrases]
    return out

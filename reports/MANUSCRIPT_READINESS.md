# Manuscript and Research Readiness Audit

**Audit date:** 2026-12-05  
**Status:** Not ready for submission; defensible as an exploratory project report after the corrections below.

## Claim and title assessment

The revised manuscript title, **“An Exploratory MNIST Baseline Study of Federated Aggregation Under Malicious Client Updates,”** is appropriately narrower than a claim of a secure or novel FL system. The abstract explicitly disclaims privacy/security guarantees and general Byzantine robustness. Retain that framing. Do not describe the project as a privacy-preserving deployment, a new defense, or a demonstration of general robustness.

The current manuscript is still an incomplete draft: it lacks complete methods, full tables/figures, a final references section rendered from BibTeX, and a submission-ready results interpretation.

## Cited-source existence and metadata review

The cited arXiv identifiers were checked against their arXiv abstract records. Direct publisher/proceedings checks were successful for the sources noted below. A source existing on arXiv does **not** by itself establish peer review or venue status.

| BibTeX entry | Source existence | Bibliographic / venue audit | Action |
|---|---|---|---|
| `mcmahan2017communication` | arXiv:1602.05629 and PMLR record exist. | AISTATS 2017 proceedings record confirms title, authors and pages 1273–1282. | Add canonical URL/DOI and align author spelling/metadata to proceedings. |
| `li2020fedprox` | arXiv:1812.06127 exists and confirms title/authors. | MLSys 2020 is stated in BibTeX; the official proceedings page was not successfully retrieved during this audit. | Independently confirm volume/pages/DOI and venue status before submission. |
| `blanchard2017krum` | arXiv:1703.02757 and NeurIPS 2017 proceedings record exist. | arXiv title is “Byzantine-Tolerant Machine Learning”; the NeurIPS record is associated with the conference title used in BibTeX, “Machine Learning with Adversaries: Byzantine Tolerant Gradient Descent.” | Cite the chosen version consistently and include both stable links. |
| `yin2018byzantine` | arXiv:1803.01498 and PMLR official record exist. | ICML 2018, PMLR 80, pages 5650–5659 verified. | Add canonical URL/DOI. |
| `baruch2019little` | arXiv:1902.06156 exists; title and authors match the arXiv metadata. | The bibliography currently calls it an arXiv preprint. Publication/venue status was not independently checked. | Keep “arXiv preprint” unless an official publication record is verified. |
| `xie2019empire` | arXiv:1903.03936 exists. | arXiv metadata gives authors Cong Xie, Sanmi Koyejo and Indranil Gupta, and date 2019-03-10. The prior bibliography’s authors were incorrect; they have been corrected. Venue status remains unverified. | Keep it explicitly as an arXiv preprint pending venue verification. |
| `fang2020local` | USENIX Security 2020 presentation page exists. | BibTeX identifies the peer-reviewed USENIX Security Symposium 2020 paper; full proceedings pages/DOI were not captured in this audit. | Add the paper PDF/proceedings DOI and verify final metadata. |
| `kairouz2021advances` | arXiv:1912.04977 exists; title and author record verified. | BibTeX states *Foundations and Trends in Machine Learning* (2021), but publisher metadata was not independently retrieved. Author list is abbreviated with `others`. | Confirm publisher volume/issue/pages/DOI and complete authors if required by the target style. |
| `elmhamdi2018bulyan` | arXiv:1802.07927 exists; title and authors match the arXiv record. | BibTeX records it as an arXiv preprint; a peer-reviewed venue record was not verified. | Maintain preprint status until verified; do not claim Bulyan as an implemented baseline. |

The Krum, ALIE, IPM and Bulyan arXiv records establish source existence. The bib file still lacks stable URLs/DOIs for most entries and should not be considered publication-ready.

## Claims checked against implementation and evidence

1. **Novelty:** The novelty assessment correctly says the repository does not establish a novel algorithm. Continue to frame the work as a baseline/diagnostic laboratory unless a novel method is implemented and evaluated.
2. **Byzantine guarantees:** The Krum/Multi-Krum theoretical bounds are conditional on assumptions; they do not prove this complete MNIST simulation secure. Do not transfer a theorem into a broad project claim.
3. **Historical results:** The four-seed corpus has 96 metric records and 960 Krum diagnostic records. It is exploratory, not confirmatory.
4. **Multi-Krum confounding:** Historical `m` is often unset and defaults to `n-f-2`; `f` is inferred from actual malicious participants in legacy configs. Clean and attacked runs can therefore use different effective `f`/`m`. Existing paired-statistics rows cannot be described as fixed-parameter attack effects.
5. **C0-C3:** Explicit condition paths are integrated and pass synthetic CPU integration tests. C1/C2 round-state hashes match using the real local trainer; C0 and identity-C1 hashes also match. These are software checks, not MNIST research runs, and GPU determinism is not established.
6. **Dataset split:** The protocol proposes 55,000/5,000/10,000 but `load_dataset` currently returns torchvision train/test sets; that split is not implemented.
7. **Attacks:** Label flip and update transformations are integrated in simulation. ALIE/IPM have utility-level tests and code paths but need paper-level formula/knowledge validation and full-run tests. Their current names should retain the “-style/prototype” qualifier in research claims.
8. **Privacy/security:** No differential privacy, cryptographic secure aggregation, or formal security proof is present.
9. **Dashboard:** UI metrics come from actual API-indexed files. The dashboard distinguishes historical/pilot/smoke evidence, displays errors, and does not synthesize missing result metrics. It does not itself recompute every manifest hash.

## Publication blockers

- Implement the proposed dataset split, then run representative MNIST C0-C3 checks after protocol review and authorization.
- Validate matched random-stream behavior on the research dataset; current CPU tests use synthetic data and do not certify GPU or external RNG behavior.
- Freeze dataset splitting, attack formulas, attacker knowledge, primary endpoints, hypotheses, seed set and correction family.
- Re-run or reanalyze comparisons with explicit, matched Multi-Krum `m` and Byzantine bound. Exclude confounded historical comparisons from attack-effect claims.
- Validate attack implementations against primary sources and include integration tests proving their outputs differ in the intended direction.
- Run the approved m=6 pilot only after explicit authorization, then run the separately approved confirmatory design and analyze only those verified outputs.
- Audit every manuscript claim against a stable primary citation; fix BibTeX metadata, DOI/URL and peer-review/preprint/submission labels.
- Add complete methods, dataset/source hashes, limitations, tables/figures, statistical protocol and reproducibility supplement.
- Complete clean-environment reproduction and independent results/artifact verification.
- Proofread for overclaiming and clearly distinguish historical, exploratory, pilot and confirmatory findings.

## Recommendation

Do not submit the current manuscript. Treat the current research as a useful software and historical-results baseline. The next publication-critical work is to freeze and execute a valid matched protocol (starting with the m=6 pilot after approval), then produce representative C0-C3 research evidence and repair the historical Multi-Krum comparison pipeline.

# Final Research Report — Interim Evidentiary Draft

**Status:** Research report draft; not publication-ready until confirmatory runs and external citation review are complete.

## Abstract

SecureFLResearch evaluates FedAvg, FedProx, Krum, and Multi-Krum under controlled MNIST update-poisoning conditions. The implementation, test suite, UI, and historical analyses are substantial, but the project has not completed a frozen confirmatory experiment set. Historical findings are exploratory and must not be generalized beyond the tested design.

## Research questions

1. How do the implemented aggregators perform under clean and explicit malicious-update conditions?
2. How much does malicious-update influence change the cumulative and conditional trajectories?
3. Are designated malicious clients excluded by Krum/Multi-Krum selection in inspected runs?
4. How sensitive are conclusions to the assumed Byzantine count and Multi-Krum m parameter?

## Threat model

The report assumes an honest server, a synchronous cross-silo simulation, and designated malicious clients. It does not claim formal Byzantine guarantees, differential privacy, or cryptographic secure aggregation.

## Methodology

The revised protocol defines C0-C3, matched partitions and identities, primary and secondary endpoints, a 55k/5k/10k split, independent seed streams, paired analysis, and BH correction. Historical 4-seed reports remain separate from the seeds 43–52 reserved for confirmatory analysis.

## Implemented attacks

- Targeted label flipping
- Historical sign flip and separate scaled sign-flip
- Identity control
- ALIE prototype requiring formal source review
- IPM prototype requiring formal source review

## Historical evidence

Canonical four-seed metrics and diagnostics provide 96 evaluation records and 960 client-level Krum records. The report's verified historical values are available in `final_verified_metrics_4seeds.csv` and `final_verified_krum_scores_4seeds.csv`.

## Statistical limitations

The existing exact permutation and paired-t analysis uses four seeds. The smallest exact two-sided p-value is limited by the sign-flip permutation family. No confirmatory significance claim is supported by this historical evidence.

## UI and reproducibility

The current working copy includes a FastAPI backend and React/Vite frontend connected to actual historical results. Tests, source/config/dataset manifests, and a staged experiment plan are available.

## Limitations

- One dataset family (MNIST).
- Full historical participation.
- Three historical rounds.
- Small historical seed count.
- Limited attacks.
- No confirmatory rerun yet.
- No Git revision history in the recovered original.

## Conclusion

SecureFLResearch is a substantial reproducible baseline and diagnostic platform. It is not yet publication-ready or a novel-defense contribution. Final claims require approved controlled experiments, confirmatory analysis, external citation review, and independent release verification.

## References

See `research/REFERENCES.bib`.

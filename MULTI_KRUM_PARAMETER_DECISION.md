# Multi-Krum Parameter Decision

**Decision date:** 2026-12-05  
**Applies to:** Revised MNIST pilot, ten participating clients, `f_assumed = 2`  
**Decision:** Use `m = 6` as the primary Multi-Krum selection parameter.

## Mathematical basis

Blanchard et al. define Multi-Krum by selecting and averaging `m` of the lowest-scoring updates, subject to the condition

`1 <= m <= n - f - 2`

along with Krum's feasibility requirement `n > 2f + 2` (Blanchard et al., 2017, cited below). For `n = 10` and `f_assumed = 2`:

- Krum feasibility: `10 > 2(2) + 2`, i.e. `10 > 6`.
- Multi-Krum upper bound: `m <= 10 - 2 - 2 = 6`.
- Primary setting: `m = 6`, the largest permitted value under this bound.

Here, `f_assumed` is the server's Byzantine bound used by the aggregation rule. It is not necessarily the actual number of malicious clients. The revised pilot fixes it at two for all eight Multi-Krum configs, including the no-attack controls, where the actual malicious fraction is zero.

## Source

Blanchard, P., El Mhamdi, E. M., Guerraoui, R., and Stainer, J. “Machine Learning with Adversaries: Byzantine Tolerant Gradient Descent.” *Advances in Neural Information Processing Systems 30* (NeurIPS 2017). arXiv:1703.02757. BibTeX key: `blanchard2017krum` in `research/REFERENCES.bib`.

The cited bound motivates this parameter choice; it is not a blanket guarantee for the project’s complete federated-learning setup, attacks, data distribution, implementation, or empirical outcomes.

## Implementation constraint and terminology

`src/securefl/aggregators/aggregation.py` enforces `n > 2f + 2` and `1 <= m <= n-f-2` in `check_krum_feasibility`. For ten participants and `f=2`, `m=6` is valid and `m=8` is rejected before training.

Krum score calculation and Multi-Krum selection are separate operations:

- **Score-neighbor count:** the implementation sums each update's squared distances to `n-f-2` nearest other updates. At `n=10, f=2`, that count is six.
- **Multi-Krum selection count (`m`):** the algorithm selects the `m` lowest-scoring updates for uniform averaging. The primary configuration selects six.

The two counts happen to equal six in the primary configuration, but they have distinct roles. Changing `m` does not change the neighbor count used to calculate scores.

## Exploratory `m=8` status

The implementation does **not** support `m=8` with `n=10, f_assumed=2`; that value violates the enforced bound and is not an executable variant for this threat setting. The implementation does permit `m=8` with `n=10, f_assumed=0`; the two historical clean Multi-Krum pilot runs used that different assumption and completed. Preserve them as historical/exploratory observations only: they are not a direct `m=8` comparison under `f_assumed=2` and do not establish a Byzantine guarantee for that threat setting. The six historical attacked `m=8, f_assumed=2` attempts were rejected before training. No `m=8, f_assumed=2` result or guarantee is claimed.

## Implications

- The revised eight-run Multi-Krum pilot uses `m=6`, seeds 43 and 44, and conditions `identity`, `none`, `scaled_sign_flip`, and `sign_flip`.
- Its files are separated under `configs/pilot_mk_m6/` and its output root is `results_pilot_mk_m6/`; no run is launched as part of this decision.
- Historical results and their original configuration files are preserved. The revised `m=6` configs are a new versioned set and are not retroactively substituted into prior result records.

# Source and Dataset Reproducibility Identity

## Scope and conclusion

This report records remediation of the two High-severity findings in
[`C1_C2_RUNTIME_INDEPENDENT_AUDIT.md`](./C1_C2_RUNTIME_INDEPENDENT_AUDIT.md):
the stale/incomplete source revision manifest (H-1) and the absence of
dataset-byte identity (H-2). Work was limited to the SecureFLResearch v2
workspace. No research experiment, m=6 pilot, dataset download, or final ZIP
was run or created.

**Recommendation: NOT READY for protocol finalization.** The current source
and local MNIST bytes can now be content-verified, but the proposed fixed
55k/5k/10k split is not implemented, acquisition provenance is incomplete,
and several runtime-pairing and protocol decisions remain open. No experiment
or scientific result is established by these software checks.

## H-1: Source manifest reconciliation

The old 354-entry manifest is preserved unchanged as
[`SOURCE_REVISION_MANIFEST_PRE_RECONCILIATION_2026-12-05.json`](./SOURCE_REVISION_MANIFEST_PRE_RECONCILIATION_2026-12-05.json).
It is evidence of the prior snapshot, not a fingerprint of the current tree.
The reconciled [`SOURCE_REVISION_MANIFEST.json`](./SOURCE_REVISION_MANIFEST.json)
uses schema version 1, sorted relative POSIX paths, per-file SHA-256, and an
aggregate SHA-256 over path/hash pairs. It records that no VCS revision is
available and includes a UTC generation timestamp.

The 8 previously listed files with changed hashes are:

| File | Old manifest SHA-256 | Reconciled snapshot SHA-256 |
|---|---|---|
| `data/README.md` | `59c90ca03e0f7f5916bc0339b78e55f1bd3cbab82cc6b240241f28888b5fcbf7` | `4984429f5cea4604861c9ff1c2b84ffddd8efd99320b99613bbea02f92c1eb3c` |
| `src/securefl/cli.py` | `c708013e5506f8335cbd68e5dd40a70d1b10e9c9a0131c6c2a0d66f3b30643ff` | `6483245df391ac3c014893a7a20ea3c08a1da068580916f79036051ec2ea9b05` |
| `src/securefl/data/datasets.py` | `07b83e04f73bbbd93a19dd4a599f933a1190a035b8f8cb46dbe7188549b7ec6c` | `0b3ff985047f02a4c2c9c2515d7902a2fbd986935a1dc2653836c96d6dc9c09d` |
| `src/securefl/data/partition.py` | `b43c029417304a1446b75a285d1791b2ae353948515f5c70fb848fd6a5cf49bf` | `231fa4cf87ca7a69bbf923303516024a7b2846e976b61a07e095588f7a2a1762` |
| `src/securefl/server/simulation.py` | `a08e94c3d28b0cbf19c2af0b1de2f823088cc07aeae5f51121bc8c8c56f62cb7` | `47f3fdbba7b7ef9f7ce8bd15500eb8aa0e64282748fac701ee6755857ffa2da1` |
| `research/EXPERIMENTAL_PROTOCOL.md` | `1ab3e2027534a3ddf01717fa7b8de9aaee429a0f0cee52364d835bfc632dfc4c` | `3deb72250053208f55bbbff9a13fc0989111f40f80b17ee0c0706878241fc6f9` |
| `scripts/create_source_manifest.py` | `d0f92e29e444001c1584405834965bb8b0af5106f3de85a12ad0d1f49d990223` | `e6edd19d2a953b3982e86e97d69200c81eae56816eed7f8916a3481163e86ad7` |
| `tests/test_simulation_integration.py` | `ec8f80e3f5f31da2d977208c536be660fcdac3ba1c96d2ab493316038ca37f37` | `34c2b7532afc08c1dfa0d569877b164cb43b5b75783622e633fd05cc77cf9435` |

Ten paths absent from the old snapshot and included by the reconciled scope
are:

- `reports/C1_C2_CONFIGURATION_VALIDATION.md`
- `reports/C1_C2_RUNTIME_ARTIFACT_VALIDATION.md`
- `reports/C1_C2_RUNTIME_INDEPENDENT_AUDIT.md`
- `reports/COUNTERFACTUAL_INDEPENDENT_AUDIT.md`
- `reports/COUNTERFACTUAL_REMEDIATION_PLAN.md`
- `scripts/create_dataset_identity.py`
- `src/securefl/counterfactual_pair.py`
- `src/securefl/provenance.py`
- `tests/test_counterfactual_pair.py`
- `tests/test_provenance.py`

In the comparison, 163 old entries were omitted under the documented scope:
generated experiment/result summaries, backup snapshots, the legacy data
manifest, and generated package metadata. No listed file was deleted by this
manifest reconciliation. The policy includes relevant source, tests,
configurations, protocol and research documentation; it excludes caches,
builds, environments, generated output trees, raw/processed dataset bytes,
manifest snapshots, the manifest itself, the self-referential reproducibility
report, secret-named files and machine-local files. Excluded categories are
recorded in the manifest.

The generator at [`create_source_manifest.py`](../scripts/create_source_manifest.py)
refuses to replace an existing manifest unless an explicit archive destination
is provided. Verification compares current eligible files and detects changed,
missing, duplicate/malformed and unexpected entries. The pre-reconciliation
snapshot is preserved; each subsequent regeneration also requires an explicit
preservation path.

## H-2: Local MNIST byte identity

[`mnist_dataset_identity.json`](../data/mnist_dataset_identity.json) records
the 8 MNIST files already present locally. SHA-256 and byte size were observed
from those files; no dataset was downloaded.

| Artifact | Bytes | SHA-256 |
|---|---:|---|
| `raw/t10k-images-idx3-ubyte` | 7,840,016 | `0fa7898d509279e482958e8ce81c8e77db3f2f8254e26661ceb7762c4d494ce7` |
| `raw/t10k-images-idx3-ubyte.gz` | 1,648,877 | `8d422c7b0a1c1c79245a5bcf07fe86e33eeafee792b84584aec276f5a2dbc4e6` |
| `raw/t10k-labels-idx1-ubyte` | 10,008 | `ff7bcfd416de33731a308c3f266cc351222c34898ecbeaf847f06e48f7ec33f2` |
| `raw/t10k-labels-idx1-ubyte.gz` | 4,542 | `f7ae60f92e00ec6debd23a6088c31dbd2371eca3ffa0defaefb259924204aec6` |
| `raw/train-images-idx3-ubyte` | 47,040,016 | `ba891046e6505d7aadcbbe25680a0738ad16aec93bde7f9b65e87a2fc25776db` |
| `raw/train-images-idx3-ubyte.gz` | 9,912,422 | `440fcabf73cc546fa21475e81ea370265605f56be210a4024d2ca8f203523609` |
| `raw/train-labels-idx1-ubyte` | 60,008 | `65a50cbbf4e906d70832878ad85ccda5333a97f0f4c3dd2ef09a8a9eef7101c5` |
| `raw/train-labels-idx1-ubyte.gz` | 28,881 | `3552534a0a558bbed6aed32b30c495cca23d567ec52cac8be1a0730e8010255c` |

The manifest identifies `torchvision.datasets.MNIST`, records the inspected
torchvision version as `0.29.2`, and records the runtime `ToTensor` plus
normalization transform. The local acquisition URL and semantic dataset
release version are unknown and remain null; the two URLs in the identity file
are upstream URLs listed by the loader, not evidence of which URL supplied
these local bytes. The four compressed files' local MD5 values were also
checked against the resource checksums declared by that loader. IDX headers
were inspected and indicate 60,000 training and 10,000 test examples with
28x28 images and corresponding labels.

This proves the local files match the recorded SHA-256 values at verification
time. It does not prove which dataset release or download event produced them,
and it does not assert a separate digest over transformed in-memory tensors.
The legacy [`data/manifest.json`](../data/manifest.json) was not changed.

## Fixed split and partition reproducibility

The protocol draft proposes a 55,000/5,000/10,000 train/validation/test
division. The inspected dataset loader still uses the standard MNIST training
and test sets; it does not create the proposed validation split or persist
fixed train/validation/test indices. Therefore, the protocol's proposed
boundaries are **not implemented or verified**, and no exact split identity
for that proposal is claimed.

The client partition code records a deterministic identity derived from the
partition algorithm/version, NumPy version, seed, partition parameters,
client counts and exact client assignments. IID uses a seeded permutation and
array split; Dirichlet partitioning uses seeded class-wise allocation. Runtime
provenance stores the partition identity, and tests verify deterministic
replay, complete sample coverage and overlap rejection on synthetic inputs.
No real MNIST partition was executed in this task, so a realized research-run
partition identity is not available.

## Provenance integration

For new runs, simulation verifies the source manifest before dataset loading,
verifies the dataset artifact identity, and persists source-manifest identity,
dataset identity, configuration seed, train/test boundary and partition
identity in run provenance. Paired C1/C2 artifact validation requires and
compares source, dataset and split identities. The pair validator's existing
configuration matching rules were not changed.

These are local integrity checks, not a signed attestation. Manifests and run
artifacts remain editable by a process with workspace access. Full model
tensors are not persisted, so model/update hashes are fingerprints rather
than independently reconstructible state.

## Verification evidence

Fresh test evidence available for the implemented code:

| Command/check | Result |
|---|---|
| `python -B -m pytest -p no:cacheprovider tests\test_provenance.py tests\test_simulation_integration.py tests\test_counterfactual_pair.py -q` | 107 passed in 31.03 s |
| `python -B -m pytest -p no:cacheprovider -q` | 299 passed, 0 failed, 0 skipped; 1 Starlette/httpx deprecation warning; 25.15 s |
| Ruff check on 9 changed files, excluding the known `TRY004` rule | Passed |
| Ruff format check on the same 9 files | Passed; 9 files already formatted |
| Source-manifest CLI verification | Valid; 201 eligible files, no changed, missing or unexpected entries; final manifest SHA-256 `8df6df1ed1d9bc552c08f74238206a4d01367a060c505d54d53457d6a6de94a9`; aggregate SHA-256 `d365079b820f12690d8b15a923ee7509679778975658ba812897b9b67260f5e2` |
| Dataset-identity CLI verification | Valid; manifest SHA-256 `57f2b0517acdacf89ab3d34f1acaa00be2e505ed995904773248cf152e8829fc` |

The unfiltered Ruff check on the same changed-file set returned exactly one
finding. The existing `TRY004` finding at
[`simulation.py`](../src/securefl/server/simulation.py) line 53 was not
modified or suppressed in source; it remains outside the passing scoped Ruff
check command (`ruff check <changed files> --ignore TRY004`). Its behavior is
tied to the existing `ValueError` validation contract. No other Ruff findings
were reported.
An earlier focused-test attempt was stopped after a slow scan traversed
excluded output trees; the scanner was changed to prune excluded directories
before the final focused and full runs reported above.

After finalizing the remediation-plan evidence, the current manifest was
regenerated using the explicit preservation option. The previous manifest was
preserved at
[`SOURCE_REVISION_MANIFEST_PRE_FINAL_EVIDENCE_2026-12-05.json`](./SOURCE_REVISION_MANIFEST_PRE_FINAL_EVIDENCE_2026-12-05.json).
The generator's immediate verification reported `valid: true`, 201 eligible
files, and no changed, missing or unexpected entries. The reproducibility
report is intentionally excluded from the manifest to avoid self-reference.

## Integrity and protected artifacts

Final read-only checks after implementation and documentation reconciliation
confirmed:

- All 8 m=6 configuration hashes and the generator hash match their existing
  manifest. Generator SHA-256:
  `13b739aa969c1ea3aae57c80bfd79cc0e26f2244743d2bed7f541d124296b508`.
- Historical `results_pilot/` inventory: 26 directories and 52 files.
- `results_pilot_mk_m6/`: empty (0 directories, 0 files).
- Legacy `data/manifest.json` SHA-256:
  `40c54bb38d5a747e0ae3c26f2fa270e5efd694552fecb3ee3ac7129c9eb99ce2`.
- The recovered original project was not targeted by any operation in this
  task. This is an action-scope statement, not an independent full-tree
  before/after digest comparison.

No experiment output or historical manifest was overwritten. The earlier
source manifest was archived as described above; dataset identity generation
refused to replace conflicting identity data.

## Remaining findings and next action

The two High findings from the independent runtime audit are addressed for
the current source snapshot and local MNIST bytes. The project is still **NOT
READY** for protocol finalization because:

1. The proposed fixed train/validation/test split remains unimplemented; no
   exact split indices or approved deterministic split procedure is frozen.
2. The actual MNIST acquisition URL and semantic version are unknown. Other
   datasets not locally available have no byte identity evidence.
3. There is no transformed-tensor hash, signed manifest, immutable external
   provenance anchor or persisted full model state.
4. Runtime-pair audit findings remain: per-run artifacts lack the pair
   execution ID; adjacent-round state continuity and several summary semantics
   are not checked; hard interruption recovery and manifest update race are
   unresolved.
5. Tests still lack some direct negative-path coverage, including client-order
   permutation and exception-path RNG restoration. CPU tests do not establish
   GPU determinism; no GPU evidence is claimed.
6. Protocol choices remain open for attack assumptions/formulas, hypotheses,
   endpoints, seed set, correction family, and C2/C3 interpretation, followed
   by research-owner review.

**Recommended next task:** finalize the dataset split and protocol decisions
before implementing a split change. Start with
[`EXPERIMENTAL_PROTOCOL.md`](../research/EXPERIMENTAL_PROTOCOL.md) and
[`PROJECT_COMPLETION_TRACKER.md`](../PROJECT_COMPLETION_TRACKER.md); record
the agreed boundaries and partition policy before changing code or launching
any experiment.

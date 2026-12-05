# C1/C2 Matched Configuration Validation

**Status:** Implemented; validated with synthetic configuration fixtures. No experiment was run.  
**Scope:** Configuration-level pairing and pre-execution gating only. This does not prove that data files remain unchanged between runs or that runtime schedules/updates match; those require run-artifact checks.

## Matching semantics

The validator compares the complete effective YAML mapping recursively, with type-sensitive values and exact key presence. The only permitted differences are:

| Field | Requirement | Scientific / operational reason |
|---|---|---|
| `counterfactual.condition` | Must be `C1` in the first config and `C2` in the second. | This is the intended treatment distinction. Each value is independently checked, not simply ignored. |
| `run.name` | May differ; each must be a valid single path component and the resulting output destinations must be distinct. | The two runs need distinct run identities to preserve outputs and provenance. |
| `run.output_dir` | May differ; each must be an explicit nonempty path, and the final run destinations must be distinct. | Output roots are operational storage locations, not research treatments. |

Every other effective config field must be present in both configurations and exactly equal, including type. This includes the run seed/device; dataset name/root/download setting, client count, partition and partition parameters; model; all training parameters; federation participation, aggregator, `f_assumed` and `m`; and every attack setting. A missing optional field on one side is still a mismatch. A value of `1` does not match `1.0`, and `false` does not match `0`.

The pair validator has an explicit supported configuration-key schema. Unknown top-level or section keys are rejected even if they happen to be equal in both files; the schema must be reviewed and extended before a new setting can participate in a validated pair. This avoids silently accepting a new effective setting without deciding whether it belongs in the comparison contract.

Both configs must pass the existing `validate_config` rules and additionally meet pair-specific requirements:

- Each config has `counterfactual.condition` and a shared, nonempty, trimmed `counterfactual.pair_id`.
- The `counterfactual` mapping contains no unrecognized keys.
- `run.output_dir` is explicit and nonempty. The run names/destinations are valid and distinct.
- Neither resolved run destination may already exist; the pair is rejected before either runner is called if one output would collide.
- YAML duplicate keys and merge keys are rejected to prevent parser-dependent or obscured effective values.
- Unsupported YAML values that cannot be represented canonically as JSON are rejected.

### Derived values

The following are not independent config exceptions; they are derived from fields that must match:

- Designated malicious identities derive from client count, attack fraction, and run seed.
- Participant schedule derives from active client IDs, participation count, seed, and round.
- Per-client local-training streams derive from seed, round, and client ID.
- `effective_f` derives from observed malicious participants if no explicit value exists; C1/C2 already require explicit `f_assumed`.

The validation manifest records these derivation rules. After execution, runtime diagnostics still need to be compared by `(round, client_id)` to establish that realized participants, stream IDs, and updates match. Config validation alone does not inspect a dataset's bytes or guarantee that separately loaded data are unchanged.

## Validation and provenance output

`validate_pair_configs(c1_path, c2_path)` returns a deterministic report with schema version `securefl-c1-c2-pair-validation/v1`, pair ID, resolved config paths, raw-file SHA-256 and canonical parsed-config SHA-256 for each side, matching and mismatched field paths, allowed differences with their rationale, derived fields, and a valid flag plus sorted failure reasons.

Raw-file hashes retain exact input-byte provenance. Canonical hashes use the same sorted compact JSON representation as the simulation's `summary.json` `config_sha256` (and reject non-finite numbers), so the pair manifest can be associated with actual run summaries. Canonical hashes and validation results are independent of YAML key ordering. Reformatting a YAML file therefore may change its raw hash while preserving the canonical config hash and validation outcome.

The writer uses exclusive creation (`open("x")`): it never overwrites an existing manifest. Invalid validation through the paired-run helper also writes the failure report before raising, and does not invoke the simulation runner.

## Use

Validate without running simulations:

```powershell
securefl validate-pair `
  --c1-config configs/path/to/c1.yaml `
  --c2-config configs/path/to/c2.yaml `
  --manifest-output reports/pairs/example-validation.json
```

Validate, persist provenance, and only then run C1 followed by C2:

```powershell
securefl run-pair `
  --c1-config configs/path/to/c1.yaml `
  --c2-config configs/path/to/c2.yaml `
  --manifest-output reports/pairs/example-validation.json
```

`run-pair` is the supported CLI gate for a matched C1/C2 execution. It validates both files, writes the validation manifest using exclusive creation, then invokes C1 followed by C2. Existing single-run workflows remain available for standalone runs; such runs do not establish a validated pair and must not be presented as a matched C1/C2 comparison solely because their seed values appear equal.

## Error examples

- `C1: counterfactual.condition must be 'C1', got 'C2'`
- `counterfactual.pair_id: C1='study-seed43'; C2='study-seed44'`
- `Unexpected configuration difference: training.rounds: C1=3; C2=4`
- `Unexpected configuration difference: model.name: present in C1; missing in C2`
- `C2: malformed YAML: ... duplicate mapping key 'name' ...`
- `run destination: C1 and C2 resolve to the same output directory; use distinct run.name and/or run.output_dir`

Error lists are sorted to keep reports stable and actionable. Pair-validation errors are raised as `PairValidationError` and carry the complete report in `.report`.

## Test evidence

Added [`test_counterfactual_pair.py`](../tests/test_counterfactual_pair.py). The focused test run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_counterfactual_pair.py -q
```

Focused command result: **49 passed**. Full backend suite: **284 passed, 0 failed, 0 skipped, 1 Starlette/httpx deprecation warning, 28.61 seconds**. Ruff formatting and lint checks passed for the changed Python files. Coverage includes valid allowed differences, all core matching fields (seed, data, model, training, aggregator/federation, attack), missing fields, wrong pair ID/condition, unexpected keys, duplicate/malformed YAML, wrong scalar types, output collisions, deterministic validation across YAML key order, raw/canonical hash provenance, exclusive manifest writes, and proof that invalid pairs do not call the supplied simulation runner.

These are synthetic configuration/runner-stub tests. They do not launch the simulator, validate MNIST artifacts, establish runtime C1/C2 stream matching, or certify GPU determinism.

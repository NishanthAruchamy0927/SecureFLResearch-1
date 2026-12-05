# Statistical Analysis

**Status:** Reproducible analysis of the existing verified canonical 4-seed dataset.

This analysis does not create or interpolate experiments. Four independent seeds are exploratory unless the revised confirmatory protocol is rerun with the frozen seed set.

## Method

- Paired attack-minus-clean differences are matched within seed, aggregator, and round.
- Mean, sample standard deviation, median, IQR, paired t 95% confidence intervals, exact sign-permutation p-values, and Cohen's dz are reported.
- Benjamini-Hochberg adjustment is applied across all 12 reported family entries.
- No claim of statistical significance is made from a single-seed or post hoc observation.

## Results

| aggregator | round | metric | seeds | mean_difference | mean_difference_pp | sample_sd | median | iqr | ci95_low_pp | ci95_high_pp | exact_sign_permutation_p | cohen_dz | bh_adjusted_p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| krum | 1 | accuracy | 4 | -0.010150 | -1.015000 | 0.026347 | 0.000000 | 0.014450 | -5.207413 | 3.177413 | 1.000000 | -0.385242 | 1.000000 |
| krum | 1 | macro_f1 | 4 | -0.012257 | -1.225704 | 0.028641 | 0.000000 | 0.015248 | -5.783173 | 3.331764 | 1.000000 | -0.427950 | 1.000000 |
| krum | 2 | accuracy | 4 | -0.000975 | -0.097500 | 0.003116 | 0.000300 | 0.002125 | -0.593318 | 0.398318 | 1.000000 | -0.312906 | 1.000000 |
| krum | 2 | macro_f1 | 4 | -0.000662 | -0.066198 | 0.002523 | 0.000356 | 0.001889 | -0.467665 | 0.335269 | 1.000000 | -0.262377 | 1.000000 |
| krum | 3 | accuracy | 4 | -0.003375 | -0.337500 | 0.003643 | -0.002550 | 0.003525 | -0.917133 | 0.242133 | 0.250000 | -0.926514 | 0.562500 |
| krum | 3 | macro_f1 | 4 | -0.003390 | -0.338960 | 0.003679 | -0.002535 | 0.003489 | -0.924332 | 0.246411 | 0.250000 | -0.921400 | 0.562500 |
| multi_krum | 1 | accuracy | 4 | -0.003300 | -0.330000 | 0.005766 | -0.004000 | 0.006350 | -1.247498 | 0.587498 | 0.375000 | -0.572321 | 0.562500 |
| multi_krum | 1 | macro_f1 | 4 | -0.003421 | -0.342066 | 0.006883 | -0.004149 | 0.009475 | -1.437272 | 0.753140 | 0.375000 | -0.496988 | 0.562500 |
| multi_krum | 2 | accuracy | 4 | -0.007950 | -0.795000 | 0.004260 | -0.007450 | 0.003250 | -1.472906 | -0.117094 | 0.125000 | -1.866074 | 0.562500 |
| multi_krum | 2 | macro_f1 | 4 | -0.008014 | -0.801402 | 0.004276 | -0.007578 | 0.003663 | -1.481805 | -0.120999 | 0.125000 | -1.874198 | 0.562500 |
| multi_krum | 3 | accuracy | 4 | 0.000900 | 0.090000 | 0.001458 | 0.000750 | 0.001800 | -0.142050 | 0.322050 | 0.375000 | 0.617153 | 0.562500 |
| multi_krum | 3 | macro_f1 | 4 | 0.000944 | 0.094406 | 0.001419 | 0.000703 | 0.001750 | -0.131433 | 0.320245 | 0.375000 | 0.665171 | 0.562500 |

## Limitations

- n=4 seeds provides low power and only 16 possible sign assignments.
- Only MNIST, full participation, 3 rounds, sign-flip representative data, and 4 historical seeds are analyzed.
- The exact permutation p-values and confidence intervals are exploratory.
- No multiple-comparison-adjusted confirmatory claim is supported.

## Configuration comparability audit (2026-12-05)

The canonical metrics table does not carry `f_assumed` or effective Multi-Krum `m`. The legacy Multi-Krum YAML files leave `m` unset, so the implementation defaults to `m=n-f-2`; legacy runs also derive `f` from actual malicious participants when `f_assumed` is absent. Thus the clean condition uses a different effective `f`/`m` than attacked conditions. The six Multi-Krum rows above are not fixed-parameter attack-only comparisons and must be treated as confounded exploratory descriptions, not evidence that changing only the attack caused the reported difference. The revised `m=6, f_assumed=2` pilot has no result files and is not included in this dataset or table.

The generated analysis CSV and Markdown are retained as historical analysis outputs. A future corrected analysis should explicitly join run configuration metadata, report effective `f`/`m`, and omit or separately label any pair whose aggregation settings differ; it must not silently merge the legacy settings with the revised `m=6` experiment.
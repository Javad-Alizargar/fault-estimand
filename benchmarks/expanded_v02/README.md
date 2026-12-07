# Expanded exploratory simulation v02

This dataset is controlled replay from two existing exhaustive static logical-fault censuses. The protocol was saved before this run, after the circuits, census outcomes and earlier pilot results were known. It is exploratory calibration and sensitivity analysis, not a confirmatory experiment, irradiation study, natural missingness study or fresh fault-recovery execution.

The primary Monte Carlo units are 4,000 original selected plans: two circuits, four sample sizes (32, 64, 128, 256) and 500 replicates per circuit/size. Alternative masks, recovery fractions, recovery-visibility scenarios and methods reuse those plans as paired comparisons. The larger number of output rows must not be reported as independent experimental campaigns. Each fixed-condition summary uses 500 original campaign units.

## Files

| File | Content |
|---|---|
| `protocol.json` | Immutable design, selection recipes, grids, input/source hashes and limits saved before computation. |
| `paired_cases.csv.gz` | One row per paired scenario, including actual counts, original sample and recovery seeds, all four interval outputs, same-label comparison and incomplete recovery. |
| `main_summary.csv` | Per-condition coverage, separate lower/upper misses, pointwise Monte Carlo intervals, interval width, paired width gain, recovery counts, null counts and diagnostic gates. |
| `main_decisions.csv` | Illustrative mathematical fraction-threshold classifications and errors. Thresholds are not hardware acceptance criteria. |
| `main_precision.csv` | Qualification for widths .10/.20/.30; these describe precision, not circuit acceptance or conditional coverage. |
| `reveal_paths.csv.gz` | One all-look coverage indicator per original-plan/reveal-order path and first qualification counts. Alternative orders remain paired. |
| `reveal_path_details.csv.gz` | Every reveal for the first three replicates, sufficient for inspectable example trajectories. |
| `reveal_path_summary.csv` | Original-sample simultaneous coverage and precision-path summaries. |
| `alpha_split_cases.csv.gz` and `alpha_split_*.csv` | A bounded, declared error-allocation sensitivity grid with total error .05. No split is chosen after outcomes. |
| `finite_population_exact.csv` | Analytically summed coverage and width for synthetic finite populations, including endpoint and census limits. These are mathematical tests, not additional RTL observations. |
| `receipt.json` | Actual completion status, timings, hashes, cache counts, environment and failed gates. Its presence is necessary to treat the main run as completed. |
| `joint_paths/` | Separately frozen companion replay of the entire initial-plus-recovery trajectory, with its own protocol and receipt. This is not part of the original-only path calculation. |

Fields ending in `_low` and `_high` in the paired cases are integer limits on the population failure **total**; divide by `N` for fractions. `same95_width` and `recovery95_width` are already fractions. `paired_width_gain = same95_width - recovery95_width`, so positive values favour recovery and negative values are genuine losses in precision. Wider recovery cases, zero recovery and complete-data null cases are retained.

`same_labels95` uses exactly the labels observed by recovery, including any unresolved recovery attempts, and reports a standalone .05-error completion envelope. `randomized_recovery95` uses the .025+.025 allocation. `initial_completion975` preserves the .025 base necessary for the entire two-stage .05 guarantee. `complete_sample95_reference` has additional oracle information and is not a same-information competitor. The procedure is fixed in advance; selecting whichever observed interval is narrower is not permitted by these coverage arguments.

`initial_unknown` includes all unresolved planned scenarios. `recovery_n` is the size of the fixed follow-up sample; `recovery_unknown` includes selected but unrevealed follow-up labels. Thus `remaining_unknown = initial_unknown - recovery_n + recovery_unknown`. These counts measure replayed information and planned trial budgets; they do not measure host runtime or actual recovery costs.

The main counts grid uses uniform .10/.30/.50 missingness, failure-enriched missingness, pass-enriched missingness, a fixed site stratum, and a complete-data null control. Recovery visibility is complete, uniform .25 or .50 missingness, or failure-enriched missingness. These mechanisms are imposed on label visibility; the original census outcomes are never changed. Nulls are not removed according to observed outcomes, which would condition coverage on a selected subset.

Coverage and rate Monte Carlo intervals are pointwise 95% Clopper–Pearson intervals evaluated numerically by SciPy. They are distinct from the integer-exact finite-population inference being evaluated. Mean standard errors and the explicitly named normal-approximation interval for mean paired gain describe Monte Carlo estimation uncertainty. None of these intervals is simultaneous across all reported conditions. The exploratory undercoverage screen uses a one-sided binomial calculation with a Bonferroni .01 threshold per exported summary family; a small observed coverage fluctuation is not automatically a failed method.

Errors written as fractions such as `1/200` are exact rational confidence-budget values. Fractional recovery sizes such as `1/4` use ceiling rounding, specified in the protocol. Reveals ordered by true failure status are deliberate stress schedules, not observed hardware timing.

Reproduce from the repository root with the recorded analysis environment:

```text
python analysis/expanded_simulation.py --census-dir pilot/results --output benchmarks/expanded_v02_newrun --repetitions 500
python analysis/expanded_recovery_paths.py --cases benchmarks/expanded_v02_newrun/paired_cases.csv.gz --census-dir pilot/results --output benchmarks/expanded_v02_newrun/joint_paths
```

Output directories must be new. Original artifacts are preserved. The separate companion run verifies unchanged source/input hashes and reconstructs the planned and recovered event IDs before inspecting whole trajectories. See each receipt for the actual tested package versions; do not assume the plotting and simulation environments are identical.

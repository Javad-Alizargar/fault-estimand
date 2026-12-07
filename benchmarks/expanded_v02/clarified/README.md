# Field clarification for expanded v02

The frozen `initial_resolved_fraction` field is a legacy ambiguous name. It means the **failure fraction among initially observed outcomes**, `f/(n-u)`, not the observed fraction `(n-u)/n`. Both precisely named quantities are provided in `initial_mask_status.csv`.

`main_summary_clarified.csv` copies every original scientific result unchanged and adds the effective replicate count for `resolved_only_bias`, plus the count where that bias is undefined because all labels are hidden. Read `bias_effective_replicates.csv` for one row per case configuration rather than repeating it over methods.

`mean_gain`, `mean_unknown`, `mean_recovery_n` and `mean_recovery_v` are case attributes repeated on each method row. The gain is the paired same-label95 width minus recovery95 width; it is not a separate benefit earned by every method. Recovery counts are the shared follow-up experiment specification, not per-method walltime or additional costs. Plot such quantities once per case, for example by selecting only the randomized-recovery row.

Monte Carlo units remain original campaigns within each fixed condition. Main-family and alpha-split-family undercoverage screens use separate Bonferroni .01 adjustments, not a single global .01 guarantee. The inference results have not been rerun or edited. Original input hashes and new derivative hashes are recorded in this directory's receipt.

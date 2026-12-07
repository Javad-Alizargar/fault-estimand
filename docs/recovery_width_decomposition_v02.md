# Why a recovery interval may be wider

This is a post hoc explanatory reanalysis of the frozen exploratory simulation,
not a new sampling experiment. It does not authorize choosing a method or error
allocation after observing outcomes.

For exactly the same actually observed labels, define `W25` as completion width
at the reserved initial error 0.025, `W50` as standalone completion width at
error 0.05, and `Wrec` as the two-stage recovery width with errors 0.025+0.025.
Then, in integer population-total units,

```text
net gain = W50 - Wrec
         = (W25 - Wrec) - (W25 - W50)
         = recovery restriction gain - reserved-error width cost
```

Both the restriction gain and width cost are nonnegative. The recovery
information can restrict the common-base completion set, while the reserved
initial error produces a wider base interval than standalone95 completion.
`W25` explains the difference; it is not an additional nominal95 comparator.
The analysis verifies nesting and this exact integer identity on all 316,000
frozen rows. It also recomputes both error-level completion endpoints using the
integer-exact engine and checks every stored same95 pair. No approximation
replaces interval inversion. Fraction summaries divide the integer quantities
by the corresponding population size.

At `r=0` or `r=u`, restriction gain is zero. This includes `r=u` with unresolved
recovery outcomes: the recovery count is then bounded exactly by `[z,z+v]`,
which is the ordinary same-label common-base completion range. The reserved
error cost remains. Initial `u=r=0` belongs to both mathematical boundary flags;
the disjoint categories below avoid double counting it.

| Actual recovery class | Scenario rows | Recovery narrower | Equal | Recovery wider |
|---|---:|---:|---:|---:|
| No initial unknowns (`u=0`) | 4,520 | 0 | 0 | 4,520 |
| No recovery (`u>0,r=0`) | 23,960 | 0 | 0 | 23,960 |
| Partial recovery (`0<r<u`) | 190,784 | 97,435 | 186 | 93,163 |
| Full recovery (`u>0,r=u`) | 96,736 | 0 | 0 | 96,736 |

Planned recovery fractions zero and one supply 124,000 rows, all wider under
the recovery procedure in this grid. Actual boundary designs total 125,216
rows because ceiling rounding and null unknown sets also create boundary
cases at intermediate planned fractions. These are descriptive counts of
reused scenarios, not independent campaigns, external deployment
probabilities or a basis for selecting a favorable subgroup after observing
outcomes. The full comparison continues to retain every row.

## Three worked traces

All traces use priority8, `N=9216`, `n=128`, replicate zero. They are the first
saved cases matching explicitly post hoc explanatory filters, not typical or
optimized effect-size estimates. `f,u` are the initial failures/unknowns and
`r,z,v` the recovery size, observed failures and unresolved returns.

| Case | `(f,u,r,z,v)` | Same-label97.5 limits | Same-label95 limits | Recovery95 limits | Restriction − cost = net |
|---|---|---|---|---|---|
| F+; half recovery | `(22,65,33,30,0)` | `[2855,6891]` | `[2958,6795]` | `[4315,6891]` | `1460−199=1261` |
| R10; half recovery | `(71,14,7,6,0)` | `[4604,6891]` | `[4718,6795]` | `[4677,6891]` | `73−210=−137` |
| F+; no recovery | `(22,65,0,0,0)` | `[961,7086]` | `[1027,6993]` | `[961,7086]` | `0−159=−159` |

The common confidence target for the primary comparison is at least95%, but
the procedures reserve that error differently and need not have equal actual
coverage. Holding observed labels and their acquisition effort fixed does not
eliminate that difference.

The separate `worked_steps.json` derivative exposes both inference stages.
For the gain, loss and zero-information traces, the inner hidden-failure
limits are `[51,62]`, `[7,13]` and `[0,65]`. Adding the initial failures gives
original-sample count limits `[73,84]`, `[78,84]` and `[22,87]`, respectively.
The outer endpoints exactly reproduce the recorded recovery limits. This
derivative has its own input, parent-receipt, source and engine hashes and
does not modify the original decomposition artifacts.

## The smallest empirical coverage

The observed minimum is `469/500 = 0.938` for AES at `n=256`, nominal95%.
Its pointwise Clopper–Pearson Monte Carlo interval is
`[0.9131474025,0.9574889387]`; the one-sided undercoverage-test p-value is
`0.1308522979`. It appears in 86 summary rows through reused original plans
and the complete-data reference/same-label95 categories. Those rows are not
86 independent low-coverage observations. The prespecified familywise screen
does not flag them, which is not a proof that coverage holds. The theoretical
guarantee still depends on the declared fixed-population sampling contract.

## Files and reproduction

`benchmarks/decomposition_v02/` contains:

- `cases.csv.gz`: case-level limits, exact integer decomposition, fraction
  displays, both boundary flags and disjoint actual-recovery classes.
- `summary.csv`: all 632 circuit/sample-size/mask/allocation/visibility groups,
  each retaining 500 original plans; paired mean differences and Monte Carlo
  standard errors are computed within each group.
- `win_tie_loss.csv`: transparent grid counts by actual and planned recovery
  categories, with their denominators.
- `worked_traces.json`: the three observed traces and their selection rule.
- `minimum_coverage_cells.csv`: all 86 rows attaining the empirical minimum,
  retaining the original nominal error, denominator and Monte Carlo interval.
- `protocol.json` and `receipt.json`: source/input/output hashes, exact checks,
  environment, limits and timings. The protocol was fixed before this
  computation but after inspecting the earlier study, hence explicitly post hoc.

Run from the repository with the installed package and standard library:

```text
python analysis/decompose_recovery_v02.py --source benchmarks/expanded_v02 --output reproduction/decomposition_v02
python analysis/explain_recovery_traces_v02.py --source reproduction/decomposition_v02 --output reproduction/decomposition_v02/worked_steps.json
```

Use a new output directory. The reported run took about 197 seconds on the
shared Windows host; this is a reproduction receipt, not a performance claim.
Gzip headers and timestamps can change on replay; compare decompressed rows,
integer identities and summary numbers against the saved artifacts.

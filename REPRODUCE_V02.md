# Reproduce the v0.2 computational evidence

Run commands from the repository root unless a directory change is shown. Use
new output directories: the analysis scripts preserve earlier results. The
recorded runs used Python 3.12.10 on Windows. Core package metadata permits
Python 3.11+, but do not assume every optional pinned analysis dependency is
available on every interpreter/platform.

The underlying studies are exploratory. The circuits and earlier results were
known before the expanded protocol was frozen. Monte Carlo replay, mathematical
enumeration, actual circuit evaluation and controlled process termination are
separate evidence categories.

## 1. Install the core and run its example

Create and activate a fresh virtual environment using the commands appropriate
to your shell, then:

```text
python -m pip install .
python examples/quickstart.py
python -m unittest discover -s tests -p test_exact.py -v
python -m unittest discover -s tests -p test_campaign.py -v
python -m unittest discover -s tests -p test_ledger.py -v
```

The core and ledger have no third-party runtime dependency. The example uses
synthetic labels and is not circuit evidence. For **all** tests, also install
SciPy as described below; `test_expanded_simulation.py` is an analysis test.

## 2. Verify or rebuild the actual logical-fault censuses

Install the pinned synthesis tools in an isolated environment with the package:

```text
python -m pip install .
python -m pip install -r pilot/requirements.txt
cd pilot
python verify_outputs.py
```

To regenerate the bundled synthesis/census artifacts, remain in `pilot/` and
run:

```text
python synthesize.py
python run_census.py
python check_spotcases.py
python verify_outputs.py
cd ..
```

These pilot commands replace their generated outputs. Use a separate checkout
or copy before changing the RTL, tool versions or model. The pinned environment
contains YoWASP Yosys 0.71.0.0.post1285, YoWASP runtime1.96 and Wasmtime47.0.1;
the complete pins are in `pilot/requirements.txt`.

Expected populations are 9,216 priority-encoder events (5,536 output
differences) and 178,432 AES-byte events (25,940 differences). All 512 clean
input/design cases agree with independent mathematical oracles; 28 selected
faulted cases have separate Yosys checks. This is settled, two-state,
primitive-output inversion, not physical SET/SEU, timing or configuration-bit
injection. `pilot/source_manifest.json` pins upstream commits and licences.

## 3. Numerical-analysis environment and independent checks

Use a fresh environment to match the recorded expanded/comparator environment:

```text
python -m pip install .
python -m pip install -r requirements-comparator.txt
python -m unittest discover -s tests -v
python analysis/check_prototype_independently.py --output-dir reproduction/independent_checks
python analysis/compare_scipy_same_information.py --cases benchmarks/cases.csv --output-dir reproduction/scipy_comparison
```

This environment pins SciPy1.16.3 and NumPy2.5.5. The portable comparator expects
the `nominal_error` column in the bundled calibration_03 `benchmarks/cases.csv`.
It supplies the same counts, missing labels and declared budgets to both
implementations. SciPy supplies CDF/SF evaluation; endpoint inversion and
campaign rules are custom comparator code. Saved verification receipts are in
`benchmarks/verification/`.

The exact boundary `N=80,n=1,x=0,alpha=.025` returns [0,78]. The .025+.025
recovery budget after fully observing one recovered pass also returns [0,78],
whereas standalone .05 completion returns [0,77]. This confidence-budget cost
is expected and is retained.

## 4. Expanded paired replay and audit

```text
python analysis/expanded_simulation.py --census-dir pilot/results --output reproduction/expanded_v02 --repetitions 500
python analysis/check_expanded_outputs.py --folder reproduction/expanded_v02
python analysis/expanded_recovery_paths.py --cases reproduction/expanded_v02/paired_cases.csv.gz --census-dir pilot/results --output reproduction/expanded_v02/joint_paths
python analysis/clarify_expanded_fields.py --source reproduction/expanded_v02 --output reproduction/expanded_v02/clarified
```

The first command saves its protocol before computing. Its reference run took
about six minutes on the recorded shared host; runtime is not guaranteed.
There are 4,000 independently seeded original plans and 316,000 **paired**
scenario rows, with R=500 within each fixed condition. The output includes
coverage/width/tail misses, same-label comparisons, incomplete recovery,
precision qualification, alpha-allocation sensitivity and exact finite-N
checks. It uses integer-exact inference throughout.

The audit independently reconciles every main row and summary, checks hashes,
retains null cases and performs production-engine spotchecks. The joint-path
command separately checks every initial and recovery reveal: 3,000
campaign/mask cases and three paired orders give 9,000 paths. Alternative orders
must not be pooled as independent replications.

The clarification command does not change the original results. It adds the
precise field dictionary and effective denominators. Legacy
`initial_resolved_fraction` means the complete-case **failure** fraction
`f/(n-u)`, not observed share `(n-u)/n`. Gain and recovery counts are case
attributes repeated over method rows; plot them once per case or select the
recovery row. The frozen run had no all-hidden initial case, so all bias
denominators were 500, but the distinction remains explicit.

Use `receipt.json` to establish that a run completed. Zero diagnostic flags do
not prove every scientific assumption. Pointwise Monte Carlo intervals are not
simultaneous across the grid; main and alpha-family undercoverage screens have
separate corrections. Width targets .10/.20/.30 qualify precision, not device
acceptance. Methods are predeclared, with no post-hoc choice of the narrower
observed interval.

## 5. Census description, runtime and figure generation

The explanatory [recovery-width decomposition](docs/recovery_width_decomposition_v02.md)
uses the already frozen expanded cases. It recomputes exact completion bounds
at both error levels and checks the information-gain minus error-cost identity:

```text
python analysis/decompose_recovery_v02.py --source benchmarks/expanded_v02 --output reproduction/decomposition_v02
python analysis/explain_recovery_traces_v02.py --source reproduction/decomposition_v02 --output reproduction/decomposition_v02/worked_steps.json
```

This is post hoc explanatory analysis, not a new observation or independent
sampling experiment. It retains all rows and separates actual zero/full recovery
from partial recovery, as well as the originally planned allocation fractions.

Use a **separate** plotting/runtime environment:

```text
python -m pip install .
python -m pip install -r analysis/requirements.txt
python analysis/census_characterization.py --pilot pilot --output reproduction/census_v02
python analysis/benchmark_exact.py --output reproduction/runtime_v02 --repetitions 5
```

Cross-check the saved figure inputs without changing them:

```text
python analysis/audit_plot_data_v02.py --base benchmarks --output reproduction/plot_audit_v02.json
```

This verifies the census identities across sites, stimuli, primitive types,
Hamming-zero mass and weighted depth groups; original and joint all-look
coverage flags against their final intervals; positive walltimes used on log
axes; and zero/positive tail-error counts. It retains quantized CPU zeros.

The recorded plotting/runtime pins are NumPy2.3.2, SciPy1.16.3,
Matplotlib3.9.0 and pandas2.2.2. Do not describe this as the same environment as
the NumPy2.5.5 numerical run. Exact inference uses the standard library; each
receipt records its actual environment.

The benchmark contains 30 parameter conditions, five repetitions and two
implementations. Timing ranges mix the explicitly selected failure counts and
repetitions. Walltime is measured at high resolution; Windows process CPU
timing can quantize short calls to zero, retained in the raw CSV. Warm exact
calls use memoization and conventional calls are uncached; their difference is
cache behaviour, not a fair claim of uncached algorithmic superiority. Memory
is Python-traced allocation, excluding native memory and whole-process RSS.

Generate figures from bundled frozen numeric data into a directory you choose:

```text
python analysis/figures_v02.py --data benchmarks --output YOUR_ARTWORK_DIRECTORY --only 1 2 3 4 5 6 --execution-subdir execution_v02b
```

`YOUR_ARTWORK_DIRECTORY` is a path you supply, outside the public repository
when producing publication artwork. Figure 5 uses the frozen producer's
80-case v02b data; current alpha2 checks are separately documented. No
manuscript or publication artwork is distributed here. A new
complete data tree can replace `benchmarks` after corresponding regenerated
`census_v02`, `expanded_v02` and `runtime_v02` folders are arranged together.

## 6. Controlled process termination and recovery

Two software versions have different execution evidence. The completed
**alpha1 producer** is commit
`8b42d812111d77d460209cc04a9c9f84aff3393d`, tag `v0.0.2a1`.
Its corrected v02b receipt reports 80 PID-verified terminations, 20 clean
comparison campaigns, 5,120 final-label and 1,280 recovery-label comparisons
with no disagreement, 80 matched numerical reports and 140/140 expected
refusals. There were 20 lost evaluated jobs and 40 infrastructure-unknown
attempts. The independent verifier checked 688 artifacts, 100 databases,
340 worker receipts, the exact grid/recovery sets and 6,400 full-output census
comparisons. These repeated events and checks are not independent physical
observations or a measured runtime advantage.

Create a separate producer checkout without changing your current checkout:

```text
git worktree add --detach ../faultestimand-producer-v02b 8b42d812111d77d460209cc04a9c9f84aff3393d
cd ../faultestimand-producer-v02b
```

Create and activate a separate Python 3.12 environment for that checkout, then
install its package. Do not mix it with the current alpha2 environment.

```text
python -m pip install .
python pilot/check_execution.py --run benchmarks/execution_v02b --output v02b-verification-new.json
python pilot/interruption_study.py run --output reproduction/execution_v02b --seeds 10 --sample-size 64
```

The study uses the installed package and standard-library SQLite with the
frozen synthesized netlists; it does not rerun Yosys or read census labels as
worker outcomes. It launches and terminates only its own child processes.
The completed grid is two circuits, ten seeds and four explicit kill barriers.
The first checker command inspects saved artifacts; the run command executes
fresh processes and generates new recovery selections.

Recovery seeds are drawn after the initial snapshot is frozen. To replay the
saved recovery selections into another new output directory:

```text
python pilot/interruption_study.py run --output reproduction/execution_v02b_replay --seeds 10 --sample-size 64 --replay-recovery-seeds benchmarks/execution_v02b/recovery_seed_manifest.json
```

If reproducing your own new run, point the manifest argument to its output
directory instead. Read `pilot/LEDGER_README.txt` for PID verification, commit
barriers, same-outcome recovery, recovery-plan locking and limitations. Earlier
`execution_v02` and smoke directories are development history, not substitutes
for corrected v02b evidence. This is controlled process termination, not a test
of power loss, disk corruption, network filesystems or concurrent writers.

Return to the **current alpha2 checkout and its own environment** for new
ledger-v2 execution. Alpha2 rejects legacy ledger-v1 databases; do not use the
old v02b recovery manifest as if it bound the new semantic driver. Current
targeted checks use a separate v02c manifest and fresh databases:

```text
python -m pip install .
python pilot/check_execution.py --run benchmarks/execution_v02c --output v02c-verification-new.json
python pilot/interruption_study.py run --output reproduction/execution_v02c --seeds 1 --sample-size 64
```

The completed alpha2 v02c receipt reports eight PID-verified terminations, two
clean campaigns, 512 final-label and 128 recovery-label comparisons with no
disagreement, eight matched numerical reports and 14/14 expected refusals.
It records two lost evaluated jobs and four infrastructure-unknown attempts.
The separate checker verifies 84 artifacts, ten databases, 34 worker receipts
and 640 full-output census comparisons. Both the parent and actual workers
used optimization level zero. Unit-test runs under `-O` are separate evidence;
they do not make this an optimized-worker experiment.

For an exact logical replay of the current source-bound recovery selections:

```text
python pilot/interruption_study.py run --output reproduction/execution_v02c_replay --seeds 1 --sample-size 64 --replay-recovery-seeds benchmarks/execution_v02c/recovery_seed_manifest.json
python pilot/check_execution.py --run benchmarks/execution_v02c --compare reproduction/execution_v02c_replay --output v02c-replay-verification-new.json
```

The exact inference module is unchanged; the changed ledger/controller modules
are covered by their own current-release checks. The refreshed
alpha2 installed-wheel exercise has completed: `benchmarks/reproduction_v02a2.json`
records eight installed commands and six bound refusal probes, including the
new registered-recovery path. `benchmarks/reproduction_v02a1.json` preserves
the historical alpha1 exercise. Neither is an unfamiliar-human user study.

## 7. What should and should not match

The separate [installed-wheel exercise](docs/installed_reproduction_v02.md)
documents fresh-environment installation, the actual CLI and bundled example,
census-label import and bound-snapshot refusals. Its public receipt is
`benchmarks/reproduction_v02.json`. This assisted developer exercise does not
supply unfamiliar-human usability evidence.

Frozen hashes identify the artifacts actually reported. The source and input
hashes must match before comparing a reproduction to those results. The pilot
has deterministic event-file checks. Expanded gzip headers, protocol dates,
runtime measurements and receipt timestamps may differ on a new run; compare
decompressed rows and numerical results rather than requiring identical
compressed/archive hashes. The summary reconciliation tolerance is 1e-12.

The independent tests and same-information comparator verify implemented
calculations within their stated scope. They do not validate physical fault
models, prove randomization was honest, demonstrate unfamiliar-human benefit,
or guarantee journal acceptance. All evaluation assistance is disclosed in
the relevant receipts.

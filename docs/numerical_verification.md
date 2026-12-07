# Reproducible numerical checks

This bundle contains independent numerical verification and a configured conventional comparator. It contains no manuscript, review correspondence or publication figures. All listed analyses are AI-assisted developer-side checks; they are not unfamiliar-human usability evidence. The receipts explicitly disclose assistance and corrections.

Install the research package in a fresh environment from the public repository, then install the comparator's pinned numerical dependency:

```text
python -m pip install .
python -m pip install -r requirements-comparator.txt
python analysis/check_prototype_independently.py --output-dir results/independent_checks
python analysis/compare_scipy_same_information.py --cases benchmarks/cases.csv --output-dir results/scipy_comparison
```

The destination paths assume these two scripts are placed in `analysis/` and the allowed exploratory calibration table is placed at `benchmarks/cases.csv`. An absolute input path may instead be supplied locally; generated receipts use a normalized public path and its content hash. Use a new output directory for a new run. These scripts require an installed `faultestimand` package; they do not import from a hard-coded developer directory.

`check_prototype_independently.py` enumerates concrete subsets of labelled finite binary populations, independently of the implementation's combinatorial tail formula and binary search. It checks complete intervals, coverage, partial-completion hulls, contraction and two-stage recovery. It additionally checks the exact equality boundary `N=80, n=1, x=0, alpha=.025`: the upper population-total limit is 78 because the inclusive lower tail at K=79 is exactly alpha/2 and is excluded under the documented strict-tail rule. This added equality check is prospective; earlier receipts are not rewritten to claim it was present.

`compare_scipy_same_information.py` supplies both approaches the same population size, planned sample size, failures, unresolved count, recovery size, recovered failures and row-level `nominal_error`. Recovery uses the declared .025+.025 split; the standalone 95% same-labels comparator uses .05. SciPy provides its `hypergeom.cdf` and `hypergeom.sf` functions. Validation, endpoint inversion, completion projection, two-stage composition and threshold decisions are additional custom code in this comparator. They must not be described as native SciPy campaign-analysis features.

The comparator checks planned completion, same-labels completion at .025, standalone same-labels completion at .05, and randomized recovery. It also checks all complete-sample counts x=0,...,128 at N=9,216 and N=178,432 for both .025 and .05 error levels. It excludes the deliberately unsupported resolved-only policy from claims about correct SciPy use. The saved pilot table does not contain the full sample failure count needed to reconstruct its complete-reference rows, so those rows are not silently claimed as reanalysed. Standalone .05 inference must not be confused with a common .025 base used to guarantee an entire two-stage .05 trajectory.

Integer-exact test inversion and SciPy's floating-point implementation are different computational representations of the same stated probability model. Agreement in the tested cases is not a universal numerical guarantee. The included timings are one-pass diagnostics, not a replicated performance comparison.

The comparison input is exploratory controlled missingness replay from two executed static combinational fault censuses. It is not irradiation, a natural missing-data study or fresh recovery execution. Exact subset enumeration is mathematical validation, not additional FPGA experimental evidence.

The implementation assumptions remain necessary: a fixed well-defined population and outcome per scenario, one precommitted SRSWOR sample, a frozen randomized recovery design when used, and the same fault/oracle definition across attempts. The scripts do not establish those real-world premises merely by checking arithmetic.

The normalized bundle was validated with SciPy 1.16.3 and NumPy 2.5.5 on Python 3.12.10 in a separate comparator environment. Other project analyses or plotting environments may use different NumPy versions; this is not a claim of a unified project environment. The prototype arithmetic has no runtime third-party dependency. Source and input hashes in the receipts identify what was actually checked; a later source change requires an appropriate new check. Public receipts belong in `benchmarks/verification/`. The final comparator receipt uses calibration_03; its input hash identifies the exact table tested.

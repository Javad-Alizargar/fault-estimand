"""Independent subset-enumeration check; not a production implementation.

Unlike the prototype's combination-weight formula and binary search, this
reference counts outcomes over every concrete subset of labelled binary lists.
These are mathematical software tests, not RTL or physical experiment results.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
from fractions import Fraction
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import sys

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--output-dir', type=Path, default=Path('results/independent_checks'))
args = parser.parse_args()
HERE = args.output_dir
HERE.mkdir(parents=True, exist_ok=True)
if (HERE / 'independent_prototype_check.json').exists():
    raise FileExistsError('Use a fresh output directory to preserve the previous receipt')
import faultestimand.exact as implementation
from faultestimand.exact import complete_interval, partial_interval, recovery_interval

# Exact equality is rejected because both inclusive tails must exceed alpha/2.
# At K=79, P(X=0|N=80,n=1)=1/80=.0125, exactly alpha/2.
assert complete_interval(80,1,0,'0.025') == (0,78)
equality_boundary = dict(N=80,n=1,x=0,error='1/40',expected=[0,78],
                         excluded_K=79,equal_tail='1/80',status='pass')

errors = [Fraction(1, 20), Fraction(2, 5)]
reference = {}
complete_checks = projection_checks = coverage_checks = 0
minimum_coverage = {str(error): Fraction(1) for error in errors}

for N in range(1, 13):
    for n in range(N + 1):
        samples = list(combinations(range(N), n))
        laws = {
            M: Counter(sum(i < M for i in sample) for sample in samples)
            for M in range(N + 1)
        }
        for error in errors:
            intervals = []
            for x in range(n + 1):
                accepted = []
                for M, law in laws.items():
                    lower_tail = Fraction(sum(count for k, count in law.items() if k <= x), len(samples))
                    upper_tail = Fraction(sum(count for k, count in law.items() if k >= x), len(samples))
                    if lower_tail > error / 2 and upper_tail > error / 2:
                        accepted.append(M)
                expected = (min(accepted), max(accepted))
                actual = complete_interval(N, n, x, error)
                assert actual == expected, (N, n, x, error, expected, actual)
                intervals.append(expected)
                reference[N, n, x, error] = expected
                complete_checks += 1
            for M, law in laws.items():
                coverage = Fraction(sum(count for x, count in law.items() if intervals[x][0] <= M <= intervals[x][1]), len(samples))
                assert coverage >= 1 - error, (N, n, M, error, coverage)
                minimum_coverage[str(error)] = min(minimum_coverage[str(error)], coverage)
                coverage_checks += 1
            for f in range(n + 1):
                for u in range(n - f + 1):
                    sets = intervals[f:f + u + 1]
                    expected = (min(t[0] for t in sets), max(t[1] for t in sets))
                    actual = partial_interval(N, n, f, u, error)
                    assert actual == expected, (N, n, f, u, error)
                    if u:
                        for next_f in (f, f + 1):
                            next_bound = partial_interval(N, n, next_f, u - 1, error)
                            assert actual[0] <= next_bound[0] <= next_bound[1] <= actual[1]
                    projection_checks += 1

recovery_checks = 0
recovery_min = {}
for first, second in [(Fraction(1, 40), Fraction(1, 40)), (Fraction(1, 5), Fraction(1, 5))]:
    key = str(first + second)
    recovery_min[key] = Fraction(1)
    for N in range(1, 8):
        for n in range(N + 1):
            samples = list(combinations(range(N), n))
            for M in range(N + 1):
                for mask in ("failures", "passes", "even_ids", "all"):
                    for budget in ("zero", "half", "all"):
                        coverage = Fraction(0)
                        for sample in samples:
                            missing = tuple(i for i in sample if mask == "all" or (mask == "failures" and i < M) or (mask == "passes" and i >= M) or (mask == "even_ids" and i % 2 == 0))
                            f = sum(i < M for i in sample if i not in missing)
                            u = len(missing)
                            r = {"zero": 0, "half": u // 2, "all": u}[budget]
                            recoveries = list(combinations(missing, r))
                            for recovery in recoveries:
                                z = sum(i < M for i in recovery)
                                lo, hi = recovery_interval(N, n, f, u, r, z, initial_error=first, recovery_error=second)
                                if lo <= M <= hi:
                                    coverage += Fraction(1, len(samples) * len(recoveries))
                                # Every recovery prefix must enclose its full recovery interval.
                                for prefix in range(r + 1):
                                    prefix_z = sum(i < M for i in recovery[:prefix])
                                    plo, phi = recovery_interval(N, n, f, u, r, prefix_z, r - prefix, first, second)
                                    assert plo <= lo <= hi <= phi
                                recovery_checks += 1
                        assert coverage >= 1 - first - second, (N, n, M, mask, budget, coverage)
                        recovery_min[key] = min(recovery_min[key], coverage)

source_file = Path(implementation.__file__)
report = {
    "status": "pass",
    "scope": "Independent exact finite-list subset enumeration; no RTL or physical experiment",
    "completed_utc": datetime.now(timezone.utc).isoformat(),
    "python": sys.version,
    "source_file": "faultestimand/exact.py",
    "source_sha256": sha256(source_file.read_bytes()).hexdigest(),
    "checker_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
    "exact_equality_boundary": equality_boundary,
    "evaluator": "AI-assisted developer-side check; not an unfamiliar-human reproduction",
    "assistance": "A separate reviewer identified the equality case and the checker added it prospectively; it is not retroactively counted in earlier tests.",
    "complete_endpoint_comparisons": complete_checks,
    "fixed_sample_coverage_conditions": coverage_checks,
    "partial_projection_conditions": projection_checks,
    "fixed_sample_minimum_coverage": {k: str(v) for k, v in minimum_coverage.items()},
    "recovery_realizations_checked": recovery_checks,
    "two_stage_minimum_coverage": {k: str(v) for k, v in recovery_min.items()},
    "limits": [
        "Complete-sample checks: N 1 through 12, all n, M and observed counts; alpha 0.05 and 0.4.",
        "Recovery: N 1 through 7, all n and M; four outcome/site-dependent masks; r zero, floor(u/2), or u.",
        "Recovery confidence errors 0.025+0.025 and 0.2+0.2; the latter is a numerical stress setting, not the proposed research confidence level.",
        "Prefix containment was checked in ID order. The written proof covers arbitrary reveal order because all compatible complete counts are enclosed.",
        "This checks arithmetic and finite cases, not log provenance, actual randomization, large-population performance or fault-model validity."
    ]
}
destination = HERE / "independent_prototype_check.json"
destination.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
print(json.dumps(report, indent=2))

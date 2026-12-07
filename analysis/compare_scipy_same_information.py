"""Configured SciPy comparator: same counts, design and confidence split.

SciPy supplies its hypergeometric CDF/SF; endpoint inversion, completion
projection, recovery composition and validation here are additional custom
code. This does not attribute those domain rules natively to SciPy.
"""
import argparse
import csv
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import platform
import sys
import time
import scipy
import numpy
from scipy.stats import hypergeom

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--cases',type=Path,default=Path('benchmarks/cases.csv'))
parser.add_argument('--output-dir',type=Path,default=Path('results/scipy_comparison'))
args=parser.parse_args()
HERE=args.output_dir
HERE.mkdir(parents=True,exist_ok=True)
if (HERE/'scipy_same_information_receipt.json').exists():
    raise FileExistsError('Use a fresh output directory to preserve the previous receipt')
import faultestimand.exact as exact
CASES=args.cases


@lru_cache(maxsize=None)
def scipy_complete(N, n, x, error):
    if not all(type(v) is int for v in (N, n, x)) or not 0 <= x <= n <= N or N == 0:
        raise ValueError("Require integer 0<=x<=n<=N and positive N")
    if not 0 < error < 1:
        raise ValueError("Invalid confidence error")
    if n == 0:
        return 0, N
    if n == N:
        return x, x
    a, b = x, N-n+x
    while a < b:
        mid = (a+b)//2
        # P(X >= x), evaluated through SF to avoid subtracting CDF from one.
        if hypergeom.sf(x-1, N, mid, n) > error/2:
            b = mid
        else:
            a = mid+1
    lower = a
    a, b = x, N-n+x
    while a < b:
        mid = (a+b+1)//2
        if hypergeom.cdf(x, N, mid, n) > error/2:
            a = mid
        else:
            b = mid-1
    return lower, a


def scipy_partial(N, n, f, u, error):
    if type(u) is not int or u < 0 or f+u > n:
        raise ValueError("Invalid unresolved count")
    return scipy_complete(N, n, f, error)[0], scipy_complete(N, n, f+u, error)[1]


def scipy_recovery(N, n, f, u, r, z, first=.025, second=.025):
    if not 0 <= z <= r <= u or f+u > n or first+second >= 1:
        raise ValueError("Invalid frozen recovery counts or budget")
    if u == 0:
        return scipy_complete(N, n, f, first)
    lo, hi = scipy_complete(u, r, z, second)
    return scipy_complete(N, n, f+lo, first)[0], scipy_complete(N, n, f+hi, first)[1]


rows = list(csv.DictReader(CASES.open(encoding="utf-8")))
supported = [r for r in rows if r["method"] in {"planned_completion", "same_labels_completion", "same_labels_completion95", "randomized_recovery"}]
assert len(supported) > 0


def evaluate(row, baseline):
    N,n,f,u,r,z = (int(row[k]) for k in ("N","n","known_failures","unknown","recovery_n","recovery_failures"))
    declared_error=row['nominal_error']
    if row["method"] == "planned_completion":
        return scipy_partial(N,n,f,u,float(declared_error)) if baseline else exact.partial_interval(N,n,f,u,declared_error)
    if row["method"] in {"same_labels_completion", "same_labels_completion95"}:
        return scipy_partial(N,n,f+z,u-r,float(declared_error)) if baseline else exact.partial_interval(N,n,f+z,u-r,declared_error)
    if float(declared_error) != .05:
        raise ValueError('Recovery comparator requires the declared .025+.025 split; total nominal_error must be .05')
    return scipy_recovery(N,n,f,u,r,z) if baseline else exact.recovery_interval(N,n,f,u,r,z,initial_error=".025",recovery_error=".025")


timings = {}
outputs = {}
for label, baseline in [("configured_scipy", True),("production_integer_exact", False)]:
    scipy_complete.cache_clear()
    exact._complete.cache_clear()
    exact._tail_weight.cache_clear()
    started = time.perf_counter()
    outputs[label] = [evaluate(row,baseline) for row in supported]
    timings[label] = time.perf_counter()-started

differences = []
for i,row in enumerate(supported):
    saved = (int(row["low"]),int(row["high"]))
    conventional = outputs["configured_scipy"][i]
    production = outputs["production_integer_exact"][i]
    if not saved == conventional == production:
        differences.append(dict(row=row,saved=saved,scipy=conventional,production=production))

endpoint_checks = []
for N in (9216,178432):
    for error in ('.025','.05'):
        for x in range(129):
            actual = exact.complete_interval(N,128,x,error)
            conventional = scipy_complete(N,128,x,float(error))
            assert actual == conventional, (N,x,error,actual,conventional)
            endpoint_checks.append(dict(N=N,n=128,x=x,error=error,limits=list(actual)))
assert not differences, differences[:3]

equality_exact=exact.complete_interval(80,1,0,'0.025')
equality_scipy=scipy_complete(80,1,0,.025)
assert equality_exact == (0,78)
assert equality_scipy == equality_exact

# Equal-threshold decisions use the identical <= and > conventions.
decisions_checked = 0
for i,row in enumerate(supported):
    N = int(row["N"])
    for numerator in (0,1,5,10,25,50,75,100):
        def decision(limits):
            lo,hi=limits
            return "below" if hi*100 <= numerator*N else "above" if lo*100 > numerator*N else "unresolved"
        assert decision(outputs["configured_scipy"][i]) == decision(outputs["production_integer_exact"][i])
        decisions_checked += 1

report = dict(status="pass", completed_utc=datetime.now(timezone.utc).isoformat(),
              scope="Same-information supported-count numerical comparator; not an end-to-end log adapter or human usability comparison",
              python=sys.version, scipy_version=scipy.__version__, numpy_version=numpy.__version__, platform=platform.platform(),
              input_path="benchmarks/cases.csv (path supplied by --cases)",
              input_sha256=hashlib.sha256(CASES.read_bytes()).hexdigest(),
              production_sha256=hashlib.sha256(Path(exact.__file__).read_bytes()).hexdigest(),
              comparator_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              pilot_rows_compared=len(supported), full_count_endpoint_checks=len(endpoint_checks),
              threshold_decisions_compared=decisions_checked, mismatches=differences,
              equality_boundary=dict(N=80,n=1,x=0,error='1/40',exact=list(equality_exact),scipy=list(equality_scipy),excluded_K79_tail='1/80'),
              evaluator="AI-assisted developer-side numerical comparison; not an unfamiliar-human reproduction",
              assistance="Developed after a mathematical review clarified the common confidence budget. It uses existing inference and does not establish new mathematics.",
              timing_seconds=timings,
              input_information="Identical N,n,known failures,unresolved,recovery n,recovery failures and row nominal_error; recovery uses alpha=.025 beta=.025; standalone same-labels95 uses .05",
              native_scipy="hypergeom.cdf and hypergeom.sf; floating-point evaluation",
              added_custom_code="Input validation; integer endpoint search; completion projection; two-stage composition; threshold rules",
              limitations=["Agreement is limited to tested conditions; SciPy floating-point tails are not exact rational arithmetic",
                           "Planned-completion, both .025 and standalone .05 same-labels completion, and randomized-recovery rows were compared; saved rows lack complete-sample failure counts",
                           "All x=0..128 complete intervals at errors .025 and .05 were additionally checked at both N as analytical parameter cases",
                           "Standalone same-labels .05 intervals and the common-base .025 intervals have different confidence-budget roles; their joint trajectory is not automatically .05",
                           "One timing pass per implementation with initially cold caches; not a replicated performance benchmark",
                           "Context, provenance, installation and log parsing are not assessed by this count-only comparator",
                           "The intentionally unsupported resolved-only policy is not attributed to SciPy or another package"])
(HERE / "scipy_same_information_receipt.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
(HERE / "scipy_endpoint_checks.json").write_text(json.dumps(endpoint_checks,indent=2)+"\n",encoding="utf-8")
print(json.dumps(report,indent=2))

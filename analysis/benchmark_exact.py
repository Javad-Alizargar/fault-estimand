"""Repeated indicative inference costs and floating-tail diagnostics on a shared host."""
import argparse,csv,hashlib,json,math,platform,random,time,tracemalloc
from fractions import Fraction
from pathlib import Path
import scipy,numpy
from scipy.stats import hypergeom
import faultestimand.exact as exact

def conventional(N,n,x,error):
 lo,hi=x,N-n+x
 while lo<hi:
  mid=(lo+hi)//2
  if hypergeom.sf(x-1,N,mid,n)>error/2:hi=mid
  else:lo=mid+1
 lower=lo;lo,hi=x,N-n+x
 while lo<hi:
  mid=(lo+hi+1)//2
  if hypergeom.cdf(x,N,mid,n)>error/2:lo=mid
  else:hi=mid-1
 return lower,lo

def save(path,rows):
 with path.open('w',encoding='utf-8',newline='') as h:w=csv.DictWriter(h,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

def run(out,repetitions):
 out.mkdir(parents=True,exist_ok=False);timings=[];tails=[];structures=[];mismatches=[];rng=random.Random(71337)
 conditions=[(N,n,x) for N in [9216,178432] for n in [16,32,64,128,256] for x in [0,max(1,round(n*.1)),n//2]]
 rng.shuffle(conditions)
 for N,n,x in conditions:
  target=exact.complete_interval(N,n,x,'0.025');other=conventional(N,n,x,.025)
  if target!=other:mismatches.append(dict(N=N,n=n,x=x,exact=target,conventional=other))
  structures.append(dict(N=N,n=n,x=x,denominator_bits=math.comb(N,n).bit_length(),low=target[0],high=target[1]))
  for rep in range(repetitions):
   methods=['integer_exact','configured_scipy'];rng.shuffle(methods)
   for method in methods:
    exact._complete.cache_clear();exact._tail_weight.cache_clear()
    fn=(lambda:exact.complete_interval(N,n,x,'0.025')) if method=='integer_exact' else (lambda:conventional(N,n,x,.025))
    start=time.perf_counter_ns();cpu=time.process_time_ns();got=fn();cpu=time.process_time_ns()-cpu;wall=time.perf_counter_ns()-start
    assert got==target
    warm_start=time.perf_counter_ns()
    for _ in range(30):fn()
    warm=(time.perf_counter_ns()-warm_start)/30
    # Separate memory run so tracing overhead does not contaminate latency.
    exact._complete.cache_clear();exact._tail_weight.cache_clear();tracemalloc.start();fn();_,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
    timings.append(dict(N=N,n=n,x=x,replicate=rep,method=method,cold_cpu_ms=cpu/1e6,cold_wall_ms=wall/1e6,warm_wall_ms=warm/1e6,python_peak_bytes=peak))
  denom=math.comb(N,n)
  for bound,K,upper in [('lower',target[0],True),('upper',target[1],False)]:
   for offset in [-1,0,1]:
    trial=K+offset
    if not 0<=trial<=N:continue
    weight=exact._tail_weight(N,trial,n,x,upper);true=Fraction(weight,denom)
    floating=float(hypergeom.sf(x-1,N,trial,n) if upper else hypergeom.cdf(x,N,trial,n))
    delta=abs(Fraction.from_float(floating)-true)
    tails.append(dict(N=N,n=n,x=x,bound=bound,K=trial,exact_float=float(true),scipy_float=floating,
      absolute_error=float(delta),distance_from_rejection=float(abs(true-Fraction(1,80))),
      exact_reject=int(true<=Fraction(1,80)),scipy_reject=int(floating<=.0125)))
 for name,rows in [('timings.csv',timings),('tails.csv',tails),('representation.csv',structures)]:save(out/name,rows)
 receipt=dict(repetitions=repetitions,conditions=len(conditions),methods='Integer exact versus configured SciPy hypergeom CDF/SF endpoint inversion',
  environment=dict(python=platform.python_version(),platform=platform.platform(),processor=platform.processor(),numpy=numpy.__version__,scipy=scipy.__version__),
  limitations=['Shared host; indicative costs, not a controlled cross-hardware performance contest','CPU time and wall time both recorded; other processes may affect wall time',
   'Memory is Python-traced allocation only, not process RSS or native-library memory','Exact warm calls use production memoization; conventional calls are intentionally uncached, so warm difference is cache behavior not algorithm superiority',
   'Thirty warm calls per timing row; method order and condition order deterministically shuffled'],
  endpoint_mismatches=mismatches,tail_decision_mismatches=sum(r['exact_reject']!=r['scipy_reject'] for r in tails),
  script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
  outputs={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in out.glob('*.csv')})
 (out/'receipt.json').write_text(json.dumps(receipt,indent=2),encoding='utf-8');print(json.dumps(dict(conditions=len(conditions),timing_rows=len(timings),mismatches=mismatches,tail_decision_mismatches=receipt['tail_decision_mismatches'])))
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--repetitions',type=int,default=5);a=p.parse_args();run(a.output,a.repetitions)

"""Fetch pinned public aggregate fixtures and reproduce their binomial limits.

No paper, manuscript, third-party PDK or circuit source is downloaded here.
This does not rerun the original fault simulations or reconstruct event order.
"""
from pathlib import Path
from datetime import datetime,timezone
from urllib.request import Request,urlopen
import hashlib,json
import scipy
from scipy.stats import beta

ROOT=Path(__file__).resolve().parent
source=json.loads((ROOT/'fiesta_sources.json').read_text())
base='https://raw.githubusercontent.com/ChairImpSec/PROLEAD/'+source['commit']+'/'
downloads=ROOT/'downloads'; downloads.mkdir(exist_ok=True)
receipts=[]

def fetch(path,expected):
    dest=downloads/path
    if dest.exists(): raw=dest.read_bytes()
    else:
        request=Request(base+path,headers={'User-Agent':'FaultEstimand-reproducibility-pilot/0.0.1'})
        with urlopen(request,timeout=45) as response: raw=response.read(1_000_001)
        if len(raw)>1_000_000: raise ValueError('Unexpectedly large fixture')
        if hashlib.sha256(raw).hexdigest()!=expected: raise ValueError('Upstream checksum mismatch before save')
        dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(raw)
    if hashlib.sha256(raw).hexdigest()!=expected: raise ValueError('Local fixture checksum mismatch')
    receipts.append({'url':base+path,'sha256':expected,'bytes':len(raw)})
    return raw

fetch(source['license_path'],source['license_sha256'])
cases=[]
for case in source['cases']:
    saved=json.loads(fetch(case['output_path'],case['output_sha256']))
    cfg=json.loads(fetch(case['config_path'],case['config_sha256']))
    n=int(cfg['simulation']['number_of_simulations']); k=int(saved['number_of_effective_faults'])
    alpha=1-float(cfg['fault_injection']['confidence_level'])
    calculated=[0.0 if k==0 else float(beta.ppf(alpha/2,k,n-k+1)),1.0 if k==n else float(beta.ppf(1-alpha/2,k+1,n-k))]
    reference=[float(saved['probability_faults_non_correctable'][v]) for v in ['p_l','p_u']]
    difference=max(abs(x-y) for x,y in zip(calculated,reference))
    cases.append({'upstream_output':case['output_path'],'n':n,'k':k,'calculated':calculated,'reference':reference,'max_abs_difference':difference,'pass':difference<=1e-10})
result={'utc':datetime.now(timezone.utc).isoformat(),'scipy':scipy.__version__,'source':source['repository'],
    'commit':source['commit'],'scope':'Historical aggregate reanalysis only; no new FI simulations; no individual outcomes/reveal order.',
    'all_match':all(c['pass'] for c in cases),'cases':cases,'downloads':receipts}
(ROOT/'fiesta_check_receipt.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
print(json.dumps({'cases':len(cases),'all_match':result['all_match'],'max_abs_difference':max(c['max_abs_difference'] for c in cases)}))
if not result['all_match']: raise SystemExit(1)

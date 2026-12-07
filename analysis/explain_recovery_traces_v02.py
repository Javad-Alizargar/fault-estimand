"""Expose both exact inference stages for the three saved explanatory traces."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import faultestimand.exact as exact


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def run(source,output):
    if output.exists():raise FileExistsError('Preserve the existing derivative')
    receipt=json.loads((source/'receipt.json').read_text(encoding='utf-8'))
    trace_file=source/'worked_traces.json'
    if sha(trace_file)!=receipt['outputs']['worked_traces.json']:raise AssertionError('Saved traces changed')
    if sha(Path(exact.__file__))!=receipt['engine_sha256']:raise AssertionError('Exact engine changed')
    traces=json.loads(trace_file.read_text(encoding='utf-8'));steps={}
    for name,row in traces.items():
        N,n,f,u,r,z,v=[int(row[k]) for k in ['N','n','initial_failures','initial_unknown','recovery_n','recovery_failures','recovery_unknown']]
        hidden=exact.partial_interval(u,r,z,v,'.025')
        compatible=(f+hidden[0],f+hidden[1])
        outer=(exact.complete_interval(N,n,compatible[0],'.025')[0],
               exact.complete_interval(N,n,compatible[1],'.025')[1])
        if list(outer)!=row['recovery95_limits']:raise AssertionError('Intermediate calculation differs')
        steps[name]=dict(N=N,n=n,f=f,u=u,r=r,z=z,v=v,
                         inner_population_failure_limits=list(hidden),
                         original_sample_failure_count_limits=list(compatible),
                         outer_population_failure_limits=list(outer),
                         method='Inner incomplete hypergeometric interval at error.025, then original-sample outer endpoints at error.025')
    result=dict(status='pass',completed_utc=datetime.now(timezone.utc).isoformat(),
                scope='Arithmetic exposition of three post hoc selected existing traces; no new observations',
                source_sha256=sha(Path(__file__)),engine_sha256=sha(Path(exact.__file__)),
                input_sha256=sha(trace_file),parent_receipt_sha256=sha(source/'receipt.json'),steps=steps)
    output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status='pass',steps=steps)))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();run(args.source,args.output)

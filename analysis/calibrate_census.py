"""Controlled missing-result replay over executed RTL censuses; not natural outages.

This exploratory feasibility grid was specified after census acquisition, before
running this script. The complete census supplies truth. The observer receives
only the resolved portion of a precommitted SRSWOR sample. Hidden outcomes are
recovered by replay here, not by claiming fresh simulator execution.
"""
import argparse
import csv
import gzip
import hashlib
import json
import random
import time
from pathlib import Path
from faultestimand.exact import complete_interval, partial_interval, recovery_interval


def read_census(path):
    with gzip.open(path,'rt',encoding='utf-8',newline='') as handle:
        rows = list(csv.DictReader(handle))
    # Column mappings are pinned to the bundled executed census schema.
    return rows


def run(census_dir, output, repetitions):
    output.mkdir(parents=True,exist_ok=False)
    start = time.perf_counter()
    cases, summaries, inputs = [],[],[]
    for circuit in ['priority8','aes_byte']:
        path = census_dir/f'{circuit}_events.csv.gz'
        rows = read_census(path)
        # Do not infer labels from rates or source-paper aggregates.
        outcomes = [int(row['failed']) for row in rows]
        if any(value not in (0,1) for value in outcomes):
            raise ValueError('Expected an actual binary output-difference census')
        N,K = len(rows),sum(outcomes)
        source_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        inputs.append(dict(circuit=circuit,path=path.name,sha256=source_hash,N=N,K=K))
        n = min(128,N)
        for replicate in range(repetitions):
            seed = 202612070000 + replicate
            selected = random.Random(seed).sample(range(N),n)
            complete_x = sum(outcomes[i] for i in selected)
            for mask in ['administrative_20pct','failure_enriched','site_block']:
                # Independently generated uniforms; failure_enriched is a
                # deliberately outcome-dependent stress mechanism, not an
                # empirical claim about runtime or missingness in these designs.
                rng = random.Random(seed+92821)
                unknown,known = [],[]
                for i in selected:
                    coin = rng.random()
                    hidden = (coin < .2 if mask == 'administrative_20pct' else
                              coin < (.8 if outcomes[i] else .1) if mask == 'failure_enriched' else
                              int(rows[i]['site_id']) % 3 == 0)
                    (unknown if hidden else known).append(i)
                f,u = sum(outcomes[i] for i in known),len(unknown)
                r = min(32,u)
                recovery = random.Random(seed+481516).sample(unknown,r)
                z = sum(outcomes[i] for i in recovery)
                methods = {
                    'complete_reference':complete_interval(N,n,complete_x,'0.025'),
                    'planned_completion':partial_interval(N,n,f,u,'0.025'),
                    'same_labels_completion':partial_interval(N,n,f+z,u-r,'0.025'),
                    'same_labels_completion95':partial_interval(N,n,f+z,u-r,'0.05'),
                    'randomized_recovery':recovery_interval(N,n,f,u,r,z,0,'0.025','0.025'),
                    'resolved_only_unsupported':complete_interval(N,n-u,f,'0.05')}
                for method,(low,high) in methods.items():
                    cases.append(dict(circuit=circuit,mask=mask,replicate=replicate,seed=seed,
                        N=N,K=K,n=n,known=n-u,unknown=u,known_failures=f,recovery_n=r,
                        recovery_failures=z,method=method,low=low,high=high,
                        covers=int(low<=K<=high),width=(high-low)/N,
                        nominal_error='0.05' if method in ['randomized_recovery','resolved_only_unsupported','same_labels_completion95'] else '0.025',
                        resolved_fraction=f/(n-u) if n-u else '',census_fraction=K/N))
        del rows,outcomes
    for circuit in ['priority8','aes_byte']:
        for mask in ['administrative_20pct','failure_enriched','site_block']:
            for method in ['complete_reference','planned_completion','same_labels_completion','same_labels_completion95','randomized_recovery','resolved_only_unsupported']:
                group=[r for r in cases if r['circuit']==circuit and r['mask']==mask and r['method']==method]
                summaries.append(dict(circuit=circuit,mask=mask,method=method,repetitions=len(group),
                    coverage=sum(r['covers'] for r in group)/len(group),
                    mean_width=sum(r['width'] for r in group)/len(group),
                    mean_unknown=sum(r['unknown'] for r in group)/len(group),
                    mean_recovery_n=sum(r['recovery_n'] for r in group)/len(group),
                    mean_resolved_fraction=sum(r['resolved_fraction'] for r in group)/len(group),
                    census_fraction=group[0]['census_fraction'],nominal_error=group[0]['nominal_error']))
    for name,data in [('cases.csv',cases),('summary.csv',summaries)]:
        with (output/name).open('w',newline='',encoding='utf-8') as handle:
            writer=csv.DictWriter(handle,fieldnames=list(data[0])); writer.writeheader();writer.writerows(data)
    receipt=dict(scope='Exploratory controlled replay from executed combinational logical-fault censuses',
        not_demonstrated=['natural missingness','physical radiation response','fresh execution of recovery events',
                         'human usability','confirmatory or exhaustive calibration'],
        repetitions=repetitions,planned_n=128,recovery_cap=32,inputs=inputs,
        total_error='0.05',initial_error='0.025',recovery_error='0.025',
        comparison='Resolved-only is an explicitly unsupported analysis policy, not an upstream-tool defect',
        methods='Integer-exact hypergeometric inversion; exact bounds, empirical Monte Carlo coverage frequency',
        randomization='Deterministic separate-seed PRNG replay; seeds recorded; hashes/seed replay do not establish outcome-independent sampling in a field campaign',
        elapsed_seconds=time.perf_counter()-start,
        script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        outputs={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in output.glob('*.csv')})
    (output/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(cases=len(cases),elapsed_seconds=receipt['elapsed_seconds'],output=str(output))))


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--census-dir',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--repetitions',type=int,default=200)
    args=parser.parse_args()
    if args.repetitions<1: parser.error('positive repetitions required')
    run(args.census_dir,args.output,args.repetitions)

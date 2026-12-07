"""Independent streaming reconciliation of expanded cases and published summaries."""
import argparse
from collections import defaultdict
from datetime import datetime,timezone
import csv
import gzip
import hashlib
import json
from pathlib import Path
from faultestimand.exact import partial_interval,recovery_interval


def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def run(folder):
    receipt=json.loads((folder/'receipt.json').read_text(encoding='utf-8'))
    if receipt['status']!='completed':raise AssertionError('Run is incomplete')
    for name,expected in receipt['outputs'].items():
        if digest(folder/name)!=expected:raise AssertionError('Changed artifact: '+name)
    fields=['circuit','N','K','n','mask','recovery_fraction','recovery_visibility','initial_error','recovery_error']
    methods=[('initial_completion975','initial975','.025'),('same_labels95','same95','.05'),
             ('randomized_recovery95','recovery95','.05'),('complete_sample95_reference','complete95','.05')]
    aggregate=defaultdict(lambda:dict(count=0,hits=0,lower_miss=0,upper_miss=0,width=0.,gain=0.))
    total=spotchecks=wider=narrower=equal=0
    with gzip.open(folder/'paired_cases.csv.gz','rt',encoding='utf-8',newline='') as handle:
        for row in csv.DictReader(handle):
            N,K,n,f,u,r,z,v=(int(row[k]) for k in ['N','K','n','initial_failures','initial_unknown','recovery_n','recovery_failures','recovery_unknown'])
            if not 0<=z<=z+v<=r<=u or f+u>n:raise AssertionError('Invalid counts')
            if int(row['remaining_unknown'])!=u-r+v:raise AssertionError('Wrong same-label denominator')
            same=(int(row['same95_low']),int(row['same95_high']));rec=(int(row['recovery95_low']),int(row['recovery95_high']))
            gain=((same[1]-same[0])-(rec[1]-rec[0]))/N
            if abs(gain-float(row['paired_width_gain']))>1e-12:raise AssertionError('Paired gain mismatch')
            wider+=int(gain<0);narrower+=int(gain>0);equal+=int(gain==0)
            if total%10000==0:
                assert same==partial_interval(N,n,f+z,u-r+v,'.05')
                assert rec==recovery_interval(N,n,f,u,r,z,v,initial_error='.025',recovery_error='.025')
                spotchecks+=1
            for name,prefix,error in methods:
                key=tuple(row[k] for k in fields)+(name,error)
                item=aggregate[key];lo=int(row[prefix+'_low']);hi=int(row[prefix+'_high'])
                item['count']+=1;item['hits']+=int(lo<=K<=hi)
                item['lower_miss']+=int(K<lo);item['upper_miss']+=int(K>hi)
                item['width']+=(hi-lo)/N;item['gain']+=gain
            total+=1
    checked=0
    with (folder/'main_summary.csv').open(encoding='utf-8',newline='') as handle:
        for row in csv.DictReader(handle):
            key=tuple(row[k] for k in fields)+(row['method'],row['nominal_error']);item=aggregate.pop(key)
            assert item['count']==int(row['repetitions'])==receipt['repetitions']
            assert item['lower_miss']==int(row['truth_below_lower_count'])
            assert item['upper_miss']==int(row['truth_above_upper_count'])
            for observed,expected in [(item['hits']/item['count'],float(row['coverage'])),
                                      (item['width']/item['count'],float(row['mean_width'])),
                                      (item['gain']/item['count'],float(row['mean_gain']))]:
                if abs(observed-expected)>1e-12:raise AssertionError('Summary mismatch')
            checked+=1
    assert not aggregate and total==receipt['paired_cases']
    result=dict(status='pass',completed_utc=datetime.now(timezone.utc).isoformat(),source_sha256=digest(Path(__file__)),
        main_receipt_sha256=digest(folder/'receipt.json'),cases_checked=total,summary_groups_checked=checked,
        production_spotchecks=spotchecks,absolute_summary_tolerance=1e-12,
        recovery_wider_scenarios=wider,recovery_narrower_scenarios=narrower,equal_width_scenarios=equal,
        interpretation='Counts of grid scenarios, not independent campaigns or probabilities for an external deployment',
        checks=['All original receipt artifact hashes','All case count identities and paired gains','Every main summary mean coverage and tail miss count',
                'All groups retain full repetition count; no outcome-dependent null filtering','Systematic direct production-engine spotchecks'],
        limitations=['This is a data/summary reconciliation, not an independent new proof of the inference theory',
                     'Pointwise Monte Carlo intervals and decision/precision summaries are not recomputed by this script'])
    destination=folder/'independent_summary_audit.json'
    with destination.open('x',encoding='utf-8') as handle:json.dump(result,handle,indent=2);handle.write('\n')
    print(json.dumps(result),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--folder',type=Path,default=Path('benchmarks/expanded_v02'))
    args=parser.parse_args();run(args.folder)

"""Post hoc exact decomposition of paired recovery widths from frozen replay.

W25 is completion over the same actually observed labels at initial alpha=.025;
W50 is the separate precommitted standalone95 completion at alpha=.05. Then
W50-Wrec = (W25-Wrec) - (W25-W50): information restriction minus reserved-error
width cost. This is explanatory reanalysis, not a new sampling experiment.
"""
import argparse
from collections import Counter,defaultdict
from datetime import datetime,timezone
import csv
from fractions import Fraction
import gzip
import hashlib
import json
import math
from pathlib import Path
import platform
import time

import faultestimand.exact as exact


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def load(path):return json.loads(path.read_text(encoding='utf-8'))
def save(path,value):path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')
def read_cases(path):
    with gzip.open(path,'rt',encoding='utf-8',newline='') as handle:
        yield from csv.DictReader(handle)
def write_csv(path,rows):
    if not rows:raise ValueError('No rows')
    with path.open('w',encoding='utf-8',newline='') as handle:
        writer=csv.DictWriter(handle,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)


def run(source,destination):
    if destination.exists():raise FileExistsError('Preserve prior output; use a new directory')
    destination.mkdir(parents=True)
    source_receipt=load(source/'receipt.json')
    for name in ['paired_cases.csv.gz','main_summary.csv']:
        if sha(source/name)!=source_receipt['outputs'][name]:raise AssertionError('Frozen input differs: '+name)
    if sha(Path(exact.__file__))!=source_receipt['engine_sha256']:raise AssertionError('Inference engine changed')
    protocol=dict(schema='faultestimand.width_decomposition.protocol.v02',frozen_utc=datetime.now(timezone.utc).isoformat(),
        status='Post hoc explanatory analysis of existing exploratory outputs; no new observations',
        formulas=dict(restriction_gain='W25-Wrec',budget_cost='W25-W50',net_gain='W50-Wrec=restriction_gain-budget_cost'),
        alpha_base='.025',alpha_standalone='.05',
        checks=['Integer endpoints match frozen same-label95 output','Restriction gain and budget cost nonnegative',
                'Exact integer additive identity on every case','All row and summary counts retain their original denominators'],
        worked_case_selection='First saved priority8 n128 complete-visibility row matching F+ half-recovery positive gain; R10 half-recovery negative gain; F+ r0,u>0 zero-information. Selection is explanatory and post hoc, not a random or optimized result.',
        inputs={name:sha(source/name) for name in ['paired_cases.csv.gz','main_summary.csv','receipt.json']},
        source_sha256=sha(Path(__file__)),engine_sha256=sha(Path(exact.__file__)))
    save(destination/'protocol.json',protocol)
    start=time.perf_counter();needed=defaultdict(set)
    for row in read_cases(source/'paired_cases.csv.gz'):
        N,n,f,u,r,z,v=map(int,[row[k] for k in ['N','n','initial_failures','initial_unknown','recovery_n','recovery_failures','recovery_unknown']])
        if not 0<=z<=z+v<=r<=u or not 0<=f<=f+u<=n<=N:raise AssertionError('Invalid frozen counts')
        needed[(N,n)].update([f+z,f+z+u-r+v])
    endpoints={};precompute=[]
    for (N,n),counts in sorted(needed.items()):
        t=time.perf_counter()
        for alpha in ['.025','.05']:
            for x in sorted(counts):endpoints[N,n,x,alpha]=exact.complete_interval(N,n,x,alpha)
        precompute.append(dict(N=N,n=n,unique_counts=len(counts),endpoint_pairs=2*len(counts),seconds=time.perf_counter()-t))
        exact._complete.cache_clear();exact._tail_weight.cache_clear()
        print(json.dumps(dict(stage='exact_precomputation',N=N,n=n,counts=len(counts))),flush=True)
    group_keys=['circuit','N','K','n','mask','recovery_fraction','recovery_visibility']
    groups=defaultdict(list);wins=defaultdict(Counter);traces={};r_flags=Counter();boundary_q=Counter()
    output_fields=['circuit','N','K','n','replicate','sample_seed','mask','recovery_fraction','recovery_visibility',
                   'initial_failures','initial_unknown','recovery_n','recovery_failures','recovery_unknown',
                   'observed_failures_after_recovery','remaining_unknown','actual_recovery_class','r_equals_zero','r_equals_u',
                   'same975_low','same975_high','same95_low','same95_high','recovery95_low','recovery95_high',
                   'same975_width_total','same95_width_total','recovery95_width_total',
                   'restriction_gain_total','budget_cost_total','net_gain_total',
                   'restriction_gain_fraction','budget_cost_fraction','net_gain_fraction','outcome']
    total=0
    with gzip.open(destination/'cases.csv.gz','wt',encoding='utf-8',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=output_fields);writer.writeheader()
        for row in read_cases(source/'paired_cases.csv.gz'):
            N,n,f,u,r,z,v=map(int,[row[k] for k in ['N','n','initial_failures','initial_unknown','recovery_n','recovery_failures','recovery_unknown']])
            observed=f+z;unknown=u-r+v
            same25=(endpoints[N,n,observed,'.025'][0],endpoints[N,n,observed+unknown,'.025'][1])
            same50=(endpoints[N,n,observed,'.05'][0],endpoints[N,n,observed+unknown,'.05'][1])
            recovered=(int(row['recovery95_low']),int(row['recovery95_high']))
            if same50!=(int(row['same95_low']),int(row['same95_high'])):raise AssertionError('Same95 endpoint differs')
            if not same25[0]<=same50[0]<=same50[1]<=same25[1]:raise AssertionError('Reserved error cost nesting')
            if not same25[0]<=recovered[0]<=recovered[1]<=same25[1]:raise AssertionError('Recovery restriction nesting')
            W25=same25[1]-same25[0];W50=same50[1]-same50[0];Wr=recovered[1]-recovered[0]
            gain=W25-Wr;cost=W25-W50;net=W50-Wr
            if gain<0 or cost<0 or net!=gain-cost:raise AssertionError('Exact additive identity failed')
            if (r==0 or r==u) and gain!=0:raise AssertionError('Boundary design should have zero recovery restriction gain')
            if abs(net/N-float(row['paired_width_gain']))>1e-12:raise AssertionError('Frozen paired gain differs')
            category=('no_initial_unknown' if u==0 else 'no_recovery' if r==0 else 'full_recovery' if r==u else 'partial_recovery')
            outcome='win' if net>0 else 'loss' if net<0 else 'tie'
            data={k:row[k] for k in output_fields if k in row}
            data.update(observed_failures_after_recovery=observed,remaining_unknown=unknown,actual_recovery_class=category,
                r_equals_zero=int(r==0),r_equals_u=int(r==u),same975_low=same25[0],same975_high=same25[1],
                same975_width_total=W25,same95_width_total=W50,recovery95_width_total=Wr,
                restriction_gain_total=gain,budget_cost_total=cost,net_gain_total=net,
                restriction_gain_fraction=gain/N,budget_cost_fraction=cost/N,net_gain_fraction=net/N,outcome=outcome)
            writer.writerow(data);total+=1
            groups[tuple(row[k] for k in group_keys)].append((gain/N,cost/N,net/N,W25/N,W50/N,Wr/N,outcome))
            for scope,key in [('whole_grid','all'),('circuit',row['circuit']),('actual_recovery_class',category),
                              ('planned_fraction',row['recovery_fraction']),('circuit_and_actual_class',row['circuit']+'|'+category),
                              ('class_and_visibility',category+'|'+row['recovery_visibility'])]:
                wins[(scope,key)][outcome]+=1
            if r==0:r_flags['r_equals_zero']+=1
            if r==u:r_flags['r_equals_u']+=1
            if r==0==u:r_flags['overlap_u_r_zero']+=1
            if Fraction(row['recovery_fraction']) in [0,1]:boundary_q[outcome]+=1
            label=None
            if row['circuit']=='priority8' and n==128 and row['recovery_visibility']=='complete':
                if row['mask']=='failure_enriched' and Fraction(row['recovery_fraction'])==Fraction(1,2) and net>0:label='information_gain_exceeds_budget_cost'
                elif row['mask']=='random10' and Fraction(row['recovery_fraction'])==Fraction(1,2) and net<0:label='budget_cost_exceeds_information_gain'
                elif row['mask']=='failure_enriched' and r==0 and u>0:label='zero_recovery_information'
            if label and label not in traces:
                traces[label]=dict(data,initial_passes=n-f-u,recovery_observed_passes=r-z-v,
                    same975_limits=list(same25),same95_limits=list(same50),recovery95_limits=list(recovered),
                    arithmetic=f'{W50}-{Wr}=({W25}-{Wr})-({W25}-{W50})={net}',
                    selection='First saved row matching the explicitly post hoc worked-case filter; not a representative population estimate')
    if len(traces)!=3:raise AssertionError('Missing worked trace')
    summaries=[]
    for key,values in sorted(groups.items()):
        out=dict(zip(group_keys,key));R=len(values)
        out.update(repetitions=R)
        for column,index in [('restriction_gain',0),('budget_cost',1),('net_gain',2),('same975_width',3),('same95_width',4),('recovery95_width',5)]:
            vals=[x[index] for x in values];mean=math.fsum(vals)/R
            se=math.sqrt(math.fsum((x-mean)**2 for x in vals)/(R*(R-1))) if R>1 else None
            out['mean_'+column]=mean;out[column+'_mc_se']=se
        for outcome in ['win','tie','loss']:out[outcome+'_count']=sum(x[6]==outcome for x in values)
        out['denominator_note']='500 original plans within this case family; other family rows reuse plans'
        if R!=500:raise AssertionError('Expected 500 original plans in each family')
        summaries.append(out)
    write_csv(destination/'summary.csv',summaries)
    win_rows=[]
    for (scope,key),counts in sorted(wins.items()):
        count=sum(counts.values())
        win_rows.append(dict(scope=scope,stratum=key,scenario_rows=count,win_count=counts['win'],tie_count=counts['tie'],loss_count=counts['loss'],
                             win_fraction=counts['win']/count,tie_fraction=counts['tie']/count,loss_fraction=counts['loss']/count,
                             interpretation='Grid scenario proportions, not independent campaigns or external deployment probabilities'))
    write_csv(destination/'win_tie_loss.csv',win_rows)
    save(destination/'worked_traces.json',traces)
    with (source/'main_summary.csv').open(encoding='utf-8',newline='') as handle:main=list(csv.DictReader(handle))
    minimum=min(float(x['coverage']) for x in main)
    minimum_rows=[x for x in main if float(x['coverage'])==minimum]
    write_csv(destination/'minimum_coverage_cells.csv',minimum_rows)
    minimum_unique=[]
    seen=set()
    for row in minimum_rows:
        key=(row['circuit'],row['n'],row['method'],row['nominal_error'])
        if key in seen:continue
        seen.add(key)
        minimum_unique.append(dict(circuit=row['circuit'],n=int(row['n']),method=row['method'],
            nominal_error=row['nominal_error'],nominal_coverage=1-float(row['nominal_error']),
            covered=round(float(row['coverage'])*int(row['repetitions'])),replicates=int(row['repetitions']),coverage=float(row['coverage']),
            coverage_mc_low=float(row['coverage_mc_low']),coverage_mc_high=float(row['coverage_mc_high']),
            undercoverage_p_one_sided=float(row['undercoverage_p_one_sided']),
            familywise_gate_failed=int(row['undercoverage_familywise_gate_failed'])))
    result=dict(schema='faultestimand.width_decomposition.receipt.v02',status='pass',completed_utc=datetime.now(timezone.utc).isoformat(),
        scope='Post hoc explanatory reanalysis of frozen exploratory simulation; no new observations or new theorem',
        environment=dict(python=platform.python_version(),platform=platform.platform(),dependencies='Python standard library and installed FaultEstimand only'),
        source_sha256=sha(Path(__file__)),engine_sha256=sha(Path(exact.__file__)),protocol_sha256=sha(destination/'protocol.json'),
        inputs=protocol['inputs'],case_rows=total,summary_groups=len(summaries),exact_identity_checks=total,
        same95_endpoint_comparisons=total,negative_restriction_or_budget_cost=0,precomputation=precompute,
        whole_grid=dict(wins[('whole_grid','all')]),actual_boundary_flags=dict(r_flags),
        planned_q0_or_q1=dict(scenario_rows=sum(boundary_q.values()),**boundary_q),
        minimum_main_coverage=minimum,minimum_main_cells=len(minimum_rows),minimum_unique_method_cells=minimum_unique,
        elapsed_seconds=time.perf_counter()-start,
        limitations=['Method and parameter choices remain separate precommitted procedures; never select a favorable interval after outcomes.',
                     'W25 is an explanatory common-base calculation, not an extra95% competitor.',
                     'Scenario rows reuse original plans across masks/budgets/visibility; aggregated win fractions are descriptive grid composition.',
                     'Cases with r=0 or r=u can overlap at u=r=0; disjoint classes and separate flags prevent silent double counting.',
                     'At r=0 or r=u, including unresolved recovery outputs, the restriction gain is zero: the common-base recovery interval equals same-label97.5 completion. The reserved-error cost still applies.',
                     'Worked cases are selected post hoc for explanation; they are not representative effect-size estimates.',
                     'The .938 empirical minimum is not an assertion of true undercoverage or a guarantee from a nonsignificant screen.'])
    if total!=316000 or wins[('whole_grid','all')]!=Counter(win=97435,loss=218379,tie=186):raise AssertionError('Frozen global counts differ')
    result['outputs']={p.name:sha(p) for p in destination.iterdir() if p.is_file() and p.name!='receipt.json'}
    save(destination/'receipt.json',result)
    print(json.dumps(dict(status='pass',cases=total,groups=len(groups),whole_grid=result['whole_grid'],
                          actual_flags=result['actual_boundary_flags'],planned_boundary=result['planned_q0_or_q1'],
                          minimum_unique=minimum_unique,elapsed=result['elapsed_seconds'])),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();run(args.source,args.output)

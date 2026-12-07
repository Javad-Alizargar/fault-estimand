"""Whole initial-plus-recovery trajectory replay under one frozen .05 budget.

Alternative reveal orders share campaigns and are not independent replicates.
This is controlled exposure of existing census labels, not fresh execution.
"""
import argparse
from collections import defaultdict
from datetime import datetime,timezone
import csv
import gzip
import json
from pathlib import Path
import random
import statistics
import time

import expanded_simulation as main


def run(cases,census_dir,output):
    output.mkdir(parents=True,exist_ok=False)
    frozen=dict(schema='faultestimand.joint_paths.exploratory.v02',created_utc=datetime.now(timezone.utc).isoformat(),
        scope='Exploratory controlled initial-plus-recovery label replay; circuits and prior outcomes already known',
        original_cases_sha256=main.sha(cases),main_protocol_sha256=main.sha(cases.parent/'protocol.json'),
        n=128,masks=['random30','failure_enriched','site_stratum'],recovery_fraction='1/2',recovery_visibility='complete',
        reveal_orders=['selection_order','failures_first','passes_first'],initial_error='.025',recovery_error='.025',
        whole_trajectory_error='.05',precision_targets=list(main.WIDTH_TARGETS),
        monte_carlo_unit='One original selected campaign and its fixed recovery set; alternative orders are paired, not independent samples',
        reporting_rule='Every initial and recovery reveal is inspected; one all-look coverage indicator per campaign/order',
        qualification='Precision width only; no hardware acceptance or conditional coverage guarantee',
        source_sha256=main.sha(__file__),helper_sha256=main.sha(main.__file__),engine_sha256=main.sha(main.exact.__file__))
    (output/'protocol.json').write_text(json.dumps(frozen,indent=2)+'\n',encoding='utf-8')
    start=time.perf_counter();protocol_hash=main.sha(output/'protocol.json')
    outcomes={};sites={};totals={}
    for circuit in ['priority8','aes_byte']:
        outcomes[circuit],sites[circuit]=main.load_census(census_dir/f'{circuit}_events.csv.gz')
        totals[circuit]=(len(outcomes[circuit]),sum(outcomes[circuit]))
        main.prepare_tables(totals[circuit][0],[128],['.025'])
    path_rows=[];detail_fields=['circuit','mask','replicate','order','phase','phase_revealed','labels_exposed','low','high','width','covers']
    checked_snapshots=0;selected_cases=0
    with gzip.open(output/'joint_path_details.csv.gz','wt',encoding='utf-8',newline='') as details, gzip.open(cases,'rt',encoding='utf-8',newline='') as source:
        detail_writer=csv.DictWriter(details,fieldnames=detail_fields);detail_writer.writeheader()
        for row in csv.DictReader(source):
            if int(row['n'])!=128 or row['mask'] not in frozen['masks'] or row['recovery_fraction']!='1/2' or row['recovery_visibility']!='complete':
                continue
            selected_cases+=1
            circuit=row['circuit'];labels=outcomes[circuit];site=sites[circuit];N,K=totals[circuit];n=128;rep=int(row['replicate']);mask=row['mask']
            selected=random.Random(int(row['sample_seed'])).sample(range(N),n)
            rng=random.Random(main.seeded('expanded_v02','initial_mask',circuit,n,rep,mask))
            hidden=[i for i in selected if main.hide_initial(mask,labels[i],site[i],rng.random())]
            missing=set(hidden);known=[i for i in selected if i not in missing]
            f=sum(labels[i] for i in known);u=len(hidden);r=main.ceil_fraction(u,'1/2')
            rec_ids=random.Random(int(row['recovery_seed'])).sample(hidden,u)[:r]
            assert (f,u,r,sum(labels[i] for i in rec_ids))==tuple(int(row[k]) for k in ['initial_failures','initial_unknown','recovery_n','recovery_failures'])
            for order in frozen['reveal_orders']:
                def ordered(ids):
                    if order=='selection_order':return ids
                    return sorted(ids,key=lambda i:((-labels[i] if order=='failures_first' else labels[i]),i))
                initial_order=ordered(known);recovery_order=ordered(rec_ids)
                all_cover=True;first={q:None for q in main.WIDTH_TARGETS};first_phase={q:'' for q in main.WIDTH_TARGETS};previous=(0,N)
                final=None;exposed=0
                for phase,sequence in [('initial',initial_order),('recovery',recovery_order)]:
                    positives=0
                    for t in range(len(sequence)+1):
                        if t:positives+=labels[sequence[t-1]]
                        if phase=='initial':
                            bounds=main.completion(N,n,positives,n-t,'.025');exposed=t
                        else:
                            bounds=main.recovery(N,n,f,u,r,positives,r-t);exposed=len(known)+t
                        if not previous[0]<=bounds[0]<=bounds[1]<=previous[1]:
                            raise AssertionError('Whole two-stage path failed nesting')
                        previous=bounds;cover=bounds[0]<=K<=bounds[1];all_cover &= cover;checked_snapshots+=1
                        for q in main.WIDTH_TARGETS:
                            if first[q] is None and main.enough_precision(bounds,N,q):first[q]=exposed;first_phase[q]=phase
                        if rep<3:
                            detail_writer.writerow(dict(circuit=circuit,mask=mask,replicate=rep,order=order,phase=phase,phase_revealed=t,
                                labels_exposed=exposed,low=bounds[0],high=bounds[1],width=(bounds[1]-bounds[0])/N,covers=int(cover)))
                        final=bounds
                assert final==(int(row['recovery95_low']),int(row['recovery95_high']))
                assert all_cover == (final[0]<=K<=final[1])
                result=dict(circuit=circuit,N=N,K=K,n=n,mask=mask,replicate=rep,order=order,initial_known=len(known),initial_unknown=u,
                            recovery_n=r,all_looks_cover=int(all_cover),final_low=final[0],final_high=final[1],
                            truth_below_lower=int(K<final[0]),truth_above_upper=int(K>final[1]),nominal_error='.05')
                for q in main.WIDTH_TARGETS:
                    result['first_width_'+q]='' if first[q] is None else first[q]
                    result['first_width_'+q+'_phase']=first_phase[q]
                path_rows.append(result)
    with gzip.open(output/'joint_paths.csv.gz','wt',encoding='utf-8',newline='') as handle:
        writer=csv.DictWriter(handle,fieldnames=list(path_rows[0]));writer.writeheader();writer.writerows(path_rows)
    grouped=defaultdict(list)
    for row in path_rows:grouped[(row['circuit'],row['mask'],row['order'])].append(row)
    summary=[]
    for (circuit,mask,order),group in grouped.items():
        R=len(group);hits=sum(row['all_looks_cover'] for row in group);lo,hi=main.cp_interval(hits,R)
        record=dict(circuit=circuit,n=128,mask=mask,order=order,repetitions=R,all_look_coverage=hits/R,
                    coverage_mc_low=lo,coverage_mc_high=hi,nominal_error='.05',
                    truth_below_lower_rate=sum(row['truth_below_lower'] for row in group)/R,
                    truth_above_upper_rate=sum(row['truth_above_upper'] for row in group)/R)
        for q in main.WIDTH_TARGETS:
            values=[row['first_width_'+q] for row in group if row['first_width_'+q]!='']
            record['width_'+q+'_attainment']=len(values)/R
            record['width_'+q+'_labels_mean_among_attainers']=statistics.mean(values) if values else ''
            record['width_'+q+'_initial_phase_rate']=sum(row['first_width_'+q+'_phase']=='initial' for row in group)/R
            record['width_'+q+'_recovery_phase_rate']=sum(row['first_width_'+q+'_phase']=='recovery' for row in group)/R
        summary.append(record)
    main.write_csv(output/'joint_path_summary.csv',summary)
    assert main.sha(output/'protocol.json')==protocol_hash
    receipt=dict(status='completed',completed_utc=datetime.now(timezone.utc).isoformat(),protocol_sha256=protocol_hash,
        source_sha256=main.sha(__file__),helper_sha256=main.sha(main.__file__),selected_campaign_cases=selected_cases,
        paired_order_paths=len(path_rows),snapshots_checked=checked_snapshots,summary_groups=len(summary),
        containment_or_nesting_failures=0,elapsed_seconds=time.perf_counter()-start,
        outputs={p.name:main.sha(p) for p in sorted(output.iterdir()) if p.is_file()},
        limitations=['Alternative orders share original campaigns; do not pool them as independent replications',
            'All-look coverage equals final coverage for these nested paths; this is an implementation check, not an extra independent empirical discovery',
            'First precision qualification is not circuit acceptance or improved human decision quality',
            'Census-label replay; not real runtime or new recovery execution'])
    (output/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(receipt),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cases',type=Path,default=Path('benchmarks/expanded_v02/paired_cases.csv.gz'))
    parser.add_argument('--census-dir',type=Path,default=Path('pilot/results'))
    parser.add_argument('--output',type=Path,default=Path('benchmarks/expanded_v02/joint_paths'))
    args=parser.parse_args();run(args.cases,args.census_dir,args.output)

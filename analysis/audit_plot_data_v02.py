"""Cross-check plotted numerical identities without changing frozen artifacts."""
import argparse
from collections import defaultdict
from datetime import datetime,timezone
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def rows(path):
    opener=gzip.open if path.suffix=='.gz' else Path.open
    if path.suffix=='.gz':
        with opener(path,'rt',encoding='utf-8',newline='') as handle:return list(csv.DictReader(handle))
    with path.open(encoding='utf-8',newline='') as handle:return list(csv.DictReader(handle))


def check_receipt(folder):
    receipt=json.loads((folder/'receipt.json').read_text(encoding='utf-8'))
    for name,expected in receipt['outputs'].items():
        if sha(folder/name)!=expected:raise AssertionError('Changed frozen output '+str(folder/name))


def run(base,destination,tolerance=1e-12):
    if destination.exists():raise FileExistsError('Use a fresh audit output')
    for folder in ['census_v02','runtime_v02','expanded_v02']:
        check_receipt(base/folder)
    census=base/'census_v02';sites=rows(census/'site_metrics.csv');stimuli=rows(census/'stimulus_metrics.csv')
    primitives=rows(census/'primitive_metrics.csv');hamming=rows(census/'hamming_distribution.csv');overview=rows(census/'census_overview.csv')
    identities=[]
    for circuit in ['priority8','aes_byte']:
        s=[x for x in sites if x['circuit']==circuit];v=[x for x in stimuli if x['circuit']==circuit]
        t=[x for x in primitives if x['circuit']==circuit];h=[x for x in hamming if x['circuit']==circuit]
        overall=next(x for x in overview if x['circuit']==circuit);S=len(s);N=int(overall['events']);K=int(overall['failures'])
        assert N==S*256 and sorted(int(x['site_id']) for x in s)==list(range(S))
        assert sorted(int(x['stimulus']) for x in v)==list(range(256))
        assert all(int(x['stimuli'])==256 for x in s) and all(int(x['sites'])==S for x in v)
        assert sum(int(x['count']) for x in h)==N
        by_depth=defaultdict(list)
        for x in s:by_depth[int(x['logic_depth'])].append(float(x['fraction']))
        values=dict(census_fraction=K/N,
            mean_site_fraction=math.fsum(float(x['fraction']) for x in s)/S,
            mean_stimulus_fraction=math.fsum(float(x['fraction']) for x in v)/256,
            site_weighted_primitive_fraction=math.fsum(float(x['fraction'])*int(x['sites']) for x in t)/S,
            event_weighted_primitive_fraction=math.fsum(float(x['fraction'])*int(x['events']) for x in t)/N,
            one_minus_zero_hamming=1-next(int(x['count']) for x in h if int(x['distance'])==0)/N,
            site_weighted_depth_means=math.fsum((math.fsum(group)/len(group))*len(group) for group in by_depth.values())/S)
        maximum=max(abs(x-values['census_fraction']) for x in values.values())
        if maximum>tolerance:raise AssertionError((circuit,values))
        mean_distance=math.fsum(int(x['distance'])*int(x['count']) for x in h)/N
        assert abs(mean_distance-float(overall['mean_changed_output_bits']))<=tolerance
        identities.append(dict(circuit=circuit,values=values,max_absolute_discrepancy=maximum,
                               mean_hamming_distance_over_all_events=mean_distance,pass_all=True))

    # Complete-control rows retain the complete .025 base limits for each plan.
    complete={};raw_case_count=0
    with gzip.open(base/'expanded_v02'/'paired_cases.csv.gz','rt',encoding='utf-8',newline='') as handle:
        for row in csv.DictReader(handle):
            raw_case_count+=1
            if row['mask']=='complete_control':
                key=(row['circuit'],int(row['n']),int(row['replicate']))
                assert key not in complete
                lo,hi,K=(int(row[k]) for k in ['initial975_low','initial975_high','K'])
                complete[key]=(lo,hi,int(lo<=K<=hi))
    original_paths=rows(base/'expanded_v02'/'reveal_paths.csv.gz')
    for row in original_paths:
        key=(row['circuit'],int(row['n']),int(row['replicate']))
        assert int(row['all_times_cover'])==complete[key][2]
    final_detail_checks=0
    for row in rows(base/'expanded_v02'/'reveal_path_details.csv.gz'):
        if int(row['revealed'])==int(row['n']):
            key=(row['circuit'],int(row['n']),int(row['replicate']))
            assert (int(row['low']),int(row['high']))==complete[key][:2]
            final_detail_checks+=1
    joint_paths=rows(base/'expanded_v02'/'joint_paths'/'joint_paths.csv.gz')
    for row in joint_paths:
        K=int(row['K']);assert int(row['all_looks_cover'])==int(int(row['final_low'])<=K<=int(row['final_high']))

    timings=rows(base/'runtime_v02'/'timings.csv');tailrows=rows(base/'runtime_v02'/'tails.csv')
    wall={column:dict(minimum=min(float(r[column]) for r in timings),nonpositive=sum(float(r[column])<=0 for r in timings))
          for column in ['cold_wall_ms','warm_wall_ms']}
    assert all(value['nonpositive']==0 for value in wall.values())
    assert all(float(r['python_peak_bytes'])>0 for r in timings)
    tail_counts=[]
    for N in sorted({int(r['N']) for r in tailrows}):
        group=[r for r in tailrows if int(r['N'])==N]
        positive=sum(float(r['absolute_error'])>0 for r in group);zero=sum(float(r['absolute_error'])==0 for r in group)
        assert positive+zero==len(group) and positive>0
        disagreements=sum(r['exact_reject']!=r['scipy_reject'] for r in group)
        assert disagreements==0
        tail_counts.append(dict(N=N,total=len(group),positive_errors=positive,exact_zero_errors=zero,
            maximum_absolute_error=max(float(r['absolute_error']) for r in group),tail_decision_mismatches=disagreements))
    inputs=[base/'census_v02'/'receipt.json',base/'runtime_v02'/'receipt.json',base/'expanded_v02'/'receipt.json',
            base/'expanded_v02'/'joint_paths'/'receipt.json']
    report=dict(status='pass',completed_utc=datetime.now(timezone.utc).isoformat(),source_sha256=sha(Path(__file__)),
        absolute_numeric_tolerance=tolerance,census_identities=identities,
        raw_paired_cases_scanned=raw_case_count,original_complete_plans=len(complete),original_all_look_flags_checked=len(original_paths),
        original_final_detail_limits_checked=final_detail_checks,joint_all_look_flags_checked=len(joint_paths),
        timing_rows=len(timings),log_axis_walltime_checks=wall,
        zero_cpu_time_rows=sum(float(r['cold_cpu_ms'])==0 for r in timings),cpu_zeros_retained=True,tail_error_counts=tail_counts,
        input_receipts={str(p.relative_to(base)):sha(p) for p in inputs},
        notes=['No inferential or descriptive source file was changed',
               'Depth means are weighted by sites before comparing to the global site mean',
               'Hamming distance is averaged over all events, including unchanged outputs',
               'Nested-path all-look equality is an identity check, not independent extra coverage evidence',
               'CPU quantization zeros are retained; plotted logarithmic walltime quantities were all positive',
               'Plot timing bands pool tested count values and repetitions; they are not confidence intervals'])
    with destination.open('x',encoding='utf-8') as handle:json.dump(report,handle,indent=2);handle.write('\n')
    print(json.dumps(report),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--base',type=Path,default=Path('benchmarks'))
    parser.add_argument('--output',type=Path,default=Path('benchmarks/plot_audit_v02.json'))
    args=parser.parse_args();run(args.base,args.output)

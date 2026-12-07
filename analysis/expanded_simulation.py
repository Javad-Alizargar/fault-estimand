"""Exploratory exact-inference replay over two executed logical-fault censuses.

The frozen protocol is prospective to this run, not confirmatory: circuits,
census outcomes, and earlier pilots were already inspected. No new irradiation,
natural outage, temporal-circuit, or human-use evidence is generated here.
"""
from __future__ import annotations
import argparse
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from fractions import Fraction
from functools import lru_cache
import csv
import gzip
import hashlib
import importlib.metadata
import json
import math
from pathlib import Path
import random
import statistics
import sys
import time

from scipy.stats import beta, binom
import faultestimand.exact as exact

MASKS = ('random10','random30','random50','failure_enriched','pass_enriched','site_stratum','complete_control')
RECOVERY_FRACTIONS = ('0','1/4','1/2','1')
RECOVERY_MASKS = ('complete','random25','random50','failure_enriched')
THRESHOLDS = ('1/20','1/10','1/5','1/2','4/5')
WIDTH_TARGETS = ('1/10','1/5','3/10')
SPLITS = ('0.005','0.01','0.025','0.04','0.045')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def seeded(*parts):
    return int.from_bytes(hashlib.sha256(json.dumps(parts,separators=(',',':')).encode()).digest()[:8],'big')


def ceil_fraction(count, fraction):
    q=Fraction(fraction)
    return (count*q.numerator+q.denominator-1)//q.denominator


@lru_cache(maxsize=None)
def interval(N,n,x,error):
    # The only production interval engine is integer-exact; this cache stores
    # small endpoint pairs, not large combinatorial intermediate integers.
    return exact.complete_interval(int(N),int(n),int(x),error)


def completion(N,n,f,u,error):
    if not 0 <= f <= f+u <= n <= N:
        raise ValueError('Invalid compatible-completion counts')
    return interval(N,n,f,error)[0],interval(N,n,f+u,error)[1]


def recovery(N,n,f,u,r,z,v,first='0.025',second='0.025'):
    if not 0 <= z <= z+v <= r <= u or f+u > n:
        raise ValueError('Invalid fixed recovery counts')
    if not u:
        return interval(N,n,f,first)
    lo,hi=completion(u,r,z,v,second)
    return interval(N,n,f+lo,first)[0],interval(N,n,f+hi,first)[1]


def decision(limits,N,threshold):
    threshold=Fraction(threshold)
    lo,hi=limits
    if hi*threshold.denominator <= N*threshold.numerator:
        return 'below'
    if lo*threshold.denominator > N*threshold.numerator:
        return 'above'
    return 'unresolved'


def wrong_decision(value,K,N,threshold):
    threshold=Fraction(threshold)
    true_below=K*threshold.denominator <= N*threshold.numerator
    return int((value=='below' and not true_below) or (value=='above' and true_below))


def enough_precision(limits,N,target):
    q=Fraction(target)
    return (limits[1]-limits[0])*q.denominator <= N*q.numerator


def load_census(path):
    outcomes=[]; sites=[]; pairs=set()
    with gzip.open(path,'rt',encoding='utf-8',newline='') as handle:
        for row in csv.DictReader(handle):
            y=int(row['failed']); site=int(row['site_id']); stimulus=int(row['stimulus'])
            if y not in (0,1) or y != int(int(row['golden_output']) != int(row['faulted_output'])):
                raise ValueError('Census endpoint does not match output difference')
            key=(site,stimulus)
            if key in pairs:
                raise ValueError('Duplicate census scenario')
            pairs.add(key); outcomes.append(y); sites.append(site)
    if not outcomes:
        raise ValueError('Empty census')
    return outcomes,sites


def hide_initial(mask,y,site,coin):
    if mask.startswith('random'):
        return coin < int(mask[6:])/100
    if mask=='failure_enriched':
        return coin < (.8 if y else .1)
    if mask=='pass_enriched':
        return coin < (.1 if y else .8)
    if mask=='site_stratum':
        return site % 3 == 0
    if mask=='complete_control':
        return False
    raise ValueError(mask)


def hide_recovery(mask,y,coin):
    if mask=='complete':
        return False
    if mask.startswith('random'):
        return coin < int(mask[6:])/100
    if mask=='failure_enriched':
        return coin < (.7 if y else .1)
    raise ValueError(mask)


def cp_interval(successes,total):
    """Pointwise Monte Carlo interval; distinct from the fault estimand CI."""
    return (0. if successes==0 else float(beta.ppf(.025,successes,total-successes+1)),
            1. if successes==total else float(beta.ppf(.975,successes+1,total-successes)))


@dataclass
class Moments:
    count: int=0
    total: float=0.
    square: float=0.
    def add(self,value):
        self.count+=1; self.total+=value; self.square+=value*value
    def result(self):
        mean=self.total/self.count
        variance=max(0.,(self.square-self.total*self.total/self.count)/(self.count-1)) if self.count>1 else 0.
        return mean,math.sqrt(variance/self.count)


class Summary:
    def __init__(self):
        self.rows={}
    def add(self,context,method,limits,nominal_error,unknown,recovery_n,recovery_v,gain,bias):
        key=tuple(context.items())+(('method',method),('nominal_error',nominal_error))
        if key not in self.rows:
            self.rows[key]=dict(n=0,covers=0,truth_below_lower=0,truth_above_upper=0,width=Moments(),gain=Moments(),unknown=Moments(),
                               recovery_n=Moments(),recovery_v=Moments(),bias=Moments(),null_u=0,
                               decisions={q:dict(below=0,above=0,unresolved=0,wrong=0) for q in THRESHOLDS},
                               precision={q:dict(attained=0,miss_at_attained=0) for q in WIDTH_TARGETS})
        s=self.rows[key]; N=context['N']; K=context['K']
        cover=int(limits[0]<=K<=limits[1]); s['n']+=1;s['covers']+=cover
        s['truth_below_lower']+=int(K<limits[0]);s['truth_above_upper']+=int(K>limits[1])
        for name,value in [('width',(limits[1]-limits[0])/N),('gain',gain),('unknown',unknown),
                           ('recovery_n',recovery_n),('recovery_v',recovery_v)]:
            s[name].add(value)
        if bias is not None: s['bias'].add(bias)
        s['null_u']+=int(unknown==0)
        for q in THRESHOLDS:
            state=decision(limits,N,q);s['decisions'][q][state]+=1
            s['decisions'][q]['wrong']+=wrong_decision(state,K,N,q)
        for q in WIDTH_TARGETS:
            attained=int(enough_precision(limits,N,q));s['precision'][q]['attained']+=attained
            s['precision'][q]['miss_at_attained']+=attained*(1-cover)
    def export(self,output,prefix):
        rows=[];decisions=[];precision=[];checks=len(self.rows)
        for key,s in self.rows.items():
            context=dict(key);n=s['n'];low,high=cp_interval(s['covers'],n)
            row=dict(context,repetitions=n,coverage=s['covers']/n,coverage_mc_low=low,coverage_mc_high=high,
                     coverage_mc_method='pointwise Clopper-Pearson 95%; SciPy numerical beta quantiles',null_initial_unknown_rate=s['null_u']/n)
            for tail in ['truth_below_lower','truth_above_upper']:
                tail_low,tail_high=cp_interval(s[tail],n)
                row[tail+'_count']=s[tail];row[tail+'_rate']=s[tail]/n
                row[tail+'_mc_low']=tail_low;row[tail+'_mc_high']=tail_high
            for name in ['width','gain','unknown','recovery_n','recovery_v']:
                mean,se=s[name].result();row['mean_'+name]=mean;row[name+'_mc_se']=se
            if s['bias'].count:
                row['resolved_only_bias'],row['resolved_only_bias_mc_se']=s['bias'].result()
            else:
                row['resolved_only_bias']=row['resolved_only_bias_mc_se']=''
            row['mean_gain_mc_low_normal']=row['mean_gain']-1.96*row['gain_mc_se']
            row['mean_gain_mc_high_normal']=row['mean_gain']+1.96*row['gain_mc_se']
            row['undercoverage_p_one_sided']=float(binom.cdf(s['covers'],n,1-float(Fraction(context['nominal_error']))))
            row['undercoverage_familywise_gate_failed']=int(row['undercoverage_p_one_sided'] < .01/checks)
            rows.append(row)
            for q,d in s['decisions'].items():
                dlo,dhi=cp_interval(d['wrong'],n)
                decisions.append(dict(context,threshold=q,repetitions=n,
                    supported_below=d['below'],supported_above=d['above'],unresolved=d['unresolved'],
                    wrong_decisions=d['wrong'],wrong_rate=d['wrong']/n,wrong_rate_mc_low=dlo,wrong_rate_mc_high=dhi))
            for q,d in s['precision'].items():
                alo,ahi=cp_interval(d['attained'],n)
                precision.append(dict(context,width_target=q,repetitions=n,attained=d['attained'],attainment_rate=d['attained']/n,
                    attainment_mc_low=alo,attainment_mc_high=ahi,noncoverage_and_attained=d['miss_at_attained'],
                    interpretation='fixed snapshot; no conditional-coverage guarantee among attained cases'))
        write_csv(output/f'{prefix}_summary.csv',rows)
        write_csv(output/f'{prefix}_decisions.csv',decisions)
        write_csv(output/f'{prefix}_precision.csv',precision)
        return dict(groups=checks,coverage_gate_failures=sum(r['undercoverage_familywise_gate_failed'] for r in rows),
                    minimum_observed_coverage=min(r['coverage'] for r in rows),
                    mc_gate='one-sided binomial undercoverage test; Bonferroni .01 across exported groups')


def write_csv(path,rows):
    if not rows:return
    with Path(path).open('x',encoding='utf-8',newline='') as handle:
        writer=csv.DictWriter(handle,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)


def protocol(census_dir,repetitions):
    return dict(schema='faultestimand.expanded.exploratory.v02',created_utc=datetime.now(timezone.utc).isoformat(),
        status='Exploratory sensitivity/calibration; known circuits and prior outcomes; not confirmatory',
        repetitions=repetitions,sample_sizes=[32,64,128,256],masks=list(MASKS),
        initial_mask_parameters={'random10':.1,'random30':.3,'random50':.5,'failure_enriched':{'failure':.8,'pass':.1},
            'pass_enriched':{'failure':.1,'pass':.8},'site_stratum':'site_id modulo 3 equals zero','complete_control':'none hidden'},
        recovery_fractions=list(RECOVERY_FRACTIONS),recovery_rounding='ceiling(u*fraction)',recovery_masks=list(RECOVERY_MASKS),
        recovery_mask_parameters={'complete':0,'random25':.25,'random50':.5,'failure_enriched':{'failure':.7,'pass':.1}},
        total_error='.05',initial_error='.025',recovery_error='.025',same_labels_standalone_error='.05',
        precision_targets=list(WIDTH_TARGETS),decision_thresholds=list(THRESHOLDS),
        alpha_sensitivity={'n':128,'masks':['random30','failure_enriched'],'recovery_fraction':'1/2',
            'recovery_visibility':['complete','random25'],'initial_errors':list(SPLITS),'total_error':'.05'},
        reveal_paths={'orders':['selection_order','failures_first','passes_first','site_order'],
            'all_original_replicates':True,'detailed_first_replicates':3,'nominal_error':'.025',
            'warning':'Policies using truth are controlled replay; not measured runtime scheduling'},
        finite_population_grid={'N':[10,40,80,160],'n':'unique 1,floor(N/4),floor(N/2),N',
            'K':'unique 0,1,floor(N/2),N-1,N','masks':['complete','hide_failures','hide_passes'],'error':'.05'},
        computation='Only integer-exact production hypergeometric endpoints; endpoint-pair cache; no approximated inference',
        monte_carlo='Pointwise 95% Clopper-Pearson coverage/rate intervals; mean SE and explicitly approximate normal mean-gain interval; no simultaneous MC interval claim',
        gating='Exact containment/equality checks mandatory; exploratory undercoverage screen uses Bonferroni familywise .01 per exported family',
        fair_comparison='Same actually observed labels for standalone95 completion and recovery95; complete95 has extra oracle information and is labelled reference',
        reporting_rule='Report the prespecified methods separately; never select the narrower observed 95% interval after seeing results',
        qualification='Width targets .10/.20/.30 indicate precision qualification only, not circuit acceptance or conditional coverage. Fraction-threshold diagnostics are illustrative mathematical decisions, not engineering acceptance criteria.',
        randomization='SHA256-derived separate deterministic PRNG seeds for selection, masking, recovery permutation and recovery visibility; no claim that seeds prove unseen-outcome independence',
        costs='Planned recovery events and observed labels, not real execution walltime; this analysis replays census labels',
        exclusions=['No natural missingness measurement','No physical radiation or timing claim','No unfamiliar-human evidence','No selection of favourable alpha split after results'],
        inputs=[dict(circuit=c,path=f'pilot/results/{c}_events.csv.gz',sha256=sha(census_dir/f'{c}_events.csv.gz')) for c in ['priority8','aes_byte']],
        source_sha256=sha(__file__),engine_sha256=sha(exact.__file__))


def prepare_tables(N,sizes,errors):
    started=time.perf_counter()
    for n in sizes:
        for error in errors:
            for x in range(n+1):interval(N,n,x,error)
    return time.perf_counter()-started


def reveal_paths(selected,outcomes,sites,N,K,n,replicate,circuit,writer,detail_writer):
    orders={'selection_order':selected,'failures_first':sorted(selected,key=lambda i:(-outcomes[i],i)),
            'passes_first':sorted(selected,key=lambda i:(outcomes[i],i)),'site_order':sorted(selected,key=lambda i:(sites[i],i))}
    result=[]
    complete=interval(N,n,sum(outcomes[i] for i in selected),'.025')
    for name,order in orders.items():
        f=0;all_cover=True;first_precision={q:None for q in WIDTH_TARGETS};first_decision={q:None for q in ('1/5','1/2')}
        row=dict(circuit=circuit,N=N,K=K,n=n,replicate=replicate,order=name,nominal_error='.025')
        for t in range(n+1):
            if t:f+=outcomes[order[t-1]]
            limits=completion(N,n,f,n-t,'.025')
            if not limits[0]<=complete[0]<=complete[1]<=limits[1]:raise AssertionError('Completion containment failed')
            cover=limits[0]<=K<=limits[1];all_cover &= cover
            for q in WIDTH_TARGETS:
                if first_precision[q] is None and enough_precision(limits,N,q):first_precision[q]=t
            for q in first_decision:
                if first_decision[q] is None and decision(limits,N,q)!='unresolved':first_decision[q]=t
            for label,fraction in [('quarter',.25),('half',.5),('threequarters',.75)]:
                if t==math.ceil(n*fraction):row['width_at_'+label]=(limits[1]-limits[0])/N
            if replicate<3:
                detail_writer.writerow(dict(circuit=circuit,n=n,replicate=replicate,order=name,revealed=t,failures=f,unresolved=n-t,
                    low=limits[0],high=limits[1],width=(limits[1]-limits[0])/N,covers=int(cover)))
        row['all_times_cover']=int(all_cover)
        for q,value in first_precision.items():row['first_width_'+q]='' if value is None else value
        for q,value in first_decision.items():row['first_decision_'+q]='' if value is None else value
        writer.writerow(row);result.append(row)
    return result


def finite_grid(output):
    rows=[]
    for N in [10,40,80,160]:
        for n in sorted({1,N//4,N//2,N}):
            denominator=math.comb(N,n)
            for K in sorted({0,1,N//2,N-1,N}):
                for mask in ['complete','hide_failures','hide_passes']:
                    covered=0;weighted_width=0
                    for x in range(max(0,n-(N-K)),min(n,K)+1):
                        mass=math.comb(K,x)*math.comb(N-K,n-x)
                        f,u=(x,0) if mask=='complete' else (0,x) if mask=='hide_failures' else (x,n-x)
                        low,high=completion(N,n,f,u,'.05')
                        covered+=mass*int(low<=K<=high);weighted_width+=mass*(high-low)
                    coverage=Fraction(covered,denominator)
                    if coverage < Fraction(95,100):raise AssertionError('Exact finite-grid undercoverage')
                    rows.append(dict(N=N,n=n,K=K,mask=mask,nominal_error='.05',coverage_exact=str(coverage),coverage=float(coverage),
                        expected_width_exact=str(Fraction(weighted_width,denominator*N)),expected_width=weighted_width/(denominator*N),
                        interpretation='Analytically enumerated synthetic finite population; not an extra RTL experiment'))
    if interval(80,1,0,'.025') != (0,78):raise AssertionError('Exact equality regression')
    write_csv(output/'finite_population_exact.csv',rows)
    return dict(conditions=len(rows),failed_gates=0,equality_N80_n1_x0_alpha025=[0,78])


def run(census_dir,output,repetitions):
    output.mkdir(parents=True,exist_ok=False)
    frozen=protocol(census_dir,repetitions)
    (output/'protocol.json').write_text(json.dumps(frozen,indent=2)+'\n',encoding='utf-8')
    protocol_hash=sha(output/'protocol.json')
    start=time.perf_counter();summary=Summary();sensitivity=Summary();paths=[];inputs=[];timings=[];row_count=0;sensitivity_count=0
    fields=['circuit','N','K','n','replicate','sample_seed','mask','recovery_fraction','recovery_visibility','recovery_seed',
        'complete_x','initial_failures','initial_unknown','recovery_n','recovery_failures','recovery_unknown','remaining_unknown',
        'complete95_low','complete95_high','initial975_low','initial975_high','same95_low','same95_high','recovery95_low','recovery95_high',
        'same95_width','recovery95_width','paired_width_gain','initial_resolved_fraction','initial_error','recovery_error']
    path_fields=['circuit','N','K','n','replicate','order','nominal_error','width_at_quarter','width_at_half','width_at_threequarters','all_times_cover']+['first_width_'+q for q in WIDTH_TARGETS]+['first_decision_'+q for q in ('1/5','1/2')]
    detail_fields=['circuit','n','replicate','order','revealed','failures','unresolved','low','high','width','covers']
    sensitivity_rows=[]
    with gzip.open(output/'paired_cases.csv.gz','wt',encoding='utf-8',newline='') as casefile, gzip.open(output/'reveal_paths.csv.gz','wt',encoding='utf-8',newline='') as pathfile, gzip.open(output/'reveal_path_details.csv.gz','wt',encoding='utf-8',newline='') as detailfile:
        casewriter=csv.DictWriter(casefile,fieldnames=fields);casewriter.writeheader()
        pathwriter=csv.DictWriter(pathfile,fieldnames=path_fields);pathwriter.writeheader()
        detailwriter=csv.DictWriter(detailfile,fieldnames=detail_fields);detailwriter.writeheader()
        for circuit in ['priority8','aes_byte']:
            source=census_dir/f'{circuit}_events.csv.gz';outcomes,sites=load_census(source);N=len(outcomes);K=sum(outcomes)
            inputs.append(dict(circuit=circuit,N=N,K=K,sha256=sha(source)))
            precompute=prepare_tables(N,frozen['sample_sizes'],['.025','.05'])
            # Sensitivity shares the n=128 population, but prespecifies all splits.
            split_precompute=prepare_tables(N,[128],[str(Fraction(s)) for s in SPLITS])
            timings.append(dict(circuit=circuit,main_exact_precompute_seconds=precompute,split_precompute_seconds=split_precompute))
            print(json.dumps(dict(stage='tables_ready',circuit=circuit,seconds=precompute+split_precompute)),flush=True)
            for n in frozen['sample_sizes']:
                phase_start=time.perf_counter()
                for rep in range(repetitions):
                    sample_seed=seeded('expanded_v02','sample',circuit,n,rep)
                    selected=random.Random(sample_seed).sample(range(N),n);complete_x=sum(outcomes[i] for i in selected)
                    complete95=interval(N,n,complete_x,'.05')
                    paths.extend(reveal_paths(selected,outcomes,sites,N,K,n,rep,circuit,pathwriter,detailwriter))
                    for mask in MASKS:
                        mask_rng=random.Random(seeded('expanded_v02','initial_mask',circuit,n,rep,mask))
                        hidden=[i for i in selected if hide_initial(mask,outcomes[i],sites[i],mask_rng.random())]
                        hidden_set=set(hidden);f=sum(outcomes[i] for i in selected if i not in hidden_set);u=len(hidden)
                        initial=completion(N,n,f,u,'.025');initial_fraction=f/(n-u) if n>u else None
                        bias=initial_fraction-K/N if initial_fraction is not None else None
                        rec_seed=seeded('expanded_v02','recovery',circuit,n,rep,mask)
                        permutation=random.Random(rec_seed).sample(hidden,u)
                        visibility_rng=random.Random(seeded('expanded_v02','recovery_visibility',circuit,n,rep,mask))
                        coins=[visibility_rng.random() for _ in permutation]
                        fractions=('0',) if mask=='complete_control' else RECOVERY_FRACTIONS
                        for fraction in fractions:
                            r=ceil_fraction(u,fraction);ids=permutation[:r]
                            visibilities=('complete',) if fraction=='0' else RECOVERY_MASKS
                            for visibility in visibilities:
                                observed=[i for i,coin in zip(ids,coins) if not hide_recovery(visibility,outcomes[i],coin)]
                                z=sum(outcomes[i] for i in observed);v=r-len(observed);remaining=u-r+v
                                same=completion(N,n,f+z,remaining,'.05');recovered=recovery(N,n,f,u,r,z,v)
                                same_width=(same[1]-same[0])/N;rec_width=(recovered[1]-recovered[0])/N;gain=same_width-rec_width
                                context=dict(circuit=circuit,N=N,K=K,n=n,mask=mask,recovery_fraction=fraction,recovery_visibility=visibility,
                                    initial_error='.025',recovery_error='.025')
                                for method,limits,error in [('initial_completion975',initial,'.025'),('same_labels95',same,'.05'),
                                                            ('randomized_recovery95',recovered,'.05'),('complete_sample95_reference',complete95,'.05')]:
                                    summary.add(context,method,limits,error,u,r,v,gain,bias)
                                casewriter.writerow(dict(circuit=circuit,N=N,K=K,n=n,replicate=rep,sample_seed=sample_seed,mask=mask,
                                    recovery_fraction=fraction,recovery_visibility=visibility,recovery_seed=rec_seed,complete_x=complete_x,
                                    initial_failures=f,initial_unknown=u,recovery_n=r,recovery_failures=z,recovery_unknown=v,remaining_unknown=remaining,
                                    complete95_low=complete95[0],complete95_high=complete95[1],initial975_low=initial[0],initial975_high=initial[1],
                                    same95_low=same[0],same95_high=same[1],recovery95_low=recovered[0],recovery95_high=recovered[1],
                                    same95_width=same_width,recovery95_width=rec_width,paired_width_gain=gain,
                                    initial_resolved_fraction='' if initial_fraction is None else initial_fraction,initial_error='.025',recovery_error='.025'))
                                row_count+=1
                                if n==128 and mask in ('random30','failure_enriched') and fraction=='1/2' and visibility in ('complete','random25'):
                                    for split in SPLITS:
                                        first=str(Fraction(split));second=str(Fraction('.05')-Fraction(split))
                                        bounds=recovery(N,n,f,u,r,z,v,first,second)
                                        split_gain=same_width-(bounds[1]-bounds[0])/N
                                        ctx=dict(context,initial_error=first,recovery_error=second)
                                        sensitivity.add(ctx,'randomized_recovery95',bounds,'.05',u,r,v,split_gain,bias)
                                        sensitivity_rows.append(dict(circuit=circuit,n=n,mask=mask,replicate=rep,recovery_visibility=visibility,
                                            initial_error=first,recovery_error=second,initial_unknown=u,recovery_n=r,recovery_unknown=v,
                                            low=bounds[0],high=bounds[1],covers=int(bounds[0]<=K<=bounds[1]),width=(bounds[1]-bounds[0])/N,
                                            same95_width=same_width,paired_width_gain=split_gain))
                                        sensitivity_count+=1
                print(json.dumps(dict(stage='grid_complete',circuit=circuit,n=n,seconds=time.perf_counter()-phase_start,cases=row_count,
                                      endpoint_pairs=interval.cache_info().currsize)),flush=True)
            del outcomes,sites
    main_gates=summary.export(output,'main');split_gates=sensitivity.export(output,'alpha_split')
    with gzip.open(output/'alpha_split_cases.csv.gz','wt',encoding='utf-8',newline='') as handle:
        writer=csv.DictWriter(handle,fieldnames=list(sensitivity_rows[0]));writer.writeheader();writer.writerows(sensitivity_rows)
    grouped=defaultdict(list)
    for row in paths:grouped[(row['circuit'],row['n'],row['order'])].append(row)
    path_summary=[]
    for (circuit,n,order),group in grouped.items():
        covered=sum(r['all_times_cover'] for r in group);lo,hi=cp_interval(covered,len(group))
        record=dict(circuit=circuit,n=n,order=order,repetitions=len(group),simultaneous_coverage=covered/len(group),
                    coverage_mc_low=lo,coverage_mc_high=hi,nominal_error='.025')
        for field in ['width_at_quarter','width_at_half','width_at_threequarters']:
            record['mean_'+field]=statistics.mean(r[field] for r in group)
        for field in ['first_width_'+q for q in WIDTH_TARGETS]+['first_decision_'+q for q in ('1/5','1/2')]:
            values=[r[field] for r in group if r[field]!=''];record[field+'_attainment']=len(values)/len(group)
            record[field+'_mean_among_attainers']=statistics.mean(values) if values else ''
        path_summary.append(record)
    write_csv(output/'reveal_path_summary.csv',path_summary)
    finite=finite_grid(output)
    if sha(output/'protocol.json')!=protocol_hash:raise AssertionError('Frozen protocol changed')
    receipt=dict(schema='faultestimand.expanded.receipt.v02',status='completed',completed_utc=datetime.now(timezone.utc).isoformat(),
        scope=frozen['status'],protocol_sha256=protocol_hash,source_sha256=sha(__file__),engine_sha256=sha(exact.__file__),
        environment={'python':sys.version,'scipy':importlib.metadata.version('scipy'),'numpy':importlib.metadata.version('numpy')},
        inputs=inputs,repetitions=repetitions,paired_cases=row_count,alpha_cases=sensitivity_count,reveal_paths=len(paths),
        elapsed_seconds=time.perf_counter()-start,timings=timings,endpoint_pair_cache=interval.cache_info()._asdict(),
        production_tail_cache=exact._tail_weight.cache_info()._asdict(),main_gates=main_gates,alpha_gates=split_gates,finite_gates=finite,
        outputs={p.name:sha(p) for p in sorted(output.iterdir()) if p.is_file()},
        limitations=frozen['exclusions']+['Pointwise Monte Carlo intervals are not simultaneous across the grid',
            'Recovery trials are replayed labels, not new process executions','Multiple prespecified r and alpha choices are sensitivity cases, not permission for adaptive post-outcome selection',
            'A complete-data reference has additional labels and is not a same-information comparator'])
    (output/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(stage='finished',paired_cases=row_count,elapsed_seconds=receipt['elapsed_seconds'],
                         coverage_gate_failures=main_gates['coverage_gate_failures']+split_gates['coverage_gate_failures'])),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--census-dir',type=Path,default=Path('pilot/results'))
    parser.add_argument('--output',type=Path,default=Path('benchmarks/expanded_v02'))
    parser.add_argument('--repetitions',type=int,default=500)
    args=parser.parse_args()
    if args.repetitions<2:parser.error('At least two repetitions are required for Monte Carlo summaries')
    run(args.census_dir,args.output,args.repetitions)

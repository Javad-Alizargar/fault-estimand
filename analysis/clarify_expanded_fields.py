"""Auditable field clarification without changing frozen inferential outputs."""
import argparse
from collections import defaultdict
from datetime import datetime,timezone
import csv
import gzip
import hashlib
import json
from pathlib import Path


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path,rows):
    with path.open('x',encoding='utf-8',newline='') as handle:
        writer=csv.DictWriter(handle,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)


def run(source,output):
    output.mkdir(parents=True,exist_ok=False)
    original_hashes={name:sha(source/name) for name in ['protocol.json','receipt.json','paired_cases.csv.gz','main_summary.csv']}
    context=['circuit','N','K','n','mask','recovery_fraction','recovery_visibility','initial_error','recovery_error']
    counts=defaultdict(lambda:dict(total=0,effective=0,all_hidden=0,bias_sum=0.))
    unique={};raw_all_hidden=0;raw_count=0
    with gzip.open(source/'paired_cases.csv.gz','rt',encoding='utf-8',newline='') as handle:
        for row in csv.DictReader(handle):
            N,K,n,f,u=(int(row[k]) for k in ['N','K','n','initial_failures','initial_unknown'])
            key=tuple(row[k] for k in context);counts[key]['total']+=1;raw_count+=1
            if n>u:
                complete_case=f/(n-u)
                assert abs(float(row['initial_resolved_fraction'])-complete_case)<1e-14
                counts[key]['effective']+=1;counts[key]['bias_sum']+=complete_case-K/N
            else:
                assert row['initial_resolved_fraction']==''
                counts[key]['all_hidden']+=1;raw_all_hidden+=1
            initial_key=(row['circuit'],n,int(row['replicate']),row['mask'])
            value=dict(circuit=row['circuit'],n=n,replicate=int(row['replicate']),mask=row['mask'],
                observed=n-u,unknown=u,initial_observed_fraction=(n-u)/n,
                initial_complete_case_failure_fraction='' if n==u else f/(n-u),all_hidden=int(n==u))
            if initial_key in unique:assert unique[initial_key]==value
            unique[initial_key]=value
    clarified=[]
    with (source/'main_summary.csv').open(encoding='utf-8',newline='') as handle:
        for row in csv.DictReader(handle):
            group=counts[tuple(row[k] for k in context)]
            assert group['total']==int(row['repetitions'])
            if group['effective']:
                assert abs(float(row['resolved_only_bias'])-group['bias_sum']/group['effective'])<1e-12
            else:assert row['resolved_only_bias']==''
            clarified.append(dict(row,bias_effective_replicates=group['effective'],bias_undefined_all_hidden=group['all_hidden'],
                paired_gain_scope='case attribute shared by method rows; not method-specific benefit',
                recovery_count_scope='case planned/unknown follow-up counts; not cost incurred separately by each method'))
    write(output/'main_summary_clarified.csv',clarified)
    write(output/'initial_mask_status.csv',list(unique.values()))
    denominator_rows=[dict(zip(context,key),total_replicates=value['total'],bias_effective_replicates=value['effective'],
                           bias_undefined_all_hidden=value['all_hidden']) for key,value in counts.items()]
    write(output/'bias_effective_replicates.csv',denominator_rows)
    dictionary=dict(
        initial_resolved_fraction=dict(legacy_file='paired_cases.csv.gz',actual_definition='initial_failures / (n - initial_unknown)',
            precise_name='initial_complete_case_failure_fraction',not_definition='This is NOT the fraction of selected scenarios with observed outcomes',
            missing_rule='Empty when all selected outcomes are hidden'),
        initial_observed_fraction=dict(derived_definition='(n - initial_unknown) / n',available_in='clarified/initial_mask_status.csv'),
        resolved_only_bias=dict(definition='Mean initial complete-case failure fraction minus census failure fraction over replicates where n>initial_unknown',
            denominator='bias_effective_replicates in main_summary_clarified.csv',
            qualification='Conditional descriptive bias when undefined all-hidden cases exist; no blanket validity under selective missingness'),
        mean_gain=dict(definition='Mean same-label95 width minus randomized-recovery95 width',
            scope='The identical paired case attribute is repeated on each method row. Plot once per case or use only the recovery method row.'),
        mean_unknown=dict(definition='Mean initial unresolved planned scenario count',scope='Case attribute shared across method rows'),
        mean_recovery_n=dict(definition='Mean planned size of the frozen randomized recovery sample',
            scope='Case attribute, not the cost of each comparison method and not measured walltime'),
        mean_recovery_v=dict(definition='Mean unresolved count inside the frozen recovery sample',scope='Case attribute shared across method rows'),
        undercoverage_familywise_gate_failed=dict(definition='One-sided binomial undercoverage screen at .01 divided by the number of groups in that exported family',
            scope='Main and alpha-split families are adjusted separately; this is not a single global .01 guarantee across both families'),
        publication_rule='Original files are preserved. This derivative clarifies labels and denominators without changing confidence limits, widths, coverage or inference.')
    (output/'field_dictionary.json').write_text(json.dumps(dictionary,indent=2)+'\n',encoding='utf-8')
    note='''# Field clarification for expanded v02

The frozen `initial_resolved_fraction` field is a legacy ambiguous name. It means the **failure fraction among initially observed outcomes**, `f/(n-u)`, not the observed fraction `(n-u)/n`. Both precisely named quantities are provided in `initial_mask_status.csv`.

`main_summary_clarified.csv` copies every original scientific result unchanged and adds the effective replicate count for `resolved_only_bias`, plus the count where that bias is undefined because all labels are hidden. Read `bias_effective_replicates.csv` for one row per case configuration rather than repeating it over methods.

`mean_gain`, `mean_unknown`, `mean_recovery_n` and `mean_recovery_v` are case attributes repeated on each method row. The gain is the paired same-label95 width minus recovery95 width; it is not a separate benefit earned by every method. Recovery counts are the shared follow-up experiment specification, not per-method walltime or additional costs. Plot such quantities once per case, for example by selecting only the randomized-recovery row.

Monte Carlo units remain original campaigns within each fixed condition. Main-family and alpha-split-family undercoverage screens use separate Bonferroni .01 adjustments, not a single global .01 guarantee. The inference results have not been rerun or edited. Original input hashes and new derivative hashes are recorded in this directory's receipt.
'''
    (output/'README.md').write_text(note,encoding='utf-8')
    assert original_hashes=={name:sha(source/name) for name in original_hashes}
    receipt=dict(status='completed',completed_utc=datetime.now(timezone.utc).isoformat(),source_sha256=sha(Path(__file__)),
        original_hashes=original_hashes,originals_unchanged=True,inferential_values_changed=False,
        paired_case_rows=raw_count,unique_initial_campaign_mask_cases=len(unique),
        all_hidden_paired_rows=raw_all_hidden,all_hidden_unique_initial_cases=sum(r['all_hidden'] for r in unique.values()),
        bias_denominator_groups=len(counts),summary_rows=len(clarified),
        outputs={p.name:sha(p) for p in sorted(output.iterdir()) if p.is_file()})
    (output/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(receipt),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,default=Path('benchmarks/expanded_v02'))
    parser.add_argument('--output',type=Path,default=Path('benchmarks/expanded_v02/clarified'))
    args=parser.parse_args();run(args.source,args.output)

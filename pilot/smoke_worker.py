"""Executable controlled-halt/resume/recovery test; no natural missingness claim."""
from pathlib import Path
import json,subprocess,sys,tempfile
from datetime import datetime,timezone
from faultestimand.campaign import make_plan,make_recovery_plan
from campaign_worker import frame_definition
from run_census import load_graph

ROOT=Path(__file__).resolve().parent
def write(path,value): path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')
def call(arguments,expected_code=0):
    result=subprocess.run([sys.executable,str(ROOT/'campaign_worker.py')]+arguments,capture_output=True,text=True,cwd=ROOT)
    if result.returncode!=expected_code: raise AssertionError(result.stdout+result.stderr)
    return json.loads(result.stdout)

results=[]
with tempfile.TemporaryDirectory(prefix='worker_check_',dir=ROOT/'generated') as directory:
    work=Path(directory); ids,endpoint=frame_definition(load_graph('priority8'))
    plan=make_plan(ids,32,20261207,endpoint); write(work/'plan.json',plan)
    base=['run','--circuit','priority8','--plan',str(work/'plan.json'),'--log',str(work/'initial.jsonl')]
    first=call(base+['--max-jobs','7','--snapshot',str(work/'initial.json')]); results.append(first)
    assert first['resolved']==7 and first['unresolved']==25 and first['status']=='controlled_halt'
    initial=json.loads((work/'initial.json').read_text())
    recovery=make_recovery_plan(plan,initial,10,19); write(work/'recovery.json',recovery)
    recovery_base=['run','--circuit','priority8','--plan',str(work/'plan.json'),'--recovery-plan',str(work/'recovery.json'),
        '--initial-outcomes',str(work/'initial.json'),'--log',str(work/'recovery.jsonl')]
    partial=call(recovery_base+['--max-jobs','4']); results.append(partial)
    assert partial['resolved']==4 and partial['unresolved']==6
    recovered=call(recovery_base+['--resume','--snapshot',str(work/'recovered.json')]); results.append(recovered)
    assert recovered['new_jobs_executed']==6 and recovered['resolved']==10
    resumed=call(base+['--resume','--snapshot',str(work/'complete.json')]); results.append(resumed)
    assert resumed['new_jobs_executed']==25 and resumed['resolved']==32
    again=call(base+['--resume']); results.append(again); assert again['new_jobs_executed']==0
    completed=json.loads((work/'complete.json').read_text()); recovering=json.loads((work/'recovered.json').read_text())
    lookup={row['event_id']:row for row in completed}
    assert set(lookup)==set(plan['selected_ids'])
    assert all(all(row[k]==lookup[row['event_id']][k] for k in ['outcome','golden_output','faulted_output']) for row in recovering)
    write(work/'foreign.json',make_plan(['foreign'],1,4,endpoint))
    foreign=call(['run','--circuit','priority8','--plan',str(work/'foreign.json'),'--log',str(work/'foreign.jsonl')],2)
    assert foreign['status']=='refused' and not (work/'foreign.jsonl').exists()
    write(work/'wrong_endpoint.json',make_plan(ids,32,20261207,endpoint+' changed'))
    changed=call(['run','--circuit','priority8','--plan',str(work/'wrong_endpoint.json'),'--log',str(work/'changed.jsonl')],2)
    assert changed['status']=='refused' and not (work/'changed.jsonl').exists()
    receipt={'utc':datetime.now(timezone.utc).isoformat(),'status':'passed',
      'description':'Actual scalar gate evaluation from JSON;32 initial selected events,10 recovery re-executions; controlled halts7/32 and4/10; resumed to completion; repeated resume executes0 new jobs.',
      'missingness_status':'Artificial clean stop using --max-jobs; no evidence about natural worker outages or execution-time bias.',
      'recovery_agreement':10,'foreign_plan_rejected':foreign,'endpoint_change_rejected':changed,
      'steps':results,'completed_outcome_counts':{key:sum(r['outcome']==key for r in completed) for key in ['pass','fail']}}
    write(ROOT/'results/worker_smoke_receipt.json',receipt)
print(json.dumps({'status':'passed','initial_selected':32,'recovery_reexecuted':10,'foreign_plan_rejected':True,'endpoint_change_rejected':True}))

"""Execute fixed-plan logical fault jobs with durable per-event receipts.

Requires the companion faultestimand package. Controlled --max-jobs halts are
execution demonstrations, not measurements of naturally missing outcomes.
"""
from pathlib import Path
from datetime import datetime,timezone
import argparse,hashlib,json,os,sys,time
from run_census import load_graph,aes_oracle,priority_oracle

ROOT=Path(__file__).resolve().parent

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()

def read(path): return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def frame_definition(graph):
    identifiers=[f'{graph["name"]}:site{cell["site_id"]:04d}:stim{stim:03d}' for cell in graph['cells'] for stim in range(256)]
    endpoint=json.dumps({'schema':'static_logic_endpoint.v1','circuit':graph['name'],
        'netlist_sha256':graph['json_sha256'],'output_width':len(graph['outputs']),
        'fault':'invert exactly one primitive output for one settled two-state combinational evaluation',
        'stimulus_frame':'all256 eight-bit values','event':'full output_word differs from independent mathematical oracle',
        'oracle':'highest-set-bit with canonical valid/encoded/onehot' if graph['name']=='priority8' else 'AES GF(2^8) inverse and affine transform, FIPS197 section5.1.1',
        'scope':'logical static pilot; no physical radiation or timing inference'},sort_keys=True,separators=(',',':'))
    return identifiers,endpoint

def evaluate_scalar(graph,stimulus,fault_site):
    values={'0':0,'1':1}
    values.update({bit:(stimulus>>pos)&1 for pos,bit in enumerate(graph['inputs'])})
    for cell in graph['cells']:
        c=cell['connections']; a=values[c['A']]; typ=cell['type']
        if typ=='$_NOT_': out=1-a
        else:
            b=values[c['B']]
            if typ=='$_AND_': out=a & b
            elif typ=='$_OR_': out=a | b
            elif typ=='$_XOR_': out=a ^ b
            elif typ=='$_MUX_': out=b if values[c['S']] else a
            else: raise ValueError('Unsupported primitive')
        if cell['site_id']==fault_site: out=1-out
        values[c['Y']]=out
    return sum(values[b]<<pos for pos,b in enumerate(graph['outputs']))

def run(args):
    from faultestimand.campaign import validate_plan,make_recovery_plan
    graph=load_graph(args.circuit); frame,endpoint=frame_definition(graph)
    plan=validate_plan(read(args.plan))
    if plan['population_ids']!=sorted(frame): raise ValueError('Plan frame differs from this exact circuit fault frame')
    if plan['endpoint']!=endpoint: raise ValueError('Plan endpoint/netlist/oracle binding differs from this worker')
    selected=plan['selected_ids']; execution_sha=plan['plan_sha256']
    if bool(args.recovery_plan)!=bool(args.initial_outcomes):
        raise ValueError('Use --recovery-plan and --initial-outcomes together')
    if args.recovery_plan:
        recovery=read(args.recovery_plan)
        expected=make_recovery_plan(plan,read(args.initial_outcomes),recovery['recovery_size'],recovery['seed'])
        if recovery!=expected: raise ValueError('Recovery plan or frozen initial snapshot changed')
        selected=recovery['selected_ids']; execution_sha=recovery['recovery_sha256']
    binding={'plan_sha256':plan['plan_sha256'],'execution_plan_sha256':execution_sha,
        'endpoint_sha256':digest(endpoint),'netlist_sha256':graph['json_sha256'],
        'worker_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'engine_sha256':hashlib.sha256((ROOT/'run_census.py').read_bytes()).hexdigest()}
    target=Path(args.log); rows=[]; completed=set(); allowed=set(selected)
    if target.exists():
        if not args.resume: raise ValueError('Log exists; use --resume to preserve and validate it')
        for line in target.read_text(encoding='utf-8').splitlines():
            row=json.loads(line)
            contents={k:v for k,v in row.items() if k!='record_sha256'}
            if row.get('record_sha256')!=digest(contents): raise ValueError('Existing event receipt hash mismatch')
            if any(row.get(k)!=v for k,v in binding.items()): raise ValueError('Existing event was produced under a different plan/endpoint/engine')
            identifier=row.get('event_id')
            if identifier not in allowed or identifier in completed: raise ValueError('Foreign or duplicate event ID in existing log')
            if row.get('outcome') not in {'pass','fail'}: raise ValueError('Worker log must contain resolved observations')
            if row['outcome']!=('fail' if row['golden_output']!=row['faulted_output'] else 'pass'): raise ValueError('Inconsistent event verdict')
            rows.append(row); completed.add(identifier)
    elif args.resume:
        raise ValueError('Cannot resume a nonexistent log')
    if args.max_jobs is not None and args.max_jobs<0: raise ValueError('max-jobs must be nonnegative')
    if args.snapshot and Path(args.snapshot).exists(): raise ValueError('Snapshot already exists; choose a new path')
    target.parent.mkdir(parents=True,exist_ok=True)
    oracle=priority_oracle if args.circuit=='priority8' else aes_oracle
    new_jobs=0; started=time.perf_counter()
    with target.open('a',encoding='utf-8',newline='\n') as output:
        for identifier in selected:
            if identifier in completed: continue
            if args.max_jobs is not None and new_jobs>=args.max_jobs: break
            prefix,sitepart,stimpart=identifier.split(':')
            site=int(sitepart.removeprefix('site')); stimulus=int(stimpart.removeprefix('stim'))
            if prefix!=args.circuit or not 0<=site<len(graph['cells']) or not 0<=stimulus<256: raise ValueError('Foreign fault ID')
            expected=oracle(stimulus)
            if evaluate_scalar(graph,stimulus,None)!=expected: raise ValueError('Independent clean oracle disagreement')
            value=evaluate_scalar(graph,stimulus,site)
            row=dict(schema='static_logic_worker.event.v1',event_id=identifier,outcome='fail' if value!=expected else 'pass',
                circuit=args.circuit,site_id=site,stimulus=stimulus,golden_output=expected,faulted_output=value,
                timestamp_utc=datetime.now(timezone.utc).isoformat(),sequence=len(rows),**binding)
            row['record_sha256']=digest(row)
            output.write(json.dumps(row,sort_keys=True,separators=(',',':'))+'\n'); output.flush(); os.fsync(output.fileno())
            rows.append(row); completed.add(identifier); new_jobs+=1
    if args.snapshot:
        Path(args.snapshot).write_text(json.dumps(rows,indent=2)+'\n',encoding='utf-8')
    return {'status':'completed' if len(completed)==len(selected) else 'controlled_halt',
        'selected':len(selected),'resolved':len(completed),'new_jobs_executed':new_jobs,
        'unresolved':len(selected)-len(completed),'elapsed_seconds':time.perf_counter()-started,**binding}

def main():
    parser=argparse.ArgumentParser(description=__doc__); sub=parser.add_subparsers(dest='command',required=True)
    frame=sub.add_parser('frame'); frame.add_argument('--circuit',choices=['priority8','aes_byte'],required=True); frame.add_argument('--output-prefix',required=True)
    worker=sub.add_parser('run'); worker.add_argument('--circuit',choices=['priority8','aes_byte'],required=True)
    worker.add_argument('--plan',required=True); worker.add_argument('--log',required=True); worker.add_argument('--snapshot')
    worker.add_argument('--max-jobs',type=int); worker.add_argument('--resume',action='store_true')
    worker.add_argument('--recovery-plan'); worker.add_argument('--initial-outcomes')
    args=parser.parse_args()
    try:
        if args.command=='frame':
            frame,endpoint=frame_definition(load_graph(args.circuit)); prefix=Path(args.output_prefix)
            outputs=[Path(str(prefix)+'.frame.json'),Path(str(prefix)+'.endpoint.txt')]
            if any(p.exists() for p in outputs): raise ValueError('Frame or endpoint output exists')
            prefix.parent.mkdir(parents=True,exist_ok=True)
            outputs[0].write_text(json.dumps(frame,indent=2)+'\n',encoding='utf-8'); outputs[1].write_text(endpoint+'\n',encoding='utf-8')
            result={'status':'frame_written','population_size':len(frame),'endpoint_sha256':digest(endpoint)}
        else: result=run(args)
    except (ValueError,KeyError,TypeError,OSError) as exc:
        print(json.dumps({'status':'refused','reason':str(exc)})); return 2
    print(json.dumps(result)); return 0

if __name__=='__main__': raise SystemExit(main())

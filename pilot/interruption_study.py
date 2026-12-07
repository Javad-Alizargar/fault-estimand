"""Actual process-termination study of a bound SQLite logical-fault worker.

This executes scalar gates, never reads census outcomes, and kills only child
processes created by this script. Crash barriers are controlled interventions,
not observations of natural outages, power failures or storage corruption.
"""
import argparse,csv,gzip,hashlib,json,os,platform,queue,secrets,sqlite3,subprocess,sys,threading,time
from datetime import datetime,timezone
from pathlib import Path
from faultestimand.campaign import make_plan,make_recovery_plan,digest,analyze,analyze_recovery
from faultestimand.exact import partial_interval
from faultestimand.ledger import CampaignLedger,analyze_snapshot,analyze_recovery_snapshots
from campaign_worker import frame_definition,evaluate_scalar
from run_census import load_graph,priority_oracle,aes_oracle

ROOT=Path(__file__).resolve().parent
STAGES=['before_begin','after_begin','before_commit','after_commit']

def now(): return datetime.now(timezone.utc).isoformat()
def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def write(path,value): Path(path).write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')
def require(condition,message):
    if not condition: raise RuntimeError(message)
def read_plan(path):
    with gzip.open(path,'rt',encoding='utf-8') as source: return json.load(source)

def binding(graph):
    return {'circuit':graph['name'],'netlist_sha256':graph['json_sha256'],
            'scalar_worker_sha256':sha(ROOT/'campaign_worker.py'),'oracle_engine_sha256':sha(ROOT/'run_census.py'),
            'semantic_driver_sha256':sha(__file__)}

def barrier(stage,index,target,executed,committed):
    print(json.dumps(dict(status='barrier_ready',stage=stage,index=index,target_id=target,
        evaluated_jobs=executed,committed_jobs=committed,worker_pid=os.getpid(),parent_pid=os.getppid(),
        optimization_level=sys.flags.optimize)),flush=True)
    # Parent waits for this exact readiness message, then terminates this process.
    # Reading stdin blocks without a timeout; the parent enforces a bounded wait.
    sys.stdin.readline()
    raise RuntimeError('Barrier process should be terminated, not released')

def worker(args):
    # No graph, plan or database is opened until the parent verifies this PID.
    print(json.dumps(dict(status='worker_identity',worker_pid=os.getpid(),
        optimization_level=sys.flags.optimize)),flush=True)
    if sys.stdin.readline().strip()!='RUN':
        raise RuntimeError('Worker identity was not acknowledged; no ledger work started')
    started=time.perf_counter();graph=load_graph(args.circuit);frame,endpoint=frame_definition(graph)
    plan=read_plan(args.plan)
    if plan['endpoint']!=endpoint or plan['population_ids']!=sorted(frame): raise ValueError('Worker circuit/endpoint/frame mismatch')
    executed=committed=0;compute_seconds=commit_seconds=0.0
    with CampaignLedger(args.database,plan,binding(graph)) as ledger:
        if ledger.running_attempts(): raise ValueError('Retire stopped worker attempts explicitly before resuming')
        chosen=plan['selected_ids']
        if args.recovery:
            recovery=ledger.registered_recovery()
            if recovery is None: raise ValueError('Recovery worker needs a registered plan')
            chosen=recovery['selected_ids']
        known={r['event_id'] for r in ledger.export_records()}
        oracle=priority_oracle if args.circuit=='priority8' else aes_oracle
        for index,identifier in enumerate(chosen):
            if identifier in known: continue
            targeted=index==args.target_index
            if targeted and args.barrier=='before_begin': barrier(args.barrier,index,identifier,executed,committed)
            attempt_id=f'{args.session}:{index}'
            begin=ledger.begin_attempt(identifier,attempt_id)
            if not begin['created']: raise ValueError('Session/attempt ID was already used')
            if targeted and args.barrier=='after_begin': barrier(args.barrier,index,identifier,executed,committed)
            _,sitepart,stimpart=identifier.split(':');site=int(sitepart[4:]);stimulus=int(stimpart[4:])
            tick=time.perf_counter();golden=oracle(stimulus)
            if evaluate_scalar(graph,stimulus,None)!=golden: raise ValueError('Clean mathematical oracle disagreement')
            faulty=evaluate_scalar(graph,stimulus,site);executed+=1;compute_seconds+=time.perf_counter()-tick
            payload=dict(circuit=args.circuit,site_id=site,stimulus=stimulus,golden_output=golden,faulted_output=faulty)
            hook=(lambda:barrier(args.barrier,index,identifier,executed,committed)) if targeted and args.barrier=='before_commit' else None
            tick=time.perf_counter();ledger.commit_verdict(attempt_id,'fail' if faulty!=golden else 'pass',payload,before_commit=hook)
            commit_seconds+=time.perf_counter()-tick;committed+=1
            if targeted and args.barrier=='after_commit': barrier(args.barrier,index,identifier,executed,committed)
        final=ledger.stats()
    print(json.dumps(dict(status='complete',executed_jobs=executed,committed_jobs=committed,
        compute_seconds=compute_seconds,commit_seconds=commit_seconds,worker_seconds=time.perf_counter()-started,
        worker_pid=os.getpid(),parent_pid=os.getppid(),optimization_level=sys.flags.optimize,**final)),flush=True)

def launch(circuit,plan,database,session,*,stage='none',target_index=0,recovery=False):
    # Windows venv python.exe can be a redirector spawning a second interpreter.
    # Kill the actual interpreter, verified by a worker-reported PID receipt.
    executable=getattr(sys,'_base_executable',sys.executable)
    command=[executable,str(Path(__file__).resolve()),'_worker','--circuit',circuit,'--plan',str(plan),
        '--database',str(database),'--session',session,'--barrier',stage,'--target-index',str(target_index)]
    if recovery: command.append('--recovery')
    environment=dict(os.environ,PYTHONDONTWRITEBYTECODE='1')
    environment['PYTHONPATH']=str(ROOT.parent/'src')+os.pathsep+environment.get('PYTHONPATH','')
    flags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0
    started=time.perf_counter()
    process=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
        text=True,env=environment,creationflags=flags)
    identified=False
    def message():
        output_queue=queue.Queue()
        threading.Thread(target=lambda:output_queue.put(process.stdout.readline()),daemon=True).start()
        try: line=output_queue.get(timeout=60)
        except queue.Empty: raise RuntimeError('Worker did not reach expected output within60seconds')
        if not line: raise RuntimeError('Worker ended before its expected receipt')
        return json.loads(line)
    try:
        identity=message()
        require(identity.get('status')=='worker_identity' and identity.get('worker_pid')==process.pid,
                'Worker identity does not match Popen PID; case abandoned without an unverified kill')
        identified=True
        process.stdin.write('RUN\n');process.stdin.flush()
        result=message()
        require(result.get('worker_pid')==process.pid,'Completion/barrier PID differs from verified identity')
        require(result.get('optimization_level')==identity['optimization_level'],'Worker optimization receipt changed')
        if stage!='none':
            require(result.get('status')=='barrier_ready' and result.get('stage')==stage and result.get('index')==target_index,
                    'Wrong barrier receipt')
            process.kill();process.wait(timeout=10)
            require(process.returncode!=0,'Killed interpreter unexpectedly returned success')
            result['termination']='Popen.kill after verified early identity and barrier; confirmed process exit'
        else:
            process.wait(timeout=60)
            require(process.returncode==0,'Worker returned a nonzero exit status')
        result['exit_code']=process.returncode;result['parent_wall_seconds']=time.perf_counter()-started
        result['popen_pid']=process.pid;result['direct_interpreter']=Path(executable).name
        result['identity_handshake_verified']=True;result['identity_pid']=identity['worker_pid']
        result['child_optimization_level']=identity['optimization_level']
        return result
    except BaseException:
        if identified and process.poll() is None:
            process.kill();process.wait(timeout=10)
        else:
            # Unverified workers receive EOF, never a forced kill. They have not
            # been authorized to open the ledger. Abandon rather than retire it.
            process.stdin.close()
            try: process.wait(timeout=5)
            except subprocess.TimeoutExpired: pass
        raise
    finally:
        if process.poll() is not None:
            for stream in [process.stdin,process.stdout,process.stderr]:
                if not stream.closed: stream.close()


def validate_seed_record(record,initial,plan,recovery=None):
    expected=dict(initial_snapshot_sha256=initial['snapshot_sha256'],
        initial_envelope_sha256=initial['envelope_sha256'],parent_plan_sha256=plan['plan_sha256'],
        execution_sha256=initial['execution_sha256'])
    require(all(record.get(k)==v for k,v in expected.items()),
            'Replay seed provenance differs or is legacy; reproduce a legacy run with its frozen producer')
    if recovery is not None:
        require(record.get('recovery_sha256')==recovery['recovery_sha256'],'Replay recovery-plan digest differs')

def controls(ledger,plan,execution_binding,database):
    results=[]
    def rejection(name,call):
        try: call()
        except ValueError as exc: results.append(dict(control=name,rejected=1,reason=str(exc)))
        else: raise RuntimeError('Negative control unexpectedly accepted: '+name)
    rejection('foreign_event',lambda:ledger.begin_attempt('foreign-event','foreign-attempt'))
    row=ledger.connection.execute('SELECT committed_attempt,verdict,payload FROM events WHERE verdict IS NOT NULL LIMIT 1').fetchone()
    rejection('conflicting_duplicate',lambda:ledger.commit_verdict(row['committed_attempt'],'fail' if row['verdict']=='pass' else 'pass',json.loads(row['payload'])))
    rejection('ambiguous_timeout',lambda:ledger.commit_verdict(row['committed_attempt'],'timeout',{}))
    rejection('changed_payload',lambda:ledger.commit_verdict(row['committed_attempt'],row['verdict'],{'changed':True}))
    changed=make_plan(plan['population_ids'],plan['sample_size'],plan['seed'],plan['endpoint']+' changed')
    rejection('stale_endpoint',lambda:CampaignLedger(database,changed,execution_binding))
    rejection('stale_engine',lambda:CampaignLedger(database,plan,dict(execution_binding,oracle_engine_sha256='changed')))
    rejection('same_ids_wrong_endpoint_snapshot',lambda:analyze_snapshot(changed,ledger.export_snapshot(),execution_binding))
    before=ledger.transitions()
    replay=ledger.commit_verdict(row['committed_attempt'],row['verdict'],json.loads(row['payload']))
    require(replay['status']=='idempotent' and ledger.transitions()==before,'Direct verdict replay changed ledger')
    return results


def check_kill_state(ledger,plan,killed,stage,k):
    """Inspect durable target state before the parent retires a stopped attempt."""
    postkill=ledger.stats();pending=ledger.running_attempts()
    expected={'before_begin':(k,0,k),'after_begin':(k,1,k),
              'before_commit':(k,1,k+1),'after_commit':(k+1,0,k+1)}[stage]
    actual=(postkill['resolved'],len(pending),killed['evaluated_jobs'])
    require(actual==expected,f'{stage}: durable/running/evaluated {actual} != {expected}')
    require(killed['committed_jobs']==postkill['resolved'],'Worker commit receipt differs from durable count')
    identifier=plan['selected_ids'][k]
    require(killed['target_id']==identifier,'Readiness receipt names a different selected event')
    event=ledger.connection.execute('SELECT * FROM events WHERE event_id=?',(identifier,)).fetchone()
    attempts=[dict(row) for row in ledger.connection.execute('SELECT * FROM attempts WHERE event_id=?',(identifier,))]
    transitions=[row for row in ledger.transitions() if row['event_id']==identifier]
    if stage=='before_begin':
        require(not attempts and not transitions and event['verdict'] is None,'Pre-begin state was not empty')
    elif stage in {'after_begin','before_commit'}:
        require(len(attempts)==1 and attempts[0]['state']=='running' and attempts[0]['payload'] is None,
                'Started attempt did not survive without a verdict')
        require(event['verdict'] is None and event['payload'] is None and event['committed_attempt'] is None,
                'Uncommitted verdict leaked into durable event state')
        require([row['transition'] for row in transitions]==['attempt_started'],'Uncommitted verdict transition survived')
    else:
        require(len(attempts)==1 and attempts[0]['state']=='verified_'+event['verdict'],'Committed verdict missing')
        require([row['transition'] for row in transitions]==['attempt_started','verdict_committed'],'Committed transition missing')
    return postkill,pending,dict(expected=expected,actual=actual,target_event=dict(event),target_attempts=attempts,target_transitions=transitions)

def study(args):
    output=args.output.resolve();output.mkdir(parents=True,exist_ok=False)
    for folder in ['plans','ledgers','snapshots','traces','reports']: (output/folder).mkdir()
    package=Path(__import__('faultestimand.ledger',fromlist=['x']).__file__)
    source_paths={'interruption_study.py':Path(__file__),'ledger.py':package,
        'campaign.py':package.parent/'campaign.py','exact.py':package.parent/'exact.py',
        'campaign_worker.py':ROOT/'campaign_worker.py','run_census.py':ROOT/'run_census.py'}
    initial_source_hashes={name:sha(path) for name,path in source_paths.items()}
    replay_seeds=json.loads(args.replay_recovery_seeds.read_text(encoding='utf-8')) if args.replay_recovery_seeds else None
    recovery_seeds={}
    specification=dict(created_utc=now(),circuits=['priority8','aes_byte'],seeds=args.seeds,
        execution_protocol='faultestimand.execution.v2',package_version=__import__('faultestimand').__version__,
        parent_optimization_level=sys.flags.optimize,
        sample_size=args.sample_size,recovery_size=16,stages=STAGES,
        target_index='8 + replicate modulo 8',
        scope='Exploratory controlled process-kill and recovery study; scalar evaluation, no census lookup',
        interrupted_processes='Only children launched by this script',
        recovery_randomization='Fresh secrets.randbits(128) seed after initial snapshot freeze; recorded for replay',
        replay_mode=bool(replay_seeds),single_worker=True,
        script_sha256=sha(__file__),ledger_sha256=sha(package),
        source_hashes=initial_source_hashes,
        no_claims=['natural missingness','power-loss durability','storage corruption','cross-platform validation','runtime advantage','human usability','physical radiation response'])
    write(output/'specification.json',specification)
    cases=[];all_controls=[];baseline_rows=[];timings=[];inference=[];began=time.perf_counter()
    for circuit in specification['circuits']:
        graph=load_graph(circuit);frame,endpoint=frame_definition(graph);execution_binding=binding(graph)
        for replicate in range(args.seeds):
            seed=202612080000+replicate;plan=make_plan(frame,args.sample_size,seed,endpoint)
            stem=f'{circuit}_s{replicate:02d}';plan_path=output/'plans'/f'{stem}.json.gz'
            with plan_path.open('wb') as raw:
                with gzip.GzipFile(filename='',mode='wb',fileobj=raw,mtime=0) as target: target.write(json.dumps(plan,sort_keys=True,separators=(',',':')).encode())
            clean_db=output/'ledgers'/f'{stem}_clean.sqlite'
            clean=launch(circuit,plan_path,clean_db,'clean')
            timings.append(dict(circuit=circuit,replicate=replicate,stage='clean',phase='uninterrupted',**clean))
            with CampaignLedger(clean_db,plan,execution_binding) as ledger:
                clean_envelope=ledger.export_snapshot();clean_records=clean_envelope['records'];clean_lookup={r['event_id']:r['outcome'] for r in clean_records}
                clean_report=analyze_snapshot(plan,clean_envelope,execution_binding)
                require(len(clean_records)==args.sample_size,'Incomplete clean reference')
                baseline_rows.extend(dict(circuit=circuit,replicate=replicate,**r) for r in clean_records)
                all_controls.extend(dict(circuit=circuit,replicate=replicate,**r) for r in controls(ledger,plan,execution_binding,clean_db))
            for stage in STAGES:
                case_stem=f'{stem}_{stage}';database=output/'ledgers'/f'{case_stem}.sqlite';target_index=8+replicate%8
                killed=launch(circuit,plan_path,database,'interrupted',stage=stage,target_index=target_index)
                with CampaignLedger(database,plan,execution_binding) as ledger:
                    postkill,pending,kill_state=check_kill_state(ledger,plan,killed,stage,target_index)
                    write(output/'snapshots'/f'{case_stem}_postkill_state.json',kill_state)
                    for attempt in pending: ledger.mark_infrastructure_unknown(attempt['attempt_id'],'controlled_process_termination',worker_confirmed_stopped=True)
                    initial=ledger.freeze_snapshot()
                    if replay_seeds is None:
                        recovery_seed=secrets.randbits(128)
                    else:
                        seed_record=replay_seeds[case_stem]
                        validate_seed_record(seed_record,initial,plan)
                        recovery_seed=seed_record['seed']
                    recovery=make_recovery_plan(plan,initial['records'],min(16,postkill['unresolved']),recovery_seed)
                    if replay_seeds is not None:validate_seed_record(seed_record,initial,plan,recovery)
                    recovery_seeds[case_stem]=dict(seed=recovery_seed,initial_snapshot_sha256=initial['snapshot_sha256'],
                        initial_envelope_sha256=initial['envelope_sha256'],parent_plan_sha256=plan['plan_sha256'],
                        execution_sha256=initial['execution_sha256'],recovery_sha256=recovery['recovery_sha256'],
                        source='replayed recorded draw' if replay_seeds is not None else 'fresh secrets.randbits(128) after snapshot freeze',recorded_utc=now())
                    write(output/'recovery_seed_manifest.json',recovery_seeds)
                    registered=ledger.register_recovery(initial['records'],recovery)
                    duplicate=ledger.register_recovery(initial['records'],recovery)
                    require(registered is True and duplicate is False,'Recovery registration/idempotence failed')
                    try: ledger.register_recovery(initial['records'],make_recovery_plan(plan,initial['records'],recovery['recovery_size'],recovery_seed+1))
                    except ValueError: branch_rejected=True
                    else: raise RuntimeError('Alternative recovery plan was unexpectedly accepted')
                    registration=ledger.export_registration()
                write(output/'snapshots'/f'{case_stem}_initial.json',initial)
                write(output/'snapshots'/f'{case_stem}_recovery_plan.json',recovery)
                write(output/'snapshots'/f'{case_stem}_registration.json',registration)
                initial_report=analyze_snapshot(plan,initial,execution_binding)
                initial_joint=analyze_recovery_snapshots(plan,initial,recovery,initial,execution_binding,registration=registration)
                recovered=launch(circuit,plan_path,database,'recovery',recovery=True)
                with CampaignLedger(database,plan,execution_binding) as ledger:
                    after_recovery=ledger.stats()
                    after_envelope=ledger.export_snapshot();after_records=after_envelope['records']
                    recovery_records=[r for r in after_records if r['event_id'] in set(recovery['selected_ids'])]
                    recovered_lookup={r['event_id']:r['outcome'] for r in recovery_records}
                    recovery_disagreements=sum(recovered_lookup[i]!=clean_lookup[i] for i in recovery['selected_ids'])
                    before={r['event_id']:r['outcome'] for r in initial['records']}
                    after={r['event_id']:r['outcome'] for r in after_records}
                    require(set(after)==set(before)|set(recovery['selected_ids']) and
                            all(after[event]==outcome for event,outcome in before.items()),
                            'Recovery phase has missing/extra revelations or changed initial outcomes')
                    require(recovered['executed_jobs']==recovered['committed_jobs']==recovery['recovery_size'],
                            'Recovery worker did not execute exactly its registered sample')
                write(output/'snapshots'/f'{case_stem}_after_recovery.json',after_envelope)
                after_report=analyze_snapshot(plan,after_envelope,execution_binding)
                joint_report=analyze_recovery_snapshots(plan,initial,recovery,after_envelope,execution_binding,registration=registration)
                resumed=launch(circuit,plan_path,database,'resume')
                again=launch(circuit,plan_path,database,'idempotent_resume')
                with CampaignLedger(database,plan,execution_binding) as ledger:
                    final=ledger.stats();final_envelope=ledger.export_snapshot();records=final_envelope['records'];lookup={r['event_id']:r['outcome'] for r in records}
                    disagreements=sum(lookup.get(i)!=clean_lookup[i] for i in plan['selected_ids'])
                    transitions=ledger.transitions()
                write(output/'snapshots'/f'{case_stem}_final.json',final_envelope)
                require(final['resolved']==args.sample_size and disagreements==0 and recovery_disagreements==0,'Resumed oracle results differ')
                require(again['executed_jobs']==0 and final['sqlite_integrity']=='ok','Idempotence or integrity failed')
                require(killed['evaluated_jobs']-postkill['resolved']==(1 if stage=='before_commit' else 0),'Unexpected evaluated-work loss')
                require(set(lookup)==set(plan['selected_ids']) and final['unresolved']==0,'Final selected frame differs')
                final_report=analyze_snapshot(plan,final_envelope,execution_binding)
                numerical_match=all(final_report[key]==clean_report[key] for key in ['counts','population_failure_total_limits','failure_fraction_limits_exact'])
                require(numerical_match,'Resumed numeric report differs from clean reference')
                N=len(plan['population_ids']);same95={}
                for phase,report,joint in [('initial',initial_report,initial_joint),('after_recovery',after_report,joint_report),('final',final_report,None)]:
                    counts=report['counts'];bounds95=partial_interval(N,args.sample_size,counts['failures'],counts['unresolved'],'0.05');same95[phase]=bounds95
                    family=[('standalone_completion95',bounds95,'0.05'),('planned_completion975',report['population_failure_total_limits'],'0.025')]
                    if joint is not None: family.append(('precommitted_joint_recovery95',joint['population_failure_total_limits'],'0.05'))
                    for method,limits,error in family:
                        inference.append(dict(circuit=circuit,replicate=replicate,stage=stage,phase=phase,method=method,
                            N=N,n=args.sample_size,failures=counts['failures'],passes=counts['passes'],unknown=counts['unresolved'],
                            recovery_selected=recovery['recovery_size'],recovery_resolved=0 if phase=='initial' else recovery['recovery_size'],
                            low=limits[0],high=limits[1],width=(limits[1]-limits[0])/N,error_allowance=error))
                write(output/'reports'/f'{case_stem}.json',dict(initial=initial_report,initial_joint=initial_joint,
                    after_recovery=after_report,after_recovery_joint=joint_report,final=final_report,
                    standalone95_limits=same95,final_matches_uninterrupted_numeric_report=numerical_match))
                with (output/'traces'/f'{case_stem}.jsonl').open('w',encoding='utf-8') as handle:
                    for row in transitions: handle.write(json.dumps(row,sort_keys=True,separators=(',',':'))+'\n')
                cases.append(dict(circuit=circuit,replicate=replicate,seed=seed,stage=stage,sample_size=args.sample_size,
                    target_index=target_index,evaluated_before_kill=killed['evaluated_jobs'],durable_at_kill=postkill['resolved'],
                    worker_pid=killed['worker_pid'],popen_pid=killed['popen_pid'],pid_verified=1,stage_state_verified=1,
                    identity_handshake_verified=1,registration_sha256=registration['registration_sha256'],
                    initially_unknown=postkill['unresolved'],orphan_attempts=len(pending),
                    lost_evaluated_jobs=killed['evaluated_jobs']-postkill['resolved'],
                    recovery_selected=recovery['recovery_size'],recovery_executed=recovered['executed_jobs'],
                    unresolved_after_recovery=after_recovery['unresolved'],resume_executed=resumed['executed_jobs'],
                    idempotent_resume_executed=again['executed_jobs'],final_resolved=final['resolved'],
                    attempts=final['attempts'],infra_unknown_attempts=final['attempt_states'].get('infrastructure_unknown',0),
                    final_label_disagreements=disagreements,recovery_label_disagreements=recovery_disagreements,
                    final_numeric_report_matches=int(numerical_match),final_unknown=final['unresolved'],
                    after_recovery_standalone95_width=(same95['after_recovery'][1]-same95['after_recovery'][0])/N,
                    after_recovery_joint95_width=(joint_report['population_failure_total_limits'][1]-joint_report['population_failure_total_limits'][0])/N,
                    alternative_recovery_refused=int(branch_rejected),integrity=final['sqlite_integrity'],
                    kill_wall_seconds=killed['parent_wall_seconds'],recovery_wall_seconds=recovered['parent_wall_seconds'],
                    resume_wall_seconds=resumed['parent_wall_seconds'],
                    plan_sha256=plan['plan_sha256'],endpoint_sha256=digest(endpoint),
                    ledger_sha256=sha(database)))
                timings.extend(dict(row,circuit=circuit,replicate=replicate,stage=stage,phase=phase) for phase,row in [
                    ('killed',killed),('recovery',recovered),('resume',resumed),('idempotent_resume',again)])
            print(json.dumps(dict(circuit=circuit,replicate=replicate,status='four_crash_stages_passed')),flush=True)
    for name,data in [('execution_cases.csv',cases),('negative_controls.csv',all_controls),('clean_labels.csv',baseline_rows),('inference_snapshots.csv',inference)]:
        with (output/name).open('w',newline='',encoding='utf-8') as handle:
            writer=csv.DictWriter(handle,fieldnames=list(data[0]));writer.writeheader();writer.writerows(data)
    with (output/'worker_runs.jsonl').open('w',encoding='utf-8') as handle:
        for row in timings: handle.write(json.dumps(row,sort_keys=True,separators=(',',':'))+'\n')
    receipt=dict(created_utc=now(),python=sys.version,platform=platform.platform(),sqlite=sqlite3.sqlite_version,
        execution_protocol=specification['execution_protocol'],package_version=specification['package_version'],
        parent_optimization_level=sys.flags.optimize,
        journal_mode='DELETE',synchronous='FULL',actual_killed_processes=len(cases),clean_campaigns=2*args.seeds,
        final_label_comparisons=sum(r['final_resolved'] for r in cases),
        recovery_label_comparisons=sum(r['recovery_selected'] for r in cases),
        final_label_disagreements=sum(r['final_label_disagreements'] for r in cases),
        recovery_label_disagreements=sum(r['recovery_label_disagreements'] for r in cases),
        expected_refusals=len(all_controls),observed_refusals=sum(r['rejected'] for r in all_controls),
        alternative_recovery_refusals=sum(r['alternative_recovery_refused'] for r in cases),
        final_numeric_reports_matched=sum(r['final_numeric_report_matches'] for r in cases),
        total_lost_evaluated_jobs=sum(r['lost_evaluated_jobs'] for r in cases),
        total_infrastructure_unknown_attempts=sum(r['infra_unknown_attempts'] for r in cases),
        elapsed_seconds=time.perf_counter()-began,
        source_hashes={name:sha(path) for name,path in source_paths.items()},
        specifications_sha256=sha(output/'specification.json'),
        limitations=specification['no_claims'],
        comparator='Same selected event IDs and independent golden oracle under uninterrupted execution; not a claim that general SQLite or existing FI managers lack durability.',
        outputs={p.relative_to(output).as_posix():sha(p) for p in output.iterdir() if p.is_file()})
    require(receipt['source_hashes']==initial_source_hashes,'Source changed during study')
    write(output/'receipt.json',receipt)
    write(output/'artifact_manifest.json',{p.relative_to(output).as_posix():sha(p) for p in output.rglob('*') if p.is_file() and p.name!='artifact_manifest.json'})
    print(json.dumps({k:receipt[k] for k in ['actual_killed_processes','final_label_comparisons','final_label_disagreements','observed_refusals','elapsed_seconds']}),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command',required=True)
    run=sub.add_parser('run');run.add_argument('--output',type=Path,required=True);run.add_argument('--seeds',type=int,default=10);run.add_argument('--sample-size',type=int,default=64)
    run.add_argument('--replay-recovery-seeds',type=Path,help='Use a recorded recovery_seed_manifest.json to reproduce selected recovery IDs')
    child=sub.add_parser('_worker');child.add_argument('--circuit',required=True);child.add_argument('--plan',type=Path,required=True);child.add_argument('--database',type=Path,required=True);child.add_argument('--session',required=True)
    child.add_argument('--barrier',choices=['none']+STAGES,default='none');child.add_argument('--target-index',type=int,default=0);child.add_argument('--recovery',action='store_true')
    arguments=parser.parse_args()
    if arguments.command=='run':
        if arguments.seeds<1 or arguments.sample_size<32: parser.error('Use positive seeds and sample-size >=32')
        study(arguments)
    else: worker(arguments)

"""Verify frozen execution artifacts and compare actual labels to census post hoc.

The execution workers never read census outcomes. This separate checker reads
them only after execution. It checks payloads, state accounting, hashes and
replay agreement; it does not claim independent human reproduction or establish
physical validity of the declared Boolean fault model.
"""
import argparse
import csv
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import random
import sqlite3

ROOT = Path(__file__).resolve().parent


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def rows(path):
    with Path(path).open(newline='', encoding='utf-8') as handle:
        return list(csv.DictReader(handle))


def keyed(data, fields, expected, description):
    result={}
    for row in data:
        key=tuple(str(row[field]) for field in fields)
        require(key not in result, 'Duplicate '+description+' key: '+str(key))
        result[key]=row
    require(set(result)==expected, 'Missing or extra '+description+' keys')
    return result


def validate_recovery_phase(initial, current, recovery, worker):
    before={r['event_id']:r['outcome'] for r in initial['records']}
    after={r['event_id']:r['outcome'] for r in current['records']}
    selected=set(recovery['selected_ids'])
    require(len(before)==len(initial['records']) and len(after)==len(current['records']), 'Duplicate snapshot event')
    require(not (set(before)&selected), 'Recovery includes an already observed event')
    require(set(after)==set(before)|selected, 'Recovery phase has missing or extra revelations')
    require(all(after[event]==outcome for event,outcome in before.items()), 'Recovery changed an initial verdict')
    require(worker['executed_jobs']==worker['committed_jobs']==len(selected)==recovery['recovery_size'],
            'Recovery worker job counts differ from registered sample')


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()


def verify(run):
    run = run.resolve()
    manifest = read(run/'artifact_manifest.json')
    for name, expected in manifest.items():
        path = (run/name).resolve()
        require(path.is_relative_to(run), 'Artifact path escapes run directory')
        require(sha(path) == expected, 'Artifact digest mismatch: '+name)
    actual = {p.relative_to(run).as_posix() for p in run.rglob('*') if p.is_file()}
    require(actual == set(manifest)|{'artifact_manifest.json'}, 'Unmanifested or missing run files')
    truth = {}; census_hashes = {}
    for case in read(ROOT/'results/census_summary.json')['cases']:
        name = case['design']; path = ROOT/case['event_file']
        require(sha(path) == case['event_sha256'], 'Frozen census checksum mismatch')
        census_hashes[name] = case['event_sha256']
        with gzip.open(path, 'rt', newline='', encoding='utf-8') as handle:
            for row in csv.DictReader(handle):
                event = f"{name}:site{int(row['site_id']):04d}:stim{int(row['stimulus']):03d}"
                truth[event] = dict(outcome='fail' if row['failed']=='1' else 'pass',
                    payload=dict(circuit=name,site_id=int(row['site_id']),stimulus=int(row['stimulus']),
                        golden_output=int(row['golden_output']),faulted_output=int(row['faulted_output'])))
    clean = rows(run/'clean_labels.csv')
    for row in clean:
        require(row['outcome'] == truth[row['event_id']]['outcome'], 'Clean worker/census verdict disagreement')
    cases = rows(run/'execution_cases.csv'); seeds = read(run/'recovery_seed_manifest.json');receipt=read(run/'receipt.json')
    specification=read(run/'specification.json');n=specification['sample_size']
    protocol=specification.get('execution_protocol','faultestimand.execution.v1')
    require(protocol in {'faultestimand.execution.v1','faultestimand.execution.v2'},'Unsupported execution protocol')
    current=protocol=='faultestimand.execution.v2'
    if current:require(receipt.get('execution_protocol')==protocol,'Receipt execution protocol differs')
    expected_cases={(c,str(r),s) for c in specification['circuits'] for r in range(specification['seeds']) for s in specification['stages']}
    case_index=keyed(cases,['circuit','replicate','stage'],expected_cases,'case')
    expected_workers={key+(phase,) for key in expected_cases for phase in ['killed','recovery','resume','idempotent_resume']}
    expected_workers|={(c,str(r),'clean','uninterrupted') for c in specification['circuits'] for r in range(specification['seeds'])}
    worker_rows=[json.loads(line) for line in (run/'worker_runs.jsonl').read_text(encoding='utf-8').splitlines()]
    worker_index=keyed(worker_rows,['circuit','replicate','stage','phase'],expected_workers,'worker')
    plans={};database_plans={}
    for circuit in specification['circuits']:
        for replicate in range(specification['seeds']):
            stem=f'{circuit}_s{replicate:02d}'
            with gzip.open(run/'plans'/f'{stem}.json.gz','rt',encoding='utf-8') as handle:plan=json.load(handle)
            require(digest({k:v for k,v in plan.items() if k!='plan_sha256'})==plan['plan_sha256'],'Plan digest mismatch')
            require(plan['sample_size']==n and plan['selected_ids']==random.Random(plan['seed']).sample(sorted(plan['population_ids']),n),
                    'Saved original selection does not replay')
            require(set(plan['population_ids'])=={event for event in truth if event.startswith(circuit+':')},'Plan/census population differs')
            plans[(circuit,str(replicate))]=plan
            for suffix in ['clean']+specification['stages']:database_plans[f'{stem}_{suffix}.sqlite']=plan
    require({p.name for p in (run/'ledgers').glob('*.sqlite')}==set(database_plans),'Missing or extra database')
    expected_clean={(c,str(r),event) for (c,r),plan in plans.items() for event in plan['selected_ids']}
    keyed(clean,['circuit','replicate','event_id'],expected_clean,'clean label')
    payload_checks = 0; databases = 0;database_bindings={}
    for database in sorted((run/'ledgers').glob('*.sqlite')):
        connection = sqlite3.connect('file:'+database.as_posix()+'?mode=ro', uri=True)
        try:
            event_rows = connection.execute('SELECT event_id,verdict,payload FROM events').fetchall()
            plan=database_plans[database.name]
            require(len(event_rows)==n and {row[0] for row in event_rows}==set(plan['selected_ids']), 'Database selected frame differs')
            metadata=dict(connection.execute('SELECT key,value FROM metadata'))
            require(metadata['schema']==('faultestimand.sqlite.v2' if current else 'faultestimand.sqlite.v1'),
                    'Ledger schema differs from execution protocol')
            require(metadata['plan_sha256']==plan['plan_sha256'] and metadata['endpoint_sha256']==digest(plan['endpoint']),
                    'Database bound to a different plan or endpoint')
            execution=json.loads(metadata['execution_binding'])
            require(digest(execution)==metadata['execution_sha256'],'Stored execution digest differs')
            require(execution['netlist_sha256']==json.loads(plan['endpoint'])['netlist_sha256'] and
                    execution['scalar_worker_sha256']==receipt['source_hashes']['campaign_worker.py'] and
                    execution['oracle_engine_sha256']==receipt['source_hashes']['run_census.py'],
                    'Stored evaluator binding differs from recorded execution sources')
            if 'semantic_driver_sha256' in execution:
                require(execution['semantic_driver_sha256']==receipt['source_hashes']['interruption_study.py'],
                        'Stored driver binding differs from recorded execution source')
            database_bindings[database.stem]=metadata['execution_sha256']
            for event, verdict, payload in event_rows:
                require(verdict==truth[event]['outcome'], 'Database/census verdict disagreement')
                require(json.loads(payload)==truth[event]['payload'], 'Scalar/census full output disagreement')
                payload_checks += 1
            orphan = int(database.stem.endswith(('_after_begin','_before_commit')))
            states = dict(connection.execute('SELECT state,COUNT(*) FROM attempts GROUP BY state'))
            require(sum(states.values())==n+orphan, 'Unexpected attempt count')
            require(states.get('infrastructure_unknown',0)==orphan and not states.get('running',0),
                    'Unexpected final attempt states')
            adjudications=connection.execute('''SELECT e.event_id,e.verdict,e.payload,
                a.event_id,a.state,a.payload FROM events AS e LEFT JOIN attempts AS a
                ON a.attempt_id=e.committed_attempt''').fetchall()
            require(all(event==attempt_event and state=='verified_'+verdict and payload==attempt_payload
                        for event,verdict,payload,attempt_event,state,attempt_payload in adjudications),
                    'Committed event and attempt adjudications differ')
            require(connection.execute('SELECT COUNT(*) FROM transitions').fetchone()[0]==2*n+2*orphan,
                    'Unexpected transition count or duplicate commit transition')
            require(connection.execute('PRAGMA integrity_check').fetchone()[0]=='ok', 'SQLite integrity check failed')
        finally:
            connection.close()
        databases += 1
    for row in cases:
        stage=row['stage']; k=int(row['target_index']); stem=f"{row['circuit']}_s{int(row['replicate']):02d}_{stage}"
        key=(row['circuit'],str(row['replicate']),stage)
        plan=plans[key[:2]];killed=worker_index[key+('killed',)]
        require(killed['status']=='barrier_ready' and killed['exit_code']!=0 and killed['index']==k,
                'Kill row lacks the matching barrier/exit receipt')
        require(killed['target_id']==plan['selected_ids'][k] and str(killed['worker_pid'])==row['worker_pid'] and
                str(killed['popen_pid'])==row['popen_pid'],'Case is joined to a different killed process or target')
        require(int(row['evaluated_before_kill'])==killed['evaluated_jobs'] and int(row['durable_at_kill'])==killed['committed_jobs'],
                'Kill progress receipt differs from case export')
        state=read(run/'snapshots'/f'{stem}_postkill_state.json')
        expected={'before_begin':[k,0,k],'after_begin':[k,1,k],
                  'before_commit':[k,1,k+1],'after_commit':[k+1,0,k+1]}[stage]
        require(state['actual']==expected and state['expected']==expected, 'Wrong durable barrier state')
        require(row['pid_verified']=='1' and row['stage_state_verified']=='1' and row['worker_pid']==row['popen_pid'],
                'Actual killed worker identity was not verified')
        initial=read(run/'snapshots'/f'{stem}_initial.json')
        after=read(run/'snapshots'/f'{stem}_after_recovery.json')
        final=read(run/'snapshots'/f'{stem}_final.json')
        recovery=read(run/'snapshots'/f'{stem}_recovery_plan.json')
        validate_recovery_phase(initial,after,recovery,worker_index[key+('recovery',)])
        initial_ids={r['event_id'] for r in initial['records']}
        require(initial_ids==set(plan['selected_ids'][:int(row['durable_at_kill'])]),'Initial reveal set differs from stopped prefix')
        require({r['event_id'] for r in final['records']}==set(plan['selected_ids']),'Final snapshot frame differs')
        for envelope in [initial,after,final]:
            require(envelope['plan_sha256']==plan['plan_sha256'] and envelope['endpoint_sha256']==digest(plan['endpoint']),
                    'Snapshot provenance differs from plan')
            require(envelope['execution_sha256']==database_bindings[stem],'Snapshot bound to a different execution engine')
            require(envelope['snapshot_sha256']==digest(envelope['records']) and
                    envelope['envelope_sha256']==digest({k:v for k,v in envelope.items() if k!='envelope_sha256'}),
                    'Snapshot digest mismatch')
            for result in envelope['records']:require(result['outcome']==truth[result['event_id']]['outcome'],'Snapshot/census label disagreement')
        require(worker_index[key+('resume',)]['executed_jobs']==n-len(after['records']), 'Resume job count differs')
        require(worker_index[key+('idempotent_resume',)]['executed_jobs']==0,'Repeated resume did work')
        seed=seeds[stem]
        require(seed['initial_snapshot_sha256']==initial['snapshot_sha256'], 'Seed bound to wrong snapshot')
        require(seed['seed']==recovery['seed'], 'Recovery seed receipt mismatch')
        require(random.Random(seed['seed']).sample(sorted(recovery['frozen_unknown_ids']),recovery['recovery_size'])==recovery['selected_ids'],
                'Recorded recovery IDs do not replay')
        if current:
            registration=read(run/'snapshots'/f'{stem}_registration.json')
            expected=dict(schema='faultestimand.registration.v1',ledger_schema='faultestimand.sqlite.v2',
                plan_sha256=plan['plan_sha256'],endpoint_sha256=initial['endpoint_sha256'],
                execution_sha256=initial['execution_sha256'],initial_envelope_sha256=initial['envelope_sha256'],
                snapshot_sha256=initial['snapshot_sha256'],recovery_sha256=recovery['recovery_sha256'])
            require(all(registration.get(k)==v for k,v in expected.items()),'Registered recovery binding differs')
            require(registration['registration_sha256']==row['registration_sha256']==
                    digest({k:v for k,v in registration.items() if k!='registration_sha256'}),
                    'Registration receipt digest differs')
            require(seed.get('initial_envelope_sha256')==initial['envelope_sha256'] and
                    seed.get('parent_plan_sha256')==plan['plan_sha256'] and
                    seed.get('execution_sha256')==initial['execution_sha256'] and
                    seed.get('recovery_sha256')==recovery['recovery_sha256'],'Replay seed provenance differs')
    require(all(row['worker_pid']==row['popen_pid'] for row in worker_rows), 'Worker launch identity mismatch')
    if current:
        require(all(row.get('identity_handshake_verified') is True and row['identity_pid']==row['popen_pid'] and
                    row['optimization_level']==row['child_optimization_level'] for row in worker_rows),
                'Early identity or optimization receipt differs')
    require(all(row['exit_code']==0 and row['status']=='complete' for row in worker_rows if row['phase']!='killed'), 'Incomplete normal worker')
    controls=rows(run/'negative_controls.csv')
    names=['foreign_event','conflicting_duplicate','ambiguous_timeout','changed_payload','stale_endpoint','stale_engine','same_ids_wrong_endpoint_snapshot']
    expected_controls={(c,str(r),name) for c in specification['circuits'] for r in range(specification['seeds']) for name in names}
    keyed(controls,['circuit','replicate','control'],expected_controls,'negative control')
    require(all(int(row['rejected'])==1 for row in controls), 'Accepted negative control')
    require(len(cases)==receipt['actual_killed_processes'], 'Kill receipt count mismatch')
    return dict(run=run.name,execution_protocol=protocol,artifact_files_verified=len(manifest),databases_verified=databases,
        clean_label_checks=len(clean),database_verdict_and_full_output_checks=payload_checks,
        corrected_process_kill_cases=len(cases),worker_receipts=len(worker_rows),
        exact_case_grid_verified=True,exact_phase_reveal_sets_verified=True,
        census_sha256=census_hashes,run_manifest_sha256=sha(run/'artifact_manifest.json'),
        scope='Post hoc scalar execution versus frozen bit-sliced census; repeated events are not independent observations',
        mismatches=0)


def compare(first, second):
    ignored={'worker_pid','popen_pid','ledger_sha256','kill_wall_seconds','recovery_wall_seconds','resume_wall_seconds'}
    for name in ['clean_labels.csv','inference_snapshots.csv','execution_cases.csv']:
        def logical(directory):
            return [{k:v for k,v in row.items() if k not in ignored} for row in rows(directory/name)]
        require(logical(first)==logical(second), 'Replayed logical output differs: '+name)
    originals=sorted((first/'snapshots').glob('*_recovery_plan.json'))
    for path in originals:
        require(read(path)==read(second/'snapshots'/path.name), 'Replayed recovery plan differs')
    return dict(reference=first.name,replay=second.name,logical_tables_matched=3,
        recovery_plans_matched=len(originals),
        excluded='PIDs, timestamps, elapsed times, binary database bytes and attempt-log identities')


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',type=Path,required=True)
    parser.add_argument('--compare',type=Path,help='Optional second run with identical recorded recovery draws')
    parser.add_argument('--output',type=Path,help='Optional report outside the frozen run directories')
    args=parser.parse_args()
    report=dict(created_utc=datetime.now(timezone.utc).isoformat(),verifier_sha256=sha(__file__),
        verification=verify(args.run))
    if args.compare:
        report['second_verification']=verify(args.compare)
        report['logical_replay']=compare(args.run,args.compare)
    encoded=json.dumps(report,indent=2)+'\n'
    if args.output:
        require(not args.output.resolve().is_relative_to(args.run.resolve()),'Report must not modify the frozen run')
        if args.compare:
            require(not args.output.resolve().is_relative_to(args.compare.resolve()),'Report must not modify the frozen replay')
        args.output.write_text(encoded,encoding='utf-8')
    print(encoded)

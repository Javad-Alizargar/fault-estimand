"""Installed-wheel developer reproduction; not an unfamiliar-human usability study.

Run with a fresh environment's Python and -I. The repository supplies the licensed
census and example; imports must resolve to the installed wheel, not src/.
"""
import argparse
import csv
from datetime import datetime,timezone
import gzip
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import sqlite3
import subprocess
import sys
import zipfile

import faultestimand
from faultestimand.campaign import make_plan,make_recovery_plan
from faultestimand.ledger import CampaignLedger,analyze_snapshot,analyze_recovery_snapshots


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def save(path,value):path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')
def read(path):return json.loads(path.read_text(encoding='utf-8'))


def run(repo,wheel,output,receipt):
    if output.exists() or receipt.exists():raise FileExistsError('Use fresh output and receipt paths')
    output.mkdir(parents=True)
    package=Path(faultestimand.__file__).resolve()
    if repo.resolve() in package.parents:raise AssertionError('Source checkout import would not test installation')
    if Path(sys.prefix).resolve() not in package.parents:raise AssertionError('Not imported from this virtual environment')
    meta=importlib.metadata.version('faultestimand')
    if meta!=faultestimand.__version__:raise AssertionError('Distribution and package version differ')
    commands=[]
    replacements=[(str(repo.resolve()),'<REPO>'),(str(output.resolve()),'<RUN>'),
                  (str(Path(sys.prefix).resolve()),'<VENV>'),(str(wheel.resolve()),'<WHEEL>')]
    def sanitize(value):
        for original,placeholder in replacements:value=value.replace(original,placeholder)
        return value
    def command(args,expected=0):
        proc=subprocess.run([str(x) for x in args],cwd=output,text=True,capture_output=True)
        commands.append(dict(argv=[sanitize(str(x)) for x in args],working_directory='<RUN>',
                             expected_exit=expected,actual_exit=proc.returncode,
                             stdout_sha256=hashlib.sha256(proc.stdout.encode()).hexdigest(),
                             stderr=sanitize(proc.stderr.strip())))
        if proc.returncode!=expected:raise AssertionError((commands[-1],sanitize(proc.stdout)))
        return proc.stdout
    command([sys.executable,'-m','pip','check'])
    example_stdout=command([sys.executable,'-I',repo/'examples/quickstart.py'])
    if '"fixture": "synthetic"' not in example_stdout or '"status": "refused"' not in example_stdout:
        raise AssertionError('Bundled example did not demonstrate expected synthetic/refusal behavior')
    census=repo/'pilot/results/priority8_events.csv.gz'
    with gzip.open(census,'rt',encoding='utf-8',newline='') as stream:
        population=list(csv.DictReader(stream))
    def identifier(row):return f"priority8:site={row['site_id']}:stimulus={row['stimulus']}"
    lookup={identifier(row):row for row in population}
    frame=list(lookup)
    if len(frame)!=9216:raise AssertionError('Unexpected census population size')
    endpoint='Frozen priority8 logical census: faulted 12-bit output differs from mathematical golden output'
    save(output/'frame.json',frame)
    cli=Path(sys.executable).parent/('faultestimand.exe' if sys.platform=='win32' else 'faultestimand')
    command([cli,'plan',output/'frame.json','--size','64','--seed','42','--endpoint',endpoint,'--output',output/'plan.json'])
    plan=read(output/'plan.json')
    def verdict(event):return dict(event_id=event,outcome='fail' if lookup[event]['failed']=='1' else 'pass')
    initial=[verdict(x) for x in plan['selected_ids'][:12]]
    save(output/'initial.json',initial)
    command([cli,'analyze',output/'plan.json',output/'initial.json','--output',output/'initial_report.json'])
    initial_report=read(output/'initial_report.json')
    expected_failures=sum(x['outcome']=='fail' for x in initial)
    if initial_report['counts']!={'failures':expected_failures,'passes':12-expected_failures,'unresolved':52}:
        raise AssertionError('Imported census record counts differ')
    save(output/'foreign.json',[dict(event_id='not-selected',outcome='pass')])
    command([cli,'analyze',output/'plan.json',output/'foreign.json','--output',output/'foreign_report.json'],2)
    save(output/'ambiguous.json',[dict(event_id=plan['selected_ids'][0],outcome='timeout')])
    command([cli,'analyze',output/'plan.json',output/'ambiguous.json','--output',output/'ambiguous_report.json'],2)
    command([cli,'recover-plan',output/'plan.json',output/'initial.json','--size','16','--seed','7919','--output',output/'recovery.json'])
    recovery=read(output/'recovery.json')
    recovered=[verdict(x) for x in recovery['selected_ids']]
    save(output/'recovered.json',recovered)
    command([cli,'recover-analyze',output/'plan.json',output/'initial.json',output/'recovery.json',output/'recovered.json','--output',output/'recovery_report.json'])
    recovery_report=read(output/'recovery_report.json')

    binding=dict(census_sha256=sha(census),source='Frozen licensed priority8 logical census',
                 importer_version='reproduction-smoke-v02',mode='historical-label-import-not-fresh-execution')
    refusals=[]
    def refuse(name,call):
        try:call()
        except ValueError as exc:refusals.append(dict(probe=name,reason=str(exc)))
        else:raise AssertionError('Expected refusal: '+name)
    with CampaignLedger(output/'imported.sqlite',plan,binding) as ledger:
        def record(row,index):
            event=row['event_id'];source=lookup[event];attempt=f'import-{index}'
            payload=dict(source_sha256=sha(census),golden_output=int(source['golden_output']),faulted_output=int(source['faulted_output']))
            ledger.begin_attempt(event,attempt)
            ledger.commit_verdict(attempt,row['outcome'],payload)
            return attempt,payload
        attempts=[record(row,index) for index,row in enumerate(initial)]
        first=ledger.freeze_snapshot()
        bound_initial=analyze_snapshot(plan,first,binding)
        if bound_initial['counts']!=initial_report['counts'] or bound_initial['population_failure_total_limits']!=initial_report['population_failure_total_limits']:
            raise AssertionError('Bound and generic initial reports disagree')
        before=ledger.stats()
        attempt,payload=attempts[0]
        duplicate=ledger.commit_verdict(attempt,initial[0]['outcome'],payload)
        after=ledger.stats()
        if duplicate['status']!='idempotent' or before!=after:raise AssertionError('Identical retry changed counts')
        refuse('foreign event ID',lambda:ledger.begin_attempt('not-selected','foreign-attempt'))
        changed=make_plan(frame,64,42,'Changed endpoint, same selected identities')
        if changed['selected_ids']!=plan['selected_ids']:raise AssertionError('Context probe changed identities')
        refuse('same IDs but wrong endpoint',lambda:analyze_snapshot(changed,first,binding))
        refuse('same IDs but wrong execution binding',lambda:analyze_snapshot(plan,first,dict(binding,importer_version='changed')))
        ledger.register_recovery(first['records'],recovery)
        registration=ledger.export_registration()
        for index,row in enumerate(recovered,12):record(row,index)
        final=ledger.export_snapshot()
        refuse('missing registered-recovery receipt',lambda:analyze_recovery_snapshots(plan,first,recovery,final,binding))
        refuse('mismatched registered-recovery receipt',lambda:analyze_recovery_snapshots(
            plan,first,recovery,final,binding,registration=dict(registration,recovery_sha256='changed')))
        bound_final=analyze_recovery_snapshots(plan,first,recovery,final,binding,registration=registration)
        convenience=ledger.analyze_registered_recovery(first,final)
        if convenience!=bound_final:raise AssertionError('Convenience and transferred registered reports differ')
        if bound_final['population_failure_total_limits']!=recovery_report['population_failure_total_limits']:
            raise AssertionError('Bound and CLI recovery interval differs')
        stats=ledger.stats()
    with CampaignLedger(output/'stale-registration.sqlite',plan,binding) as stale:
        stale.begin_attempt(initial[0]['event_id'],'first')
        stale.commit_verdict('first',initial[0]['outcome'],{'source':'historical census import'})
        frozen=stale.freeze_snapshot()
        old_recovery=make_recovery_plan(plan,frozen['records'],16,7919)
        stale.begin_attempt(initial[1]['event_id'],'second')
        stale.commit_verdict('second',initial[1]['outcome'],{'source':'historical census import'})
        refuse('stale snapshot at first recovery registration',lambda:stale.register_recovery(frozen['records'],old_recovery))
    installed_hashes={p.name:sha(p) for p in package.parent.glob('*.py')}
    source_hashes={p.name:sha(p) for p in (repo/'src/faultestimand').glob('*.py')}
    if installed_hashes!=source_hashes:raise AssertionError('Installed Python source differs from checkout snapshot')
    with zipfile.ZipFile(wheel) as archive:
        wheel_sources={Path(name).name:hashlib.sha256(archive.read(name)).hexdigest()
                       for name in archive.namelist() if name.startswith('faultestimand/') and name.endswith('.py')}
    if wheel_sources!=installed_hashes:raise AssertionError('Wheel source differs from installed package')
    result=dict(schema='faultestimand.installed_reproduction.v02',status='pass',completed_utc=datetime.now(timezone.utc).isoformat(),
                evaluator='AI developer subagent with repository and API assistance; not unfamiliar human usability evidence',
                environment=dict(python=platform.python_version(),platform=platform.platform(),sqlite=sqlite3.sqlite_version,
                                 package_metadata_version=meta,package_attribute_version=faultestimand.__version__,
                                 packages={name:importlib.metadata.version(name) for name in ['pip','setuptools','wheel','faultestimand']},
                                 isolated_import=True,package_location='<VENV>/'+package.relative_to(Path(sys.prefix).resolve()).as_posix()),
                source_state=dict(base_commit=subprocess.check_output(['git','-C',str(repo),'rev-parse','HEAD'],text=True).strip(),
                                  qualification='Working tree snapshot; base commit alone does not identify v02 changes',
                                  python_source_sha256=source_hashes,pyproject_sha256=sha(repo/'pyproject.toml'),
                                  bundled_example_sha256=sha(repo/'examples/quickstart.py'),census_sha256=sha(census)),
                wheel=dict(filename=wheel.name,sha256=sha(wheel),bytes=wheel.stat().st_size,installed_sources_match=True),
                protocol=dict(fixed_original_sample=64,seed=42,initial_imported_labels=12,recovery_size=16,recovery_seed=7919,
                              census_population=9216,method='Import existing census labels, not new RTL execution or new statistical coverage experiment'),
                commands=commands,results=dict(bundled_example='executed; synthetic example and refusal present',
                    initial_counts=initial_report['counts'],initial_limits=initial_report['population_failure_total_limits'],
                    recovery_limits=recovery_report['population_failure_total_limits'],
                    cli_refusals=[read(output/'foreign_report.json'),read(output/'ambiguous_report.json')],
                    bound_snapshot_refusals=refusals,ledger_stats=stats,duplicate='idempotent; state unchanged',
                    registered_recovery='Explicit registration receipt and ledger convenience API agree; missing/mismatched receipts and stale first registration refused',
                    interpretation='Unresolved original IDs stay in n=64. Initial97.5 and combined recovery95 are different reserved stages, not interchangeable empirical success rates.'),
                assistance_and_difficulties=[
                    'Evaluator had already inspected documentation and ledger API and was involved in numerical review; this is assisted developer reproduction.',
                    'An earlier alpha1 preparation found inconsistent package version metadata, corrected before its build. This alpha2 exercise uses the newly hardened ledger and matching distribution/package metadata.',
                    'After alpha2 added registered-recovery receipts, the evaluator consulted its API and updated this driver to supply the exported receipt and check the convenience method; the alpha1 driver would not exercise the required new path.',
                    'Existing CSV census rows required an explicit adapter from site/stimulus IDs and failed flag to event_id/outcome records; no claim of a native arbitrary CSV importer.',
                    'Bundled example and census come from the checkout; the wheel installs the library and CLI, not the entire research dataset.',
                    'All expected refusal commands return exit code2 and JSON diagnostics; these were planned probes, not unexpected installation failures.'],
                limitations=['Single Windows/Python environment; not cross-platform installation coverage.',
                             'No human task time, ease-of-use, adoption or decision-quality measurement.',
                             'Historical-label import does not validate the physical model or the local process-kill experiment.',
                             'Source-hash match and declared bindings do not authenticate a maliciously altered oracle.'],
                script_sha256=sha(Path(__file__)))
    save(receipt,result)
    print(json.dumps(dict(status='pass',commands=len(commands),initial_counts=initial_report['counts'],
                          initial_limits=initial_report['population_failure_total_limits'],
                          recovery_limits=recovery_report['population_failure_total_limits'],bound_refusals=len(refusals))))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo',type=Path,required=True)
    parser.add_argument('--wheel',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--receipt',type=Path,required=True)
    args=parser.parse_args()
    run(args.repo.resolve(),args.wheel.resolve(),args.output.resolve(),args.receipt.resolve())

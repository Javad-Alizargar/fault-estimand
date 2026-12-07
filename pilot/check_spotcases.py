"""Check selected faulted cases with the separate Yosys evaluation engine.

These checks use structural Verilog exported from the primitive graph, with a
single explicit output inversion. They test propagation/evaluator agreement;
they are not an independent physical fault model or exhaustive second simulator.
"""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,re,subprocess,time,sys,shutil

ROOT=Path(__file__).resolve().parent
TOOL=Path(sys.executable).with_name('yowasp-yosys.exe' if sys.platform=='win32' else 'yowasp-yosys')
if not TOOL.exists(): TOOL=Path(shutil.which('yowasp-yosys') or 'yowasp-yosys')
cases=json.loads((ROOT/'results/spotcheck_cases.json').read_text())
script='read_verilog "generated/spotchecks.v"\nproc\nopt\n'
for case in cases:
    script+=f'eval -set input_word {case["stimulus"]} -show output_word {case["module"]}\n'
path=ROOT/'generated/spotchecks.ys';path.write_text(script,encoding='utf-8')
start=time.perf_counter()
run=subprocess.run([str(TOOL),'-Q','-T','-s','generated/spotchecks.ys'],capture_output=True,text=True,cwd=ROOT,timeout=300)
log=run.stdout+run.stderr
(ROOT/'results/yosys_spotchecks.log').write_text(log,encoding='utf-8')
if run.returncode: raise RuntimeError('Yosys spot checks failed; see saved log')
matches=re.findall(r"Eval result: \\output_word = (\d+)'([01xz]+)\.",log)
if len(matches)!=len(cases): raise RuntimeError(f'Expected{len(cases)} parsed results; received{len(matches)}')
for case,(width,bits) in zip(cases,matches):
    if set(bits)-{'0','1'}: raise RuntimeError('Unknown in external evaluator output')
    case['yosys_result']=int(bits,2)
    case['match']=case['yosys_result']==case['expected']
receipt={'utc':datetime.now(timezone.utc).isoformat(),'command':['yowasp-yosys','-Q','-T','-s','generated/spotchecks.ys'],
    'elapsed_seconds':time.perf_counter()-start,'cases':cases,'all_match':all(c['match'] for c in cases),
    'check_scope':'Separate Yosys evaluator of exported structural fault netlists; deterministic representatives of every primitive type plus final site. Not exhaustive fault re-evaluation.',
    'script_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
    'structural_verilog_sha256':hashlib.sha256((ROOT/'generated/spotchecks.v').read_bytes()).hexdigest()}
(ROOT/'results/yosys_spotcheck_receipt.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
print(json.dumps({'cases':len(cases),'all_match':receipt['all_match'],'elapsed_seconds':receipt['elapsed_seconds']}))
if not receipt['all_match']: raise SystemExit(1)

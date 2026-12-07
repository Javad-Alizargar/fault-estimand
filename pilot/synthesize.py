"""Produce pinned primitive netlists for the bounded logical-fault pilot."""
from pathlib import Path
from datetime import datetime,timezone
import subprocess,json,hashlib,sys,time,importlib.metadata,shutil
ROOT=Path(__file__).resolve().parent
TOOL=Path(sys.executable).with_name('yowasp-yosys.exe' if sys.platform=='win32' else 'yowasp-yosys')
if not TOOL.exists(): TOOL=Path(shutil.which('yowasp-yosys') or 'yowasp-yosys')
assert importlib.metadata.version('yowasp-yosys')=='0.71.0.0.post1285', 'Install pinned requirements.txt'
cases=[('priority8','rtl/vendor/verilog-axis/priority_encoder.v','rtl/priority8.v'),
       ('aes_byte','rtl/vendor/aes/aes_sbox.v','rtl/aes_byte.v')]
(ROOT/'generated').mkdir(exist_ok=True)
(ROOT/'results').mkdir(exist_ok=True)
records=[]
for name,source,wrapper in cases:
    out=ROOT/'generated'/f'{name}.json'
    script=f'read_verilog "{source}" "{wrapper}"; hierarchy -top {name}; proc; flatten; opt; techmap; opt; abc -g simple; clean; write_json "generated/{name}.json"'
    (ROOT/'generated'/f'{name}.ys').write_text(script+'\n',encoding='utf-8')
    start=time.perf_counter()
    result=subprocess.run([str(TOOL),'-Q','-T','-p',script],capture_output=True,text=True,timeout=300,cwd=ROOT)
    (ROOT/'generated'/f'{name}_synthesis.log').write_text(result.stdout+result.stderr,encoding='utf-8')
    if result.returncode: raise RuntimeError(f'{name} synthesis failed: inspect saved log')
    data=json.loads(out.read_text()); module=data['modules'][name]
    files=[ROOT/source,ROOT/wrapper,out]
    records.append({'design':name,'tool':'yowasp-yosys','tool_package':importlib.metadata.version('yowasp-yosys'),
        'creator':data.get('creator'),'utc':datetime.now(timezone.utc).isoformat(),
        'elapsed_seconds':time.perf_counter()-start,'command':[str(TOOL),'-Q','-T','-p',script],
        'cells':len(module['cells']),'cell_types':sorted({c['type'] for c in module['cells'].values()}),
        'files':[{'path':p.relative_to(ROOT).as_posix(),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size} for p in files]})
    records[-1]['command'][0]='yowasp-yosys'
    (ROOT/'results'/'synthesis_manifest.json').write_text(json.dumps(records,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:records[-1][k] for k in ['design','cells','cell_types','elapsed_seconds']}),flush=True)

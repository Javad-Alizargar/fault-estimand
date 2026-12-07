"""Exhaustive static primitive-output-inversion pilot from real licensed RTL.

The pure Python evaluator is bit-sliced across all 256 eight-bit stimuli.
It supports only the enumerated two-state combinational primitives. No timing,
radiation, FPGA configuration bit or sequential state claim is made.
"""
from pathlib import Path
from datetime import datetime,timezone
import csv,gzip,hashlib,io,json,platform,sys,time

ROOT=Path(__file__).resolve().parent
MASK=(1<<256)-1
SUPPORTED={'$_NOT_','$_AND_','$_OR_','$_XOR_','$_MUX_'}

def gf_mul(a,b):
    result=0
    for _ in range(8):
        if b&1: result^=a
        a=((a<<1)^ (0x11b if a&0x80 else 0))&255
        b>>=1
    return result

def aes_oracle(value):
    # Multiplicative inverse in GF(2^8), followed by the AES affine transform.
    inverse=1; power=value; exponent=254
    while exponent:
        if exponent&1: inverse=gf_mul(inverse,power)
        power=gf_mul(power,power); exponent>>=1
    if value==0: inverse=0
    result=inverse^0x63
    for shift in range(1,5):
        result^=((inverse<<shift)|(inverse>>(8-shift)))&255
    return result

def priority_oracle(value):
    if not value: return 0
    highest=value.bit_length()-1
    return (1<<11)|(highest<<8)|(1<<highest)

def load_graph(name):
    path=ROOT/'generated'/f'{name}.json'
    doc=json.loads(path.read_text()); module=doc['modules'][name]
    inputs=module['ports']['input_word']['bits']; outputs=module['ports']['output_word']['bits']
    assert len(inputs)==8 and len(set(inputs))==8
    known=set(inputs)|{'0','1'}
    pending=[]; metadata=[]; drivers={}
    for cellname,cell in sorted(module['cells'].items()):
        if cell['type']=='$scopeinfo': metadata.append(cellname); continue
        if cell['type'] not in SUPPORTED: raise ValueError('Unsupported cell '+cell['type'])
        assert set(p for p,d in cell['port_directions'].items() if d=='output')=={'Y'}
        assert all(len(b)==1 for b in cell['connections'].values())
        con={k:v[0] for k,v in cell['connections'].items()}
        out=con['Y']; assert isinstance(out,int) and out not in drivers and out not in inputs
        drivers[out]=cellname
        pending.append({'cell_name':cellname,'type':cell['type'],'connections':con,'attributes':cell.get('attributes',{})})
    ordered=[]
    while pending:
        ready=[c for c in pending if all(bit in known for port,bit in c['connections'].items() if port!='Y')]
        if not ready: raise ValueError('Cycle, unknown or undriven net in graph')
        for cell in ready:
            cell['site_id']=len(ordered)
            ordered.append(cell); known.add(cell['connections']['Y']); pending.remove(cell)
    assert all(b in known for b in outputs)
    return {'name':name,'inputs':inputs,'outputs':outputs,'cells':ordered,'excluded_metadata_cells':metadata,
            'json_sha256':hashlib.sha256(path.read_bytes()).hexdigest()}

def evaluate(graph,fault_site=None):
    values={'0':0,'1':MASK}
    for position,bit in enumerate(graph['inputs']):
        values[bit]=sum(((stimulus>>position)&1)<<stimulus for stimulus in range(256))
    for cell in graph['cells']:
        conn=cell['connections']; a=values[conn['A']]; typ=cell['type']
        if typ=='$_NOT_': val=MASK^a
        else:
            b=values[conn['B']]
            if typ=='$_AND_': val=a&b
            elif typ=='$_OR_': val=a|b
            elif typ=='$_XOR_': val=a^b
            elif typ=='$_MUX_':
                select=values[conn['S']]; val=(a&(MASK^select))|(b&select)
            else: raise AssertionError(typ)
        if cell['site_id']==fault_site: val^=MASK
        values[conn['Y']]=val
    return [values[bit] for bit in graph['outputs']]

def to_words(bitvectors):
    return [sum(((bits>>stimulus)&1)<<position for position,bits in enumerate(bitvectors)) for stimulus in range(256)]

def verilog_expr(cell):
    c=cell['connections']
    def net(b): return f'n[{b}]' if isinstance(b,int) else "1'b"+b
    a=net(c['A']); typ=cell['type']
    if typ=='$_NOT_': return f'~{a}'
    b=net(c['B'])
    if typ=='$_MUX_': return f"({net(c['S'])} ? {b} : {a})"
    op={'$_AND_':'&','$_OR_':'|','$_XOR_':'^'}[typ]
    return f'({a} {op} {b})'

def emit_verilog(graph,site,module_name):
    nodes=[b for c in graph['cells'] for b in c['connections'].values() if isinstance(b,int)]+graph['inputs']
    lines=[f'module {module_name}(input wire [7:0] input_word, output wire [{len(graph["outputs"])-1}:0] output_word);',f'wire [{max(nodes)}:0] n;']
    lines += [f'assign n[{bit}] = input_word[{position}];' for position,bit in enumerate(graph['inputs'])]
    for cell in graph['cells']:
        expr=verilog_expr(cell)
        if cell['site_id']==site: expr=f'~({expr})'
        lines.append(f'assign n[{cell["connections"]["Y"]}] = {expr};')
    lines += [f'assign output_word[{position}] = '+(f'n[{bit}]' if isinstance(bit,int) else "1'b"+bit)+';' for position,bit in enumerate(graph['outputs'])]
    return '\n'.join(lines+['endmodule',''])

def main():
    reports=[]; spot_cases=[]; verilog=[]
    for name,oracle in [('priority8',priority_oracle),('aes_byte',aes_oracle)]:
        started=time.perf_counter(); graph=load_graph(name)
        golden_vectors=evaluate(graph); golden=to_words(golden_vectors)
        expected=[oracle(v) for v in range(256)]
        assert golden==expected, f'{name}: independent mathematical oracle mismatch'
        (ROOT/'results'/f'{name}_sites.json').write_text(json.dumps(graph,indent=2)+'\n',encoding='utf-8')
        (ROOT/'results'/f'{name}_golden.json').write_text(json.dumps({'design':name,'netlist_output':golden,'independent_oracle':expected},indent=2)+'\n',encoding='utf-8')
        chosen={}
        for cell in graph['cells']: chosen.setdefault(cell['type'],cell['site_id'])
        # First representative of each actual primitive type plus final gate.
        selected=set(chosen.values())|{graph['cells'][-1]['site_id']}
        outfile=ROOT/'results'/f'{name}_events.csv.gz'
        site_summaries=[]; failures=0
        with outfile.open('wb') as raw:
            with gzip.GzipFile(filename='',fileobj=raw,mode='wb',mtime=0) as zipped:
                with io.TextIOWrapper(zipped,encoding='utf-8',newline='') as out:
                    writer=csv.writer(out); writer.writerow(['design','site_id','stimulus','golden_output','faulted_output','failed'])
                    for cell in graph['cells']:
                        site=cell['site_id']; faulty_vectors=evaluate(graph,site); faulty=to_words(faulty_vectors)
                        failures_here=sum(a!=b for a,b in zip(golden,faulty)); failures+=failures_here
                        site_summaries.append({'site_id':site,'primitive_type':cell['type'],'failed':failures_here,'total':256})
                        writer.writerows((name,site,stim,golden[stim],faulty[stim],int(golden[stim]!=faulty[stim])) for stim in range(256))
                        if site in selected:
                            module_name=f'{name}_spot_{site}'
                            verilog.append(emit_verilog(graph,site,module_name))
                            candidates=[0,255]
                            candidates += [next((i for i in range(256) if faulty[i]!=golden[i]),0)]
                            candidates += [next((i for i in range(256) if faulty[i]==golden[i]),0)]
                            for stimulus in sorted(set(candidates)):
                                spot_cases.append({'design':name,'module':module_name,'site_id':site,'primitive_type':cell['type'],'stimulus':stimulus,'expected':faulty[stimulus],'golden':golden[stimulus]})
        report={'design':name,'primitive_sites':len(graph['cells']),'excluded_scope_metadata':len(graph['excluded_metadata_cells']),
            'stimuli':256,'population_size':256*len(graph['cells']),'failed_events':failures,
            'failure_fraction':failures/(256*len(graph['cells'])),'golden_oracle_agreement':256,
            'scope':'Static two-state primitive-output inversion in synthesized wrapper; no physical radiation, timing, configuration-bit or sequential claim.',
            'event_file':outfile.relative_to(ROOT).as_posix(),'event_sha256':hashlib.sha256(outfile.read_bytes()).hexdigest(),
            'runtime_seconds':time.perf_counter()-started,'site_summaries':site_summaries}
        reports.append(report); print(json.dumps({k:v for k,v in report.items() if k!='site_summaries'}),flush=True)
    (ROOT/'generated'/'spotchecks.v').write_text('\n'.join(verilog),encoding='utf-8')
    (ROOT/'results'/'spotcheck_cases.json').write_text(json.dumps(spot_cases,indent=2)+'\n',encoding='utf-8')
    summary={'utc':datetime.now(timezone.utc).isoformat(),'python':sys.version,'platform':platform.platform(),
             'method':'Exhaustive full Cartesian site x 8-bit stimulus enumeration using bit-sliced combinational evaluation; independent mathematical golden oracles.',
             'fault_model':'Invert the Boolean output of exactly one retained primitive for one settled combinational input evaluation; all output fanout sees the inversion.',
             'selection_status':'Exploratory feasibility pilot; not a preregistered publication experiment.',
             'cases':reports,'external_yosys_spotchecks':'See the separate receipt produced by check_spotcases.py; census generation alone does not execute that check.'}
    (ROOT/'results'/'census_summary.json').write_text(json.dumps(summary,indent=2)+'\n',encoding='utf-8')

if __name__=='__main__': main()

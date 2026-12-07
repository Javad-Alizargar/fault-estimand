"""Deterministic descriptive analysis of executed logical fault censuses."""
import argparse,csv,gzip,hashlib,json
from collections import Counter,defaultdict
from pathlib import Path

def write_csv(path,rows):
 with path.open('w',encoding='utf-8',newline='') as h:
  w=csv.DictWriter(h,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

def run(pilot,out):
 out.mkdir(parents=True,exist_ok=False);sites=[];stimuli=[];hamming=[];types=[];overview=[];inputs={}
 for name in ['priority8','aes_byte']:
  graphpath=pilot/'results'/f'{name}_sites.json';events=pilot/'results'/f'{name}_events.csv.gz'
  graph=json.loads(graphpath.read_text(encoding='utf-8'));cells=graph['cells'];S=len(cells)
  inputs[str(events.relative_to(pilot))]=hashlib.sha256(events.read_bytes()).hexdigest()
  inputs[str(graphpath.relative_to(pilot))]=hashlib.sha256(graphpath.read_bytes()).hexdigest()
  per_site=Counter();per_input=Counter();per_h=Counter();rows=0;failures=0
  with gzip.open(events,'rt',encoding='utf-8',newline='') as h:
   for row in csv.DictReader(h):
    site,stim=int(row['site_id']),int(row['stimulus']);changed=int(row['failed'])
    distance=(int(row['golden_output'])^int(row['faulted_output'])).bit_count()
    if changed!=int(distance>0):raise AssertionError('Verdict differs from full output mismatch')
    per_site[site]+=changed;per_input[stim]+=changed;per_h[distance]+=1;rows+=1;failures+=changed
  assert rows==S*256 and sum(per_h.values())==rows
  loads=Counter(bit for cell in cells for pin,bit in cell['connections'].items() if pin!='Y')
  loads.update(graph['outputs']);depth={b:0 for b in graph['inputs']};depth.update({'0':0,'1':0})
  grouped=defaultdict(list)
  for cell in cells:
   con=cell['connections'];d=1+max(depth[b] for p,b in con.items() if p!='Y');depth[con['Y']]=d
   typ=cell['type'].replace('$_','').replace('_','')
   record=dict(circuit=name,site_id=cell['site_id'],primitive=typ,failures=per_site[cell['site_id']],
    stimuli=256,fraction=per_site[cell['site_id']]/256,fanout_pins=loads[con['Y']],logic_depth=d)
   sites.append(record);grouped[typ].append(record)
  stimuli.extend(dict(circuit=name,stimulus=i,sites=S,failures=per_input[i],fraction=per_input[i]/S) for i in range(256))
  hamming.extend(dict(circuit=name,output_bits=len(graph['outputs']),distance=d,count=per_h[d],fraction=per_h[d]/rows) for d in range(len(graph['outputs'])+1))
  for typ,group in grouped.items():
   k=sum(r['failures'] for r in group);types.append(dict(circuit=name,primitive=typ,sites=len(group),events=len(group)*256,failures=k,fraction=k/(len(group)*256)))
  overview.append(dict(circuit=name,sites=S,events=rows,failures=failures,fraction=failures/rows,
   zero_response_sites=sum(per_site[i]==0 for i in range(S)),all_response_sites=sum(per_site[i]==256 for i in range(S)),
   min_site_fraction=min(per_site[i]/256 for i in range(S)),max_site_fraction=max(per_site[i]/256 for i in range(S)),
   output_bits=len(graph['outputs']),max_logic_depth=max(depth.values()),
   mean_changed_output_bits=sum(d*c for d,c in per_h.items())/rows))
 for fname,data in [('site_metrics.csv',sites),('stimulus_metrics.csv',stimuli),('hamming_distribution.csv',hamming),('primitive_metrics.csv',types),('census_overview.csv',overview)]:write_csv(out/fname,data)
 receipt=dict(scope='Descriptive census quantities, no inferential sampling or physical reliability claim',inputs=inputs,
  fanout_definition='Count downstream input pins plus observed output pins; not physical fanout load',
  depth_definition='Longest path of primitive cells from primary inputs in the synthesized static DAG',
  uncertainty='No sampling CI on fully enumerated census fractions; model/implementation validity remains conditional',
  script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
  outputs={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in out.glob('*.csv')})
 (out/'receipt.json').write_text(json.dumps(receipt,indent=2),encoding='utf-8');print(json.dumps(overview))
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--pilot',type=Path,default=Path('pilot'));p.add_argument('--output',type=Path,required=True);a=p.parse_args();run(a.pilot,a.output)

"""Validate saved census content and expected reference results."""
from pathlib import Path
import csv,gzip,hashlib,json
ROOT=Path(__file__).resolve().parent
expected=json.loads((ROOT/'expected.json').read_text())
for name in ['priority8','aes_byte']:
    case=expected[name]; path=ROOT/'results'/f'{name}_events.csv.gz'
    assert hashlib.sha256(path.read_bytes()).hexdigest()==case['event_sha256'], 'Compressed event hash differs'
    ids=set(); failures=0; golden=json.loads((ROOT/'results'/f'{name}_golden.json').read_text())
    assert golden['netlist_output']==golden['independent_oracle'] and len(golden['netlist_output'])==256
    with gzip.open(path,'rt',newline='') as source:
        for row in csv.DictReader(source):
            site=int(row['site_id']); stim=int(row['stimulus']); failed=int(row['failed'])
            assert row['design']==name and 0<=site<case['primitive_sites'] and 0<=stim<256
            assert (site,stim) not in ids; ids.add((site,stim))
            assert int(row['golden_output'])==golden['independent_oracle'][stim]
            assert failed==int(row['golden_output']!=row['faulted_output'])
            failures+=failed
    assert len(ids)==case['population_size'] and failures==case['failed_events']
receipt=json.loads((ROOT/'results/yosys_spotcheck_receipt.json').read_text())
assert receipt['all_match'] and len(receipt['cases'])==expected['yosys_fault_spotchecks']
assert all(c['match'] and c['expected']==c['yosys_result'] for c in receipt['cases'])
print(json.dumps({'status':'passed','census_rows':9216+178432,'golden_cases':512,'yosys_fault_spotchecks':28}))

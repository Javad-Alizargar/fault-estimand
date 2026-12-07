"""Explicitly synthetic first-use example; not measured FPGA data."""
import json
from faultestimand.campaign import make_plan,analyze,make_recovery_plan,analyze_recovery

frame=[f'event-{i:02d}' for i in range(20)]
plan=make_plan(frame,10,42,'Synthetic fixed label: numeric event suffix divisible by three')
def verdict(identifier):
    return dict(event_id=identifier,outcome='fail' if int(identifier.split('-')[1])%3==0 else 'pass')
initial=[verdict(i) for i in plan['selected_ids'][:4]]
recovery=make_recovery_plan(plan,initial,3,7919)
recovered=[verdict(i) for i in recovery['selected_ids']]
print(json.dumps(dict(fixture='synthetic',initial=analyze(plan,initial),
    recovered=analyze_recovery(plan,initial,recovery,recovered)),indent=2))
try:
    analyze(plan,[dict(event_id='foreign',outcome='pass')])
except ValueError as exc:
    print(json.dumps(dict(status='refused',reason=str(exc))))

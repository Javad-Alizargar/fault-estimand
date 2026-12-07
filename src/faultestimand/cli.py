"""Local plan/analyze/recovery CLI; no credential, network or model dependency."""
import argparse
import json
from pathlib import Path
from .campaign import make_plan,analyze,make_recovery_plan,analyze_recovery


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command',required=True)
    p = sub.add_parser('plan')
    p.add_argument('frame'); p.add_argument('--size',type=int,required=True)
    p.add_argument('--seed',type=int,required=True); p.add_argument('--endpoint',required=True)
    p.add_argument('--total-error',default='0.05'); p.add_argument('--recovery-error',default='0.025')
    p = sub.add_parser('analyze')
    p.add_argument('plan'); p.add_argument('outcomes'); p.add_argument('--error')
    p = sub.add_parser('recover-plan')
    p.add_argument('plan'); p.add_argument('outcomes')
    p.add_argument('--size',type=int,required=True); p.add_argument('--seed',type=int,required=True)
    p = sub.add_parser('recover-analyze')
    p.add_argument('plan'); p.add_argument('outcomes'); p.add_argument('recovery'); p.add_argument('recovery_outcomes')
    p.add_argument('--initial-error'); p.add_argument('--recovery-error')
    for child in sub.choices.values():
        child.add_argument('--output',required=True)
    args = parser.parse_args()
    try:
        if args.command == 'plan':
            result = make_plan(read(args.frame),args.size,args.seed,args.endpoint,args.total_error,args.recovery_error)
        elif args.command == 'analyze':
            result = analyze(read(args.plan),read(args.outcomes),args.error)
        elif args.command == 'recover-plan':
            result = make_recovery_plan(read(args.plan),read(args.outcomes),args.size,args.seed)
        else:
            result = analyze_recovery(read(args.plan),read(args.outcomes),read(args.recovery),
                read(args.recovery_outcomes),args.initial_error,args.recovery_error)
    except (ValueError,KeyError,TypeError,OSError,ZeroDivisionError) as exc:
        result = {'status':'refused','reason':str(exc)}
        code = 2
    else:
        code = 0
    destination = Path(args.output)
    if destination.exists():
        parser.error('Output already exists; use a new path to preserve prior records')
    # Exclusive creation closes the check/write overwrite race. A process killed
    # during writing can still leave a truncated file; reject/review it on reuse.
    try:
        with destination.open('x',encoding='utf-8') as handle:
            handle.write(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
    except FileExistsError:
        parser.error('Output already exists; use a new path to preserve prior records')
    print(json.dumps({'status':result.get('status','plan_created'),'output':str(destination)}))
    return code


if __name__ == '__main__':
    raise SystemExit(main())

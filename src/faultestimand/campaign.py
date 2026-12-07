"""Create/reconcile fixed plans; declarations are not proof of physical validity."""
import hashlib
import json
import random
from fractions import Fraction
from .exact import partial_interval, recovery_interval


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()


def _ids(values):
    if not isinstance(values,list) or not values or any(not isinstance(x,str) or not x for x in values):
        raise ValueError('Frame must be a nonempty list of nonempty event-ID strings')
    if len(set(values)) != len(values):
        raise ValueError('Frame contains duplicate event IDs')
    return sorted(values)


def _budget(total_error, recovery_error):
    if not isinstance(total_error,(str,Fraction)) or not isinstance(recovery_error,(str,Fraction)):
        raise ValueError('Error allowances must be exact decimal/rational strings or Fractions')
    total,reserve = Fraction(total_error),Fraction(recovery_error)
    if not 0 < total < 1 or not 0 <= reserve < total:
        raise ValueError('Require 0 <= recovery error < total error < 1')
    return dict(total=str(total),initial=str(total-reserve),recovery=str(reserve))


def _bound_error(value, expected):
    if value is not None and (not isinstance(value,(str,Fraction)) or Fraction(value) != Fraction(expected)):
        raise ValueError('Error allowance must match the budget fixed in the original plan')
    return expected


def make_plan(frame_ids, sample_size, seed, endpoint, total_error='0.05', recovery_error='0.025'):
    frame = _ids(frame_ids)
    if type(sample_size) is not int or not 0 <= sample_size <= len(frame):
        raise ValueError('Sample size must be an integer between zero and frame size')
    if type(seed) is not int or not isinstance(endpoint,str) or not endpoint.strip():
        raise ValueError('Record an integer seed and a nonempty binary endpoint definition')
    plan = dict(schema='faultestimand.plan.v1',design='fixed_srswor',population_ids=frame,
        population_sha256=digest(frame),sample_size=sample_size,seed=seed,
        generator='Python random.Random(seed).sample(sorted_ids,n)',
        selected_ids=random.Random(seed).sample(frame,sample_size),endpoint=endpoint,
        error_budget=_budget(total_error,recovery_error),
        premise='Plan is fixed independently of outcomes; this record alone cannot establish that premise')
    plan['plan_sha256'] = digest(plan)
    return plan


def validate_plan(plan):
    if not isinstance(plan,dict) or plan.get('schema') != 'faultestimand.plan.v1' or plan.get('design') != 'fixed_srswor':
        raise ValueError('Unsupported design: this prototype requires one fixed SRSWOR plan')
    budget = plan['error_budget']
    expected = make_plan(plan['population_ids'],plan['sample_size'],plan['seed'],plan['endpoint'],budget['total'],budget['recovery'])
    if plan != expected:
        raise ValueError('Plan changed or does not match the recorded selection protocol')
    return plan


def reconcile(selected_ids, records):
    if not isinstance(records,list):
        raise ValueError('Outcome records must be a JSON list')
    allowed = set(selected_ids)
    resolved = {}
    for row in records:
        if not isinstance(row,dict):
            raise ValueError('Each outcome record must be a JSON object')
        identifier, status = row.get('event_id'),row.get('outcome')
        if identifier not in allowed:
            raise ValueError('Outcome ID is outside the fixed selected set')
        if status not in {'pass','fail','unknown'}:
            raise ValueError('Use pass/fail/unknown after endpoint adjudication; generic timeout is ambiguous')
        if status == 'unknown':
            continue
        if identifier in resolved and resolved[identifier] != status:
            raise ValueError('Conflicting resolved verdicts: adjudicate the event; do not choose a favorable retry')
        resolved[identifier] = status
    failures = sorted(k for k,v in resolved.items() if v == 'fail')
    passes = sorted(k for k,v in resolved.items() if v == 'pass')
    unknown = sorted(allowed-set(resolved))
    return dict(failures=failures,passes=passes,unresolved=unknown,
                records_received=len(records),unique_resolved=len(resolved))


def _summary(N, limits, error):
    return dict(population_size=N,population_failure_total_limits=list(limits),
        failure_fraction_limits_exact=[str(Fraction(k,N)) for k in limits],
        failure_fraction_limits_display=[k/N for k in limits],
        nominal_error_allowance=str(Fraction(error)),
        guarantee='Marginal over the declared probability sampling design, not conditional on the observed missingness pattern',
        limitations=['Correct deterministic labels and fixed population/endpoint required',
                    'No physical radiation-rate, mission-risk or human-usability inference',
                    'A saved seed/hash cannot prove independence from unseen or previously inspected outcomes'])


def analyze(plan, records, error=None):
    validate_plan(plan)
    error = _bound_error(error,plan['error_budget']['initial'])
    counts = reconcile(plan['selected_ids'],records)
    N,n = len(plan['population_ids']),plan['sample_size']
    limits = partial_interval(N,n,len(counts['failures']),len(counts['unresolved']),error)
    return dict(status='accepted_under_declared_fixed_plan',mode='compatible_completion_envelope',
        plan_sha256=plan['plan_sha256'],outcomes_sha256=digest(records),sample_size=n,
        error_budget=plan['error_budget'],
        counts={k:len(counts[k]) for k in ['failures','passes','unresolved']},
        simultaneous_scope='Every reveal time within this same fixed selected set; not adaptive addition of new IDs',
        **_summary(N,limits,error))


def make_recovery_plan(plan, initial_records, recovery_size, seed):
    validate_plan(plan)
    if Fraction(plan['error_budget']['recovery']) == 0:
        raise ValueError('No recovery error was reserved before initial outcomes; recovery inference is unavailable')
    unresolved = reconcile(plan['selected_ids'],initial_records)['unresolved']
    if type(recovery_size) is not int or not 0 <= recovery_size <= len(unresolved) or type(seed) is not int:
        raise ValueError('Invalid fixed recovery size or seed')
    recovery = dict(schema='faultestimand.recovery.v1',parent_plan_sha256=plan['plan_sha256'],
        initial_outcomes_sha256=digest(initial_records),frozen_unknown_ids=unresolved,
        recovery_size=recovery_size,seed=seed,
        error_budget=plan['error_budget'],
        selected_ids=random.Random(seed).sample(unresolved,recovery_size),
        endpoint=plan['endpoint'],premise='Same event/oracle/DUT horizon; only host execution resources may change')
    recovery['recovery_sha256'] = digest(recovery)
    return recovery


def analyze_recovery(plan, initial_records, recovery_plan, recovery_records,
                     initial_error=None,recovery_error=None):
    validate_plan(plan)
    if not isinstance(recovery_plan,dict):
        raise ValueError('Recovery plan must be a JSON object')
    initial_error = _bound_error(initial_error,plan['error_budget']['initial'])
    recovery_error = _bound_error(recovery_error,plan['error_budget']['recovery'])
    expected = make_recovery_plan(plan,initial_records,recovery_plan['recovery_size'],recovery_plan['seed'])
    if recovery_plan != expected:
        raise ValueError('Recovery population, plan or initial outcome snapshot changed')
    initial = reconcile(plan['selected_ids'],initial_records)
    recovered = reconcile(recovery_plan['selected_ids'],recovery_records)
    N,n = len(plan['population_ids']),plan['sample_size']
    limits = recovery_interval(N,n,len(initial['failures']),len(initial['unresolved']),
        recovery_plan['recovery_size'],len(recovered['failures']),len(recovered['unresolved']),
        initial_error,recovery_error)
    return dict(status='accepted_under_declared_two_stage_plan',mode='randomized_recovery_projection',
        plan_sha256=plan['plan_sha256'],recovery_sha256=recovery_plan['recovery_sha256'],
        initial_outcomes_sha256=digest(initial_records),recovery_outcomes_sha256=digest(recovery_records),
        error_budget=plan['error_budget'],
        simultaneous_scope='Initial and single recovery reveal paths under the error split fixed in the original plan',
        initial_counts={k:len(initial[k]) for k in ['failures','passes','unresolved']},
        recovery_counts={k:len(recovered[k]) for k in ['failures','passes','unresolved']},
        **_summary(N,limits,Fraction(initial_error)+Fraction(recovery_error)))

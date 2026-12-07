"""SQLite execution adapter for a single fixed-plan campaign.

Atomic verdict persistence and execution bookkeeping are established database
capabilities. This adapter binds them to FaultEstimand's sampling contract. It
does not authenticate an external oracle or simulate power/storage failure.
"""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from .campaign import digest, validate_plan, make_recovery_plan, analyze, analyze_recovery, reconcile


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def _utc():
    return datetime.now(timezone.utc).isoformat()


def validate_snapshot(plan, envelope, execution_binding):
    """Check an exported envelope before supplying its rows to the scalar API.

    Hash binding detects accidental mixing; it is not an authentication scheme.
    The generic campaign APIs accepting bare rows still require caller-supplied
    provenance checks. A snapshot's execution binding must be expected by caller.
    """
    validate_plan(plan)
    body = {k:v for k,v in envelope.items() if k != 'envelope_sha256'}
    required = dict(schema='faultestimand.snapshot.v1',plan_sha256=plan['plan_sha256'],
        endpoint_sha256=digest(plan['endpoint']),execution_sha256=digest(execution_binding))
    if any(envelope.get(k) != v for k,v in required.items()):
        raise ValueError('Snapshot plan, endpoint or execution binding differs')
    if envelope.get('envelope_sha256') != digest(body):
        raise ValueError('Snapshot envelope digest differs')
    rows = envelope['records']
    if envelope.get('snapshot_sha256') != digest(rows):
        raise ValueError('Snapshot records digest differs')
    reconcile(plan['selected_ids'], rows)
    return deepcopy(rows)


def analyze_snapshot(plan, envelope, execution_binding):
    return analyze(plan, validate_snapshot(plan, envelope, execution_binding))


def analyze_recovery_snapshots(plan, initial, recovery, current, execution_binding, *, registration=None):
    """Analyze a transferred registered recovery, with expected local receipt.

    The receipt binds the recorded registration, not honest behavior outside the
    ledger; hashes are not signatures or proof of outcome-independent sampling.
    """
    first = validate_snapshot(plan, initial, execution_binding)
    latest = validate_snapshot(plan, current, execution_binding)
    if not isinstance(registration,dict):
        raise ValueError('A registered-recovery receipt is required')
    expected=dict(schema='faultestimand.registration.v1',ledger_schema='faultestimand.sqlite.v2',
        plan_sha256=plan['plan_sha256'],endpoint_sha256=digest(plan['endpoint']),
        execution_sha256=digest(execution_binding),initial_envelope_sha256=initial['envelope_sha256'],
        snapshot_sha256=initial['snapshot_sha256'],recovery_sha256=recovery['recovery_sha256'])
    if any(registration.get(k)!=v for k,v in expected.items()):
        raise ValueError('Registration receipt differs from the supplied recovery, snapshot or binding')
    if registration.get('registration_sha256')!=digest({k:v for k,v in registration.items() if k!='registration_sha256'}):
        raise ValueError('Registration receipt digest differs')
    lookup = {row['event_id']:row['outcome'] for row in latest}
    if any(lookup.get(row['event_id']) != row['outcome'] for row in first):
        raise ValueError('Current snapshot changed or lost an initial verdict')
    chosen = set(recovery['selected_ids'])
    return analyze_recovery(plan, first, recovery, [row for row in latest if row['event_id'] in chosen])


class CampaignLedger:
    """One immutable plan/endpoint/execution binding per database.

    Failed host attempts remain unknown observations. Retrying the same logical
    event may create another attempt, but never another sampling unit. Recovery
    registration is globally single-plan per ledger, a stronger restriction
    than one plan per frozen snapshot. SQLite transactions arbitrate writes;
    a caller may retire a running attempt only after confirming its worker died.
    """

    def __init__(self, path, plan, execution_binding):
        validate_plan(plan)
        if not isinstance(execution_binding, dict) or not execution_binding:
            raise ValueError('A nonempty execution binding is required')
        self._plan = deepcopy(plan)
        self._binding = deepcopy(execution_binding)
        self._metadata = None
        self.connection = sqlite3.connect(str(path), timeout=15, isolation_level=None)
        self.connection.row_factory = sqlite3.Row
        try:
            self.connection.execute('PRAGMA foreign_keys=ON')
            mode=self.connection.execute('PRAGMA journal_mode=DELETE').fetchone()[0]
            if mode.lower()!='delete':
                raise ValueError('This adapter requires a file-backed rollback journal')
            self.connection.execute('PRAGMA synchronous=FULL')
            if self.connection.execute('PRAGMA synchronous').fetchone()[0]!=2:
                raise ValueError('SQLite did not enable synchronous FULL')
            self.connection.execute('PRAGMA busy_timeout=15000')
            self.connection.executescript('''
                CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS events(
                    event_id TEXT PRIMARY KEY, selected_order INTEGER UNIQUE NOT NULL,
                    verdict TEXT CHECK(verdict IN ('pass','fail')), payload TEXT,
                    committed_attempt TEXT);
                CREATE TABLE IF NOT EXISTS attempts(
                    attempt_id TEXT PRIMARY KEY,event_id TEXT NOT NULL REFERENCES events(event_id),
                    state TEXT NOT NULL CHECK(state IN ('running','infrastructure_unknown','verified_pass','verified_fail')),
                    started_utc TEXT NOT NULL,finished_utc TEXT,reason TEXT,payload TEXT);
                CREATE UNIQUE INDEX IF NOT EXISTS one_live_attempt ON attempts(event_id) WHERE state='running';
                CREATE TABLE IF NOT EXISTS transitions(
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,attempt_id TEXT NOT NULL,
                    event_id TEXT NOT NULL,transition TEXT NOT NULL,utc TEXT NOT NULL,details TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS snapshots(snapshot_sha256 TEXT PRIMARY KEY,records TEXT NOT NULL,utc TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS recovery(
                    singleton INTEGER PRIMARY KEY CHECK(singleton=1),snapshot_sha256 TEXT NOT NULL REFERENCES snapshots(snapshot_sha256),
                    recovery_sha256 TEXT UNIQUE NOT NULL,plan TEXT NOT NULL,utc TEXT NOT NULL);
            ''')
            summary = {key:plan[key] for key in ['schema','design','population_sha256','sample_size','seed','generator','selected_ids','endpoint','error_budget']}
            expected = dict(schema='faultestimand.sqlite.v2',plan_sha256=plan['plan_sha256'],
                endpoint_sha256=digest(plan['endpoint']),execution_sha256=digest(execution_binding),
                plan_summary=_json(summary),execution_binding=_json(execution_binding))
            with self.transaction():
                stored = dict(self.connection.execute('SELECT key,value FROM metadata').fetchall())
                if stored and stored != expected:
                    raise ValueError('Ledger protocol, plan, endpoint or execution binding differs')
                if not stored:
                    self.connection.executemany('INSERT INTO metadata VALUES (?,?)',expected.items())
                    self.connection.executemany('INSERT INTO events(event_id,selected_order) VALUES (?,?)',
                        [(identifier,index) for index,identifier in enumerate(plan['selected_ids'])])
                actual = [r[0] for r in self.connection.execute('SELECT event_id FROM events ORDER BY selected_order')]
                if actual != plan['selected_ids']:
                    raise ValueError('Ledger selected-event frame was changed')
            self._metadata = expected
        except BaseException:
            self.connection.close()
            raise

    @contextmanager
    def transaction(self):
        self.connection.execute('BEGIN IMMEDIATE')
        try:
            self._check_binding()
            yield
            self.connection.commit()
        except BaseException:
            self.connection.rollback()
            raise

    @property
    def plan(self):
        return deepcopy(self._plan)

    @property
    def binding(self):
        return deepcopy(self._binding)

    def _check_binding(self):
        if self._metadata is not None:
            stored = dict(self.connection.execute('SELECT key,value FROM metadata').fetchall())
            if stored != self._metadata:
                raise ValueError('Stored ledger parent or execution binding was changed')

    def close(self):
        self.connection.close()

    def __enter__(self):
        return self

    def __exit__(self, *unused):
        self.close()

    def _event(self, identifier):
        row = self.connection.execute('SELECT * FROM events WHERE event_id=?',(identifier,)).fetchone()
        if row is None:
            raise ValueError('Foreign event ID is outside the fixed selected set')
        return row

    def _transition(self, attempt_id, event_id, transition, details):
        self.connection.execute('INSERT INTO transitions(attempt_id,event_id,transition,utc,details) VALUES (?,?,?,?,?)',
            (attempt_id,event_id,transition,_utc(),_json(details)))

    def begin_attempt(self, event_id, attempt_id):
        if not isinstance(attempt_id,str) or not attempt_id.strip():
            raise ValueError('A nonempty attempt ID is required')
        with self.transaction():
            event = self._event(event_id)
            previous = self.connection.execute('SELECT * FROM attempts WHERE attempt_id=?',(attempt_id,)).fetchone()
            if previous is not None:
                if previous['event_id'] != event_id:
                    raise ValueError('Attempt ID is already bound to another event')
                return dict(status=previous['state'],created=False,event_id=event_id)
            if event['verdict'] is not None:
                return dict(status='already_resolved',created=False,event_id=event_id,outcome=event['verdict'])
            if self.connection.execute("SELECT 1 FROM attempts WHERE event_id=? AND state='running'",(event_id,)).fetchone():
                raise ValueError('Event has a live attempt; confirm stopped worker before retrying')
            self.connection.execute("INSERT INTO attempts(attempt_id,event_id,state,started_utc) VALUES (?,?,'running',?)",
                (attempt_id,event_id,_utc()))
            self._transition(attempt_id,event_id,'attempt_started',{})
            return dict(status='running',created=True,event_id=event_id)

    def commit_verdict(self, attempt_id, outcome, payload, before_commit=None):
        """Atomically persist an adjudicated verdict; optional hook is for fault tests.

        The hook runs after SQL writes and before COMMIT. Production callers
        normally omit it. Raising in the hook rolls back both state updates.
        """
        if outcome not in {'pass','fail'}:
            raise ValueError('Only verified pass/fail verdicts may resolve an event; host failures are unknown')
        if not isinstance(payload,dict):
            raise ValueError('Oracle evidence payload must be a JSON object')
        encoded = _json(payload)
        with self.transaction():
            attempt = self.connection.execute('SELECT * FROM attempts WHERE attempt_id=?',(attempt_id,)).fetchone()
            if attempt is None:
                raise ValueError('Attempt was not started')
            event = self._event(attempt['event_id'])
            if event['verdict'] is not None:
                if event['verdict'] != outcome or event['payload'] != encoded:
                    raise ValueError('Conflicting duplicate verdict or oracle evidence')
                if event['committed_attempt'] != attempt_id:
                    raise ValueError('Verdict belongs to a different attempt')
                return dict(status='idempotent',event_id=event['event_id'])
            if attempt['state'] != 'running':
                raise ValueError('An infrastructure-unknown attempt cannot later acquire a verdict; retry with a new attempt')
            self.connection.execute('UPDATE events SET verdict=?,payload=?,committed_attempt=? WHERE event_id=?',
                (outcome,encoded,attempt_id,event['event_id']))
            self.connection.execute('UPDATE attempts SET state=?,finished_utc=?,payload=? WHERE attempt_id=?',
                ('verified_'+outcome,_utc(),encoded,attempt_id))
            self._transition(attempt_id,event['event_id'],'verdict_committed',dict(outcome=outcome,payload_sha256=digest(payload)))
            if before_commit is not None:
                before_commit()
            return dict(status='committed',event_id=event['event_id'])

    def mark_infrastructure_unknown(self, attempt_id, reason, *, worker_confirmed_stopped=False):
        if worker_confirmed_stopped is not True:
            raise ValueError('Confirm the worker has stopped before retiring its attempt')
        if not isinstance(reason,str) or not reason.strip():
            raise ValueError('An infrastructure reason is required')
        with self.transaction():
            row = self.connection.execute('SELECT * FROM attempts WHERE attempt_id=?',(attempt_id,)).fetchone()
            if row is None:
                raise ValueError('Unknown attempt ID')
            if row['state'] == 'infrastructure_unknown':
                return False
            if row['state'] != 'running':
                raise ValueError('A verified verdict cannot be reclassified as infrastructure unknown')
            self.connection.execute("UPDATE attempts SET state='infrastructure_unknown',reason=?,finished_utc=? WHERE attempt_id=?",
                (reason,_utc(),attempt_id))
            self._transition(attempt_id,row['event_id'],'infrastructure_unknown',dict(reason=reason))
            return True

    def running_attempts(self):
        return [dict(r) for r in self.connection.execute("SELECT * FROM attempts WHERE state='running' ORDER BY started_utc")]

    def export_records(self):
        """Bare rows for trusted internal use; prefer export_snapshot for analysis."""
        self._check_binding()
        return [dict(event_id=r['event_id'],outcome=r['verdict']) for r in self.connection.execute(
            'SELECT event_id,verdict FROM events WHERE verdict IS NOT NULL ORDER BY selected_order')]

    def export_snapshot(self):
        rows = self.export_records()
        result = dict(schema='faultestimand.snapshot.v1',plan_sha256=self._plan['plan_sha256'],
            endpoint_sha256=digest(self._plan['endpoint']),execution_sha256=digest(self._binding),
            snapshot_sha256=digest(rows),records=rows)
        return dict(result,envelope_sha256=digest(result))

    def freeze_snapshot(self):
        with self.transaction():
            snapshot = self.export_snapshot()
            self.connection.execute('INSERT OR IGNORE INTO snapshots VALUES (?,?,?)',
                (snapshot['snapshot_sha256'],_json(snapshot['records']),_utc()))
            return snapshot

    def register_recovery(self, initial_records, recovery_plan):
        self._check_binding()
        expected = make_recovery_plan(self._plan,initial_records,recovery_plan['recovery_size'],recovery_plan['seed'])
        if recovery_plan != expected:
            raise ValueError('Recovery plan differs from its recorded random selection or initial snapshot')
        snapshot_sha = digest(initial_records)
        with self.transaction():
            frozen = self.connection.execute('SELECT records FROM snapshots WHERE snapshot_sha256=?',(snapshot_sha,)).fetchone()
            if frozen is None or frozen['records'] != _json(initial_records):
                raise ValueError('Initial outcome snapshot must first be frozen in this ledger')
            existing = self.connection.execute('SELECT * FROM recovery WHERE singleton=1').fetchone()
            if existing is not None:
                if existing['plan'] != _json(recovery_plan):
                    raise ValueError('A different recovery plan is already registered for this campaign')
                return False
            if self.export_records()!=initial_records:
                raise ValueError('First recovery registration requires the frozen snapshot to remain current')
            self.connection.execute('INSERT INTO recovery VALUES (1,?,?,?,?)',
                (snapshot_sha,recovery_plan['recovery_sha256'],_json(recovery_plan),_utc()))
            return True

    def registered_recovery(self):
        self._check_binding()
        row = self.connection.execute('SELECT plan FROM recovery WHERE singleton=1').fetchone()
        return None if row is None else json.loads(row['plan'])

    def export_registration(self):
        """Export the expected registration binding from this v2 ledger."""
        self._check_binding()
        row=self.connection.execute('SELECT * FROM recovery WHERE singleton=1').fetchone()
        if row is None:
            raise ValueError('No recovery plan is registered')
        records=json.loads(self.connection.execute('SELECT records FROM snapshots WHERE snapshot_sha256=?',
            (row['snapshot_sha256'],)).fetchone()[0])
        initial=dict(schema='faultestimand.snapshot.v1',plan_sha256=self._plan['plan_sha256'],
            endpoint_sha256=digest(self._plan['endpoint']),execution_sha256=digest(self._binding),
            snapshot_sha256=digest(records),records=records)
        result=dict(schema='faultestimand.registration.v1',ledger_schema='faultestimand.sqlite.v2',
            plan_sha256=self._plan['plan_sha256'],endpoint_sha256=digest(self._plan['endpoint']),
            execution_sha256=digest(self._binding),initial_envelope_sha256=digest(initial),
            snapshot_sha256=row['snapshot_sha256'],recovery_sha256=row['recovery_sha256'])
        return dict(result,registration_sha256=digest(result))

    def analyze_registered_recovery(self, initial, current=None):
        recovery=self.registered_recovery()
        if recovery is None:
            raise ValueError('No recovery plan is registered')
        return analyze_recovery_snapshots(self._plan,initial,recovery,
            self.export_snapshot() if current is None else current,self._binding,
            registration=self.export_registration())

    def stats(self):
        states = dict(self.connection.execute('SELECT state,COUNT(*) FROM attempts GROUP BY state').fetchall())
        verdicts = dict(self.connection.execute('SELECT verdict,COUNT(*) FROM events GROUP BY verdict').fetchall())
        return dict(selected=len(self._plan['selected_ids']),resolved=verdicts.get('pass',0)+verdicts.get('fail',0),
            verified_pass=verdicts.get('pass',0),verified_fail=verdicts.get('fail',0),unresolved=verdicts.get(None,0),
            attempts=sum(states.values()),attempt_states=states,
            sqlite_integrity=self.connection.execute('PRAGMA integrity_check').fetchone()[0])

    def transitions(self):
        return [dict(row) for row in self.connection.execute('SELECT * FROM transitions ORDER BY sequence')]

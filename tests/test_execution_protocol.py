"""Fail-closed process identity and provenance-bound replay regression probes."""
import importlib.util
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock,patch

pilot=Path(__file__).resolve().parents[1]/'pilot'
sys.path.insert(0,str(pilot))
try:
    spec=importlib.util.spec_from_file_location('interruption_protocol',pilot/'interruption_study.py')
    study=importlib.util.module_from_spec(spec);spec.loader.exec_module(study)
finally:
    sys.path.pop(0)


class FakeProcess:
    def __init__(self,line):
        self.pid=12345;self.returncode=None
        self.stdin=io.StringIO();self.stdout=io.StringIO(line);self.stderr=io.StringIO()
        self.kill=Mock()
    def poll(self):return self.returncode
    def wait(self,timeout):self.returncode=1;return 1


class ProcessIdentity(unittest.TestCase):
    def test_unverified_pid_is_never_forcibly_killed(self):
        fake=FakeProcess(json.dumps(dict(status='worker_identity',worker_pid=12346))+'\n')
        with patch.object(study.subprocess,'Popen',return_value=fake):
            with self.assertRaisesRegex(RuntimeError,'identity does not match'):
                study.launch('priority8',Path('unused-plan'),Path('unused-db'),'probe',stage='before_begin')
        fake.kill.assert_not_called();self.assertTrue(fake.stdin.closed)

    def test_missing_identity_abandons_without_forced_kill(self):
        fake=FakeProcess('')
        with patch.object(study.subprocess,'Popen',return_value=fake):
            with self.assertRaisesRegex(RuntimeError,'ended before'):
                study.launch('priority8',Path('unused-plan'),Path('unused-db'),'probe')
        fake.kill.assert_not_called();self.assertTrue(fake.stdin.closed)

    def test_replay_seed_requires_bound_envelope(self):
        initial=dict(snapshot_sha256='same-labels',envelope_sha256='envelope-A',execution_sha256='engine-A')
        plan=dict(plan_sha256='plan-A')
        record=dict(initial_snapshot_sha256='same-labels',initial_envelope_sha256='envelope-A',
                    execution_sha256='engine-A',parent_plan_sha256='plan-A',recovery_sha256='recovery-A')
        study.validate_seed_record(record,initial,plan,dict(recovery_sha256='recovery-A'))
        with self.assertRaisesRegex(RuntimeError,'provenance differs'):
            study.validate_seed_record(record,dict(initial,envelope_sha256='envelope-B',execution_sha256='engine-B'),plan)
        with self.assertRaisesRegex(RuntimeError,'provenance differs'):
            study.validate_seed_record(dict(initial_snapshot_sha256='same-labels'),initial,plan)

    def test_replay_seed_rejects_changed_recovery(self):
        initial=dict(snapshot_sha256='labels',envelope_sha256='envelope',execution_sha256='engine')
        record=dict(initial_snapshot_sha256='labels',initial_envelope_sha256='envelope',
                    execution_sha256='engine',parent_plan_sha256='plan',recovery_sha256='recovery-A')
        with self.assertRaisesRegex(RuntimeError,'recovery-plan digest'):
            study.validate_seed_record(record,initial,dict(plan_sha256='plan'),dict(recovery_sha256='recovery-B'))


if __name__=='__main__':unittest.main()

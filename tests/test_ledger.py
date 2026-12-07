import copy
from pathlib import Path
import tempfile
import unittest
from faultestimand.campaign import make_plan,make_recovery_plan
from faultestimand.ledger import CampaignLedger,analyze_snapshot,analyze_recovery_snapshots


class DurableLedger(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory()
        self.path=Path(self.directory.name)/'events.sqlite'
        self.plan=make_plan([f'e{i}' for i in range(20)],10,7,'fixed binary endpoint')
        self.binding={'netlist_sha256':'test-netlist','oracle_version':'test-v1'}
        self.ledger=CampaignLedger(self.path,self.plan,self.binding)
        self.event=self.plan['selected_ids'][0]

    def tearDown(self):
        self.ledger.close();self.directory.cleanup()

    def test_idempotent_attempt_and_verdict(self):
        self.assertTrue(self.ledger.begin_attempt(self.event,'a')['created'])
        self.assertFalse(self.ledger.begin_attempt(self.event,'a')['created'])
        self.ledger.commit_verdict('a','fail',{'actual':1,'expected':0})
        before=self.ledger.transitions()
        self.assertEqual(self.ledger.commit_verdict('a','fail',{'actual':1,'expected':0})['status'],'idempotent')
        self.assertEqual(self.ledger.transitions(),before)
        self.assertEqual(self.ledger.begin_attempt(self.event,'new')['status'],'already_resolved')
        self.assertEqual(self.ledger.stats()['attempts'],1)
        self.assertEqual(self.ledger.stats()['verified_fail'],1)

    def test_host_failure_is_unknown_and_retry_does_not_change_denominator(self):
        self.ledger.begin_attempt(self.event,'a')
        with self.assertRaises(ValueError): self.ledger.mark_infrastructure_unknown('a','host stopped')
        self.ledger.mark_infrastructure_unknown('a','host stopped',worker_confirmed_stopped=True)
        self.assertEqual(self.ledger.export_records(),[])
        with self.assertRaises(ValueError): self.ledger.commit_verdict('a','fail',{})
        self.ledger.begin_attempt(self.event,'b');self.ledger.commit_verdict('b','pass',{})
        with self.assertRaises(ValueError): self.ledger.commit_verdict('a','pass',{})
        state=self.ledger.stats()
        self.assertEqual((state['selected'],state['resolved'],state['attempts']),(10,1,2))
        self.assertEqual(state['attempt_states']['infrastructure_unknown'],1)

    def test_foreign_conflicting_and_ambiguous_refused(self):
        with self.assertRaises(ValueError): self.ledger.begin_attempt('foreign','a')
        self.ledger.begin_attempt(self.event,'a')
        with self.assertRaises(ValueError): self.ledger.commit_verdict('a','timeout',{})
        self.ledger.commit_verdict('a','pass',{'output':2})
        with self.assertRaises(ValueError): self.ledger.commit_verdict('a','fail',{'output':2})
        with self.assertRaises(ValueError): self.ledger.commit_verdict('a','pass',{'output':3})

    def test_live_attempt_cannot_be_stolen(self):
        self.ledger.begin_attempt(self.event,'a')
        with self.assertRaises(ValueError): self.ledger.begin_attempt(self.event,'b')

    def test_transaction_hook_rollback(self):
        self.ledger.begin_attempt(self.event,'a')
        def interruption(): raise RuntimeError('rollback probe')
        with self.assertRaises(RuntimeError): self.ledger.commit_verdict('a','fail',{},before_commit=interruption)
        self.assertEqual(self.ledger.export_records(),[])
        self.assertEqual(self.ledger.running_attempts()[0]['attempt_id'],'a')
        self.ledger.commit_verdict('a','pass',{})

    def test_reopen_binding(self):
        with CampaignLedger(self.path,self.plan,self.binding) as other:
            self.assertEqual(other.stats()['sqlite_integrity'],'ok')
            self.assertEqual(other.connection.execute('PRAGMA journal_mode').fetchone()[0],'delete')
            self.assertEqual(other.connection.execute('PRAGMA synchronous').fetchone()[0],2)
        changed=dict(self.binding,oracle_version='changed')
        with self.assertRaises(ValueError): CampaignLedger(self.path,self.plan,changed)
        another=make_plan(self.plan['population_ids'],10,7,'changed endpoint')
        with self.assertRaises(ValueError): CampaignLedger(self.path,another,self.binding)

    def test_recovery_registration_freezes_one_plan(self):
        snapshot=self.ledger.freeze_snapshot()
        recovery=make_recovery_plan(self.plan,snapshot['records'],4,11)
        self.assertTrue(self.ledger.register_recovery(snapshot['records'],recovery))
        self.assertFalse(self.ledger.register_recovery(snapshot['records'],recovery))
        other=make_recovery_plan(self.plan,snapshot['records'],4,12)
        with self.assertRaises(ValueError): self.ledger.register_recovery(snapshot['records'],other)
        self.ledger.begin_attempt(self.event,'a');self.ledger.commit_verdict('a','pass',{})
        later=self.ledger.freeze_snapshot()
        with self.assertRaises(ValueError): self.ledger.register_recovery(later['records'],make_recovery_plan(self.plan,later['records'],4,12))

    def test_unfrozen_recovery_rejected(self):
        with self.assertRaises(ValueError): self.ledger.register_recovery([],make_recovery_plan(self.plan,[],4,11))

    def test_bound_snapshot_same_ids_wrong_endpoint_refused(self):
        self.ledger.begin_attempt(self.event,'a');self.ledger.commit_verdict('a','pass',{})
        snapshot=self.ledger.export_snapshot()
        self.assertEqual(analyze_snapshot(self.plan,snapshot,self.binding)['counts']['passes'],1)
        changed=make_plan(self.plan['population_ids'],10,7,'another endpoint')
        self.assertEqual(changed['selected_ids'],self.plan['selected_ids'])
        with self.assertRaises(ValueError): analyze_snapshot(changed,snapshot,self.binding)
        with self.assertRaises(ValueError): analyze_snapshot(self.plan,snapshot,dict(self.binding,oracle_version='v2'))
        tampered=copy.deepcopy(snapshot);tampered['records'][0]['outcome']='fail'
        with self.assertRaises(ValueError): analyze_snapshot(self.plan,tampered,self.binding)

    def test_caller_mutation_cannot_rebind_ledger(self):
        original=copy.deepcopy(self.plan)
        self.plan['endpoint']='mutated';self.plan['selected_ids'].clear()
        self.binding['oracle_version']='mutated'
        view=self.ledger.plan;view['endpoint']='also mutated'
        self.assertEqual(self.ledger.plan,original)
        snapshot=self.ledger.freeze_snapshot()
        recovery=make_recovery_plan(original,snapshot['records'],4,11)
        self.assertTrue(self.ledger.register_recovery(snapshot['records'],recovery))

    def test_stored_parent_digest_change_refused(self):
        self.ledger.connection.execute("UPDATE metadata SET value='changed' WHERE key='plan_sha256'")
        with self.assertRaises(ValueError): self.ledger.begin_attempt(self.event,'a')
        with self.assertRaises(ValueError): self.ledger.export_snapshot()

    def test_commit_exception_rolls_back_and_connection_reusable(self):
        real=self.ledger.connection
        class CommitFailure:
            def __getattr__(self,name): return getattr(real,name)
            def commit(self): raise RuntimeError('injected COMMIT exception')
        self.ledger.connection=CommitFailure()
        try:
            with self.assertRaises(RuntimeError): self.ledger.begin_attempt(self.event,'a')
        finally: self.ledger.connection=real
        self.assertFalse(real.in_transaction)
        self.assertEqual(self.ledger.transitions(),[])
        self.assertTrue(self.ledger.begin_attempt(self.event,'a')['created'])

    def test_bound_recovery_rejects_lost_initial_outcome(self):
        empty=self.ledger.export_snapshot()
        self.ledger.begin_attempt(self.event,'a');self.ledger.commit_verdict('a','pass',{})
        first=self.ledger.freeze_snapshot()
        recovery=make_recovery_plan(self.plan,first['records'],4,11)
        self.ledger.register_recovery(first['records'],recovery)
        with self.assertRaisesRegex(ValueError,'changed or lost'):
            analyze_recovery_snapshots(self.plan,first,recovery,empty,self.binding,registration=self.ledger.export_registration())

    def test_first_registration_refuses_stale_snapshot(self):
        initial=self.ledger.freeze_snapshot()
        self.ledger.begin_attempt(self.event,'a');self.ledger.commit_verdict('a','pass',{})
        with self.assertRaisesRegex(ValueError,'remain current'):
            self.ledger.register_recovery(initial['records'],make_recovery_plan(self.plan,initial['records'],4,11))
        self.assertIsNone(self.ledger.registered_recovery())

    def test_analysis_uses_registered_plan_receipt(self):
        initial=self.ledger.freeze_snapshot();recovery=make_recovery_plan(self.plan,initial['records'],4,11)
        self.ledger.register_recovery(initial['records'],recovery)
        registration=self.ledger.export_registration()
        expected=analyze_recovery_snapshots(self.plan,initial,recovery,initial,self.binding,registration=registration)
        self.assertEqual(self.ledger.analyze_registered_recovery(initial),expected)
        with self.assertRaisesRegex(ValueError,'receipt is required'):
            analyze_recovery_snapshots(self.plan,initial,recovery,initial,self.binding)
        alternative=make_recovery_plan(self.plan,initial['records'],4,12)
        with self.assertRaisesRegex(ValueError,'Registration receipt differs'):
            analyze_recovery_snapshots(self.plan,initial,alternative,initial,self.binding,registration=registration)
        damaged=dict(registration,registration_sha256='bad')
        with self.assertRaisesRegex(ValueError,'digest differs'):
            analyze_recovery_snapshots(self.plan,initial,recovery,initial,self.binding,registration=damaged)
        self.ledger.begin_attempt(self.event,'a');self.ledger.commit_verdict('a','pass',{})
        self.assertFalse(self.ledger.register_recovery(initial['records'],recovery))
        self.assertEqual(self.ledger.export_registration(),registration)

    def test_legacy_protocol_cannot_gain_new_registration_receipt(self):
        self.ledger.connection.execute("UPDATE metadata SET value='faultestimand.sqlite.v1' WHERE key='schema'")
        with self.assertRaisesRegex(ValueError,'protocol'):
            CampaignLedger(self.path,self.plan,self.binding)


if __name__=='__main__': unittest.main()

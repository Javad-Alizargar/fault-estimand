import copy
import unittest
from faultestimand.campaign import make_plan,analyze,make_recovery_plan,analyze_recovery


class CampaignContract(unittest.TestCase):
    def setUp(self):
        self.plan = make_plan([f'e{i}' for i in range(20)],10,20261207,'wrong output at fixed oracle')
        self.ids = self.plan['selected_ids']
        self.outcomes = [{'event_id':self.ids[0],'outcome':'fail'},
                         {'event_id':self.ids[1],'outcome':'pass'}]

    def test_unlaunched_events_remain_unknown(self):
        result = analyze(self.plan,self.outcomes)
        self.assertEqual(result['counts'],dict(failures=1,passes=1,unresolved=8))
        duplicated = analyze(self.plan,self.outcomes+self.outcomes)
        self.assertEqual(result['counts'],duplicated['counts'])

    def test_plan_integrity_and_sampling_mode(self):
        broken = copy.deepcopy(self.plan)
        broken['design'] = 'adaptive_or_clustered'
        with self.assertRaises(ValueError):
            analyze(broken,self.outcomes)
        broken = copy.deepcopy(self.plan); broken['seed'] += 1
        with self.assertRaises(ValueError):
            analyze(broken,self.outcomes)

    def test_outside_conflicting_and_ambiguous_outcomes(self):
        invalid = [dict(event_id='foreign',outcome='pass'),
                   dict(event_id=self.ids[0],outcome='pass'),
                   dict(event_id=self.ids[2],outcome='timeout')]
        for row in invalid:
            with self.assertRaises(ValueError):
                analyze(self.plan,self.outcomes+[row])

    def test_recovery_respects_original_snapshot(self):
        recovery = make_recovery_plan(self.plan,self.outcomes,4,42)
        rows = [dict(event_id=i,outcome='pass') for i in recovery['selected_ids'][:2]]
        result = analyze_recovery(self.plan,self.outcomes,recovery,rows)
        self.assertEqual(result['recovery_counts'],dict(failures=0,passes=2,unresolved=2))
        self.assertNotEqual(result['initial_outcomes_sha256'],result['recovery_outcomes_sha256'])
        changed = self.outcomes+[dict(event_id=self.ids[2],outcome='pass')]
        with self.assertRaises(ValueError):
            analyze_recovery(self.plan,changed,recovery,rows)

    def test_precommitted_joint_error_budget(self):
        self.assertEqual(self.plan['error_budget'],dict(total='1/20',initial='1/40',recovery='1/40'))
        self.assertEqual(analyze(self.plan,self.outcomes)['nominal_error_allowance'],'1/40')
        with self.assertRaises(ValueError):
            analyze(self.plan,self.outcomes,'0.05')
        recovery = make_recovery_plan(self.plan,self.outcomes,4,42)
        result = analyze_recovery(self.plan,self.outcomes,recovery,[])
        self.assertEqual(result['nominal_error_allowance'],'1/20')
        with self.assertRaises(ValueError):
            analyze_recovery(self.plan,self.outcomes,recovery,[],'0.05','0.025')
        standalone = make_plan(self.plan['population_ids'],10,7,'endpoint',recovery_error='0')
        self.assertEqual(analyze(standalone,[])['nominal_error_allowance'],'1/20')
        with self.assertRaises(ValueError):
            make_recovery_plan(standalone,[],4,42)
        for total,reserve in [('0.05','0.05'),('0.05','-0.1'),('1','0.1')]:
            with self.assertRaises(ValueError):
                make_plan(['x'],1,0,'endpoint',total,reserve)

    def test_non_object_input_refused(self):
        with self.assertRaises(ValueError):
            analyze([],[])
        with self.assertRaises(ValueError):
            analyze(self.plan,[None])


if __name__ == '__main__':
    unittest.main()

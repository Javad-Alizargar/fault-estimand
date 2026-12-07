"""Regression probes for checks that previously could accept false success."""
import importlib.util
from pathlib import Path
import unittest

spec=importlib.util.spec_from_file_location('check_execution',Path(__file__).resolve().parents[1]/'pilot/check_execution.py')
checker=importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


class ExecutionAuditChecks(unittest.TestCase):
    def test_duplicate_replacing_missing_case_is_rejected(self):
        expected={('a','0','before'),('a','0','after')}
        duplicate=[dict(circuit='a',replicate=0,stage='before')]*2
        with self.assertRaisesRegex(ValueError,'Duplicate'):
            checker.keyed(duplicate,['circuit','replicate','stage'],expected,'case')

    def test_missing_or_extra_case_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'Missing or extra'):
            checker.keyed([dict(id='extra')],['id'],{('expected',)},'case')

    def test_recovery_phase_rejects_extra_revelation(self):
        initial={'records':[{'event_id':'a','outcome':'pass'}]}
        current={'records':[{'event_id':'a','outcome':'pass'},{'event_id':'b','outcome':'fail'}]}
        recovery={'selected_ids':['b'],'recovery_size':1}
        worker={'executed_jobs':1,'committed_jobs':1}
        checker.validate_recovery_phase(initial,current,recovery,worker)
        current['records'].append({'event_id':'c','outcome':'pass'})
        with self.assertRaisesRegex(ValueError,'missing or extra revelations'):
            checker.validate_recovery_phase(initial,current,recovery,worker)

    def test_recovery_phase_rejects_wrong_count_or_changed_initial(self):
        initial={'records':[{'event_id':'a','outcome':'pass'}]}
        current={'records':[{'event_id':'a','outcome':'pass'},{'event_id':'b','outcome':'fail'}]}
        recovery={'selected_ids':['b'],'recovery_size':1}
        with self.assertRaisesRegex(ValueError,'job counts'):
            checker.validate_recovery_phase(initial,current,recovery,{'executed_jobs':2,'committed_jobs':1})
        current['records'][0]['outcome']='fail'
        with self.assertRaisesRegex(ValueError,'changed an initial'):
            checker.validate_recovery_phase(initial,current,recovery,{'executed_jobs':1,'committed_jobs':1})


if __name__=='__main__': unittest.main()

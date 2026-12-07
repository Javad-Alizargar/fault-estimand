"""Analysis-specific checks: same labels, incomplete recovery and exact gates."""
import importlib.util
from pathlib import Path
import sys
import unittest

path=Path(__file__).resolve().parents[1]/'analysis'/'expanded_simulation.py'
spec=importlib.util.spec_from_file_location('expanded_simulation',path)
module=importlib.util.module_from_spec(spec);sys.modules[spec.name]=module;spec.loader.exec_module(module)


class ExpandedSimulationChecks(unittest.TestCase):
    def test_projection_and_recovery_match_production(self):
        for N,n in [(20,10),(80,1),(128,32)]:
            for f,u in [(0,n),(0,0),(n,0),(n//4,n//2)]:
                self.assertEqual(module.completion(N,n,f,u,'.025'),module.exact.partial_interval(N,n,f,u,'.025'))
                for r in sorted({0,u//2,u}):
                    for z,v in [(0,r),(0,0),(r,0),(r//2,r-r//2)]:
                        self.assertEqual(module.recovery(N,n,f,u,r,z,v),module.exact.recovery_interval(N,n,f,u,r,z,v))

    def test_same_observed_labels_and_precision(self):
        f,u,r,z,v=4,16,8,2,3
        remaining=u-r+v
        self.assertEqual(remaining,11)
        self.assertEqual(module.completion(100,32,f+z,remaining,'.05'),module.exact.partial_interval(100,32,6,11,'.05'))
        self.assertTrue(module.enough_precision((20,25),100,'1/20'))
        self.assertFalse(module.enough_precision((20,26),100,'1/20'))

    def test_equality_and_decision_boundaries(self):
        self.assertEqual(module.interval(80,1,0,'.025'),(0,78))
        # Full recovery of the one unknown pass removes recovery uncertainty,
        # but the reserved .025 initial budget stays more conservative than .05.
        self.assertEqual(module.recovery(80,1,0,1,1,0,0),(0,78))
        self.assertEqual(module.completion(80,1,0,0,'.05'),(0,77))
        self.assertEqual(module.decision((0,20),100,'1/5'),'below')
        self.assertEqual(module.decision((20,30),100,'1/5'),'unresolved')
        self.assertEqual(module.decision((21,30),100,'1/5'),'above')
        self.assertEqual(module.wrong_decision('above',20,100,'1/5'),1)

    def test_masks_and_nulls_are_explicit(self):
        self.assertFalse(module.hide_initial('complete_control',1,0,0))
        self.assertTrue(module.hide_initial('site_stratum',0,3,.99))
        self.assertFalse(module.hide_recovery('complete',1,0))
        self.assertEqual(module.ceil_fraction(5,'1/4'),2)
        self.assertEqual(module.recovery(100,32,4,0,0,0,0),module.interval(100,32,4,'.025'))

    def test_monte_carlo_zero_one_limits(self):
        self.assertEqual(module.cp_interval(0,500)[0],0.)
        self.assertEqual(module.cp_interval(500,500)[1],1.)
        self.assertGreater(module.cp_interval(0,500)[1],0.)


if __name__=='__main__':unittest.main()

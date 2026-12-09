"""Small deterministic check of instrumentation against uninstrumented ABM."""
import unittest
import numpy as np
from app.abm_reproduction.test_simulation_runner import make_terrain, IPP
from app.evaluation.run_experiment import simulate, PMF

class TelemetryTest(unittest.TestCase):
    def test_observational_equivalence(self):
        terrain=make_terrain()
        settings=dict(hours=[0,.01,.03],seed=42,agents=5,pmf=PMF)
        a,b,c=simulate(terrain,IPP,(0,0),settings)
        x,y,z=simulate(terrain,IPP,(0,0),dict(settings,collect_telemetry=True))
        for k in a: np.testing.assert_array_equal(a[k],x[k])
        for k in b: np.testing.assert_array_equal(b[k],y[k])
        np.testing.assert_array_equal(c,z)
        for k in ('cumulative_behavior_counts','cumulative_outcome_counts'):
            np.testing.assert_array_equal(y[k].sum(axis=1),x['target_steps']*5)
            self.assertTrue(np.all(np.diff(y[k],axis=0)>=0))
        d=y['cumulative_distance_m']
        self.assertEqual(d.shape,(3,5))
        self.assertTrue(np.all(d[0]==0))
        self.assertTrue(np.all(np.diff(d,axis=0)>=0))

if __name__=='__main__': unittest.main()

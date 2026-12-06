"""Synthetic regression tests for sequential ensemble snapshots."""
import unittest
from dataclasses import FrozenInstanceError
from unittest.mock import patch
import numpy as np
from . import ensemble_runner as ensemble
from . import simulation_runner as runner
from .test_simulation_runner import make_terrain, terrain_arrays, IPP, CELLS
from .terrain_loader import agent_xy_to_lonlat
from .time_policy import TimePolicy

PMF = dict(zip(('RW','RT','DT','SP','VE','BT'), (.055,.377,.559,.003,.006,0)))


class TestEnsemble(unittest.TestCase):
    def setUp(self):
        self.terrain = make_terrain()
        self.arrays = tuple(a.copy() for a in terrain_arrays(self.terrain))
        self.addCleanup(self.check_terrain)

    def check_terrain(self):
        for a,b in zip(terrain_arrays(self.terrain), self.arrays):
            np.testing.assert_array_equal(a,b)
            self.assertFalse(a.flags.writeable)

    def run_case(self, **kwargs):
        args = dict(ipp=IPP, pmf=PMF, master_seed=42, num_agents=5, hours=(0,.01,.03))
        args.update(kwargs)
        return ensemble.run_ensemble(self.terrain, **args)

    def test_seed_prefix(self):
        a = ensemble.generate_agent_seeds(42, 500)
        self.assertEqual(len(set(a)), 500)
        self.assertEqual(a[:10], ensemble.generate_agent_seeds(42, 10))
        self.assertEqual(a, ensemble.generate_agent_seeds(42, 500))
        self.assertNotEqual(a, ensemble.generate_agent_seeds(43, 500))

    def test_seed_validation(self):
        for seed,n,error in [(True,1,TypeError),(-1,1,ValueError),(1,True,TypeError),
                             (1,0,ValueError),(1,-1,ValueError),(1,1.5,TypeError)]:
            with self.subTest(seed=seed,n=n), self.assertRaises(error):
                ensemble.generate_agent_seeds(seed,n)

    def test_reference(self):
        for cell in CELLS:
            t = make_terrain(cell)
            for pmf in (PMF, {b.value:1/6 for b in runner.Behavior}):
                r = ensemble.run_ensemble(t, ipp=IPP, pmf=pmf, master_seed=42,
                                          num_agents=5, hours=(0,.00001,.01,.03))
                policy = TimePolicy.from_config(t.config)
                self.assertEqual(r.target_steps, tuple(policy.steps_for_hours(h) for h in r.requested_hours))
                for j,target in enumerate(r.target_steps):
                    for i,seed in enumerate(r.agent_seeds):
                        c = runner.create_simulation_context(t, ipp=IPP, pmf=pmf, seed=seed)
                        result = runner.run_simulation_steps(c,target)
                        expected = IPP if target == 0 else c.agent.position
                        self.assertEqual(tuple(r.positions[j,i]),expected)
                        points = [IPP] if target == 0 else [IPP,c.initialized_position]+[s.position for s in result.records]
                        edge = any(x in (0,100) or y in (0,100) for x,y in points)
                        self.assertEqual(bool(r.boundary_reached[j,i]),edge)

    def test_repeat_and_prefix(self):
        a,b,c = self.run_case(),self.run_case(),self.run_case(num_agents=10)
        np.testing.assert_array_equal(a.positions,b.positions)
        np.testing.assert_array_equal(a.positions,c.positions[:,:5])
        np.testing.assert_array_equal(a.boundary_reached,c.boundary_reached[:,:5])

    def test_shape_and_readonly(self):
        r = self.run_case()
        self.assertEqual(r.positions.shape,(3,5,2))
        self.assertEqual(r.positions.dtype,np.int64)
        self.assertEqual(r.boundary_reached.shape,(3,5))
        self.assertEqual(r.boundary_reached.dtype,np.bool_)
        np.testing.assert_array_equal(r.positions[0],np.tile(IPP,(5,1)))
        for a in (r.positions,r.boundary_reached):
            self.assertFalse(a.flags.writeable)
        with self.assertRaises(FrozenInstanceError):
            r.ipp = (1,1)
        with self.assertRaises(TypeError):
            r.pmf['RW'] = 1

    def test_geographic(self):
        lon,lat = agent_xy_to_lonlat(self.terrain,*IPP)
        r = ensemble.run_ensemble_from_lonlat(self.terrain,lon=lon,lat=lat,pmf=PMF,
                    master_seed=42,num_agents=5,hours=(0,.01,.03))
        np.testing.assert_array_equal(r.positions,self.run_case().positions)

    def test_invalid_hours(self):
        for hours,error in [((),ValueError),((1,0),ValueError),((0,0),ValueError),
                            ((-1,),ValueError),((float('nan'),),ValueError),
                            ((float('inf'),),ValueError),((True,),TypeError),('1',TypeError),
                            ((1e308,),ValueError)]:
            with self.subTest(hours=hours), self.assertRaises(error):
                self.run_case(hours=hours)

    def test_invalid_ipp(self):
        for ipp in ((-1,0),(0,0),(60,20)):
            with self.subTest(ipp=ipp),self.assertRaises(ValueError):
                self.run_case(ipp=ipp)
        with self.assertRaises(TypeError):
            self.run_case(ipp=(True,50))

    def test_invalid_pmf(self):
        with self.assertRaises(ValueError):
            self.run_case(pmf={k:0 for k in PMF})

    def test_isolated(self):
        with self.assertRaises(ValueError):
            ensemble.run_ensemble(make_terrain(isolated=True),ipp=IPP,pmf=PMF,
                                  master_seed=42,num_agents=1,hours=(0,))

    def test_boundary(self):
        r = self.run_case(ipp=(100,50))
        self.assertTrue(r.boundary_reached.all())

    def test_absolute_targets(self):
        with patch.object(ensemble,'run_simulation_steps',wraps=runner.run_simulation_steps) as call:
            r = self.run_case(num_agents=1,hours=(0,1,3,6))
        self.assertEqual(r.target_steps,(0,566,1700,3400))
        self.assertEqual([c.args[1] for c in call.call_args_list],[566,1134,1700])

    def test_accessibility(self):
        r = self.run_case(hours=(0,.1,.2))
        for x,y in r.positions.reshape(-1,2):
            self.assertTrue(self.terrain.terrain_grid.is_accessible(x,y))


if __name__ == '__main__':
    unittest.main()

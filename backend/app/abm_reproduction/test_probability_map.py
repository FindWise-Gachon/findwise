import unittest
from dataclasses import replace
from collections import Counter
import numpy as np
from .probability_map import build_probability_map
from .ensemble_runner import run_ensemble
from .test_simulation_runner import make_terrain, terrain_arrays, IPP, CELLS

PMF = dict(zip(('RW','RT','DT','SP','VE','BT'), (.055,.377,.559,.003,.006,0)))

class TestProbabilityMap(unittest.TestCase):
    def setUp(self):
        self.t = make_terrain()
        self.e = run_ensemble(self.t, ipp=IPP, pmf=PMF, master_seed=42, num_agents=5, hours=(0,.01,.03))

    def build(self, **kw):
        return build_probability_map(self.t, replace(self.e, **kw))

    def test_reference(self):
        for cell in CELLS:
            t = make_terrain(cell)
            e = run_ensemble(t, ipp=IPP, pmf=PMF, master_seed=42, num_agents=20, hours=(0,.01,.03))
            r = build_probability_map(t,e)
            for j, points in enumerate(e.positions):
                expected = Counter(map(tuple,points))
                self.assertEqual(np.count_nonzero(r.counts[j]),len(expected))
                for (x,y), count in expected.items():
                    self.assertEqual(r.counts[j,y,x],count)
                    self.assertEqual(r.probabilities[j,y,x],count/20)
                self.assertEqual(r.counts[j].sum(),20)
                self.assertAlmostEqual(r.probabilities[j].sum(),1)

    def test_duplicate_and_axis(self):
        p = self.e.positions.copy()
        p[1] = [(12,30),(12,30),(12,30),(30,12),(31,12)]
        r = self.build(positions=p)
        self.assertEqual(r.counts[1,30,12],3)
        self.assertEqual(r.counts[1,12,30],1)
        self.assertEqual(r.probabilities[1,30,12],.6)

    def test_zero(self):
        r = self.build()
        self.assertEqual(r.counts[0,IPP[1],IPP[0]],5)
        self.assertEqual(np.count_nonzero(r.counts[0]),1)
        self.assertEqual(r.probabilities[0,IPP[1],IPP[0]],1)

    def test_metadata(self):
        r = self.build()
        for name in ('ipp','requested_hours','target_steps','elapsed_seconds'):
            self.assertEqual(getattr(r,name),getattr(self.e,name))
        self.assertEqual(r.grid_spec,self.t.grid_spec)
        self.assertEqual(r.num_agents,5)

    def test_arrays(self):
        r = self.build()
        self.assertEqual(r.counts.shape,(3,101,101))
        self.assertEqual(r.counts.dtype,np.int64)
        self.assertEqual(r.probabilities.dtype,np.float64)
        for a in (r.counts,r.probabilities):
            self.assertFalse(a.flags.writeable)
            self.assertFalse(np.shares_memory(a,self.e.positions))

    def test_inaccessible_zero(self):
        r = self.build()
        blocked = ~self.t.terrain_grid.valid_mask | self.t.terrain_grid.inaccessible_mask
        self.assertFalse(r.counts[:,blocked].any())
        self.assertFalse(r.probabilities[:,blocked].any())

    def test_invalid_positions(self):
        for xy in ((-1,50),(50,-1),(101,50),(50,101),(0,0),(60,20)):
            with self.subTest(xy=xy):
                p = self.e.positions.copy(); p[1,0] = xy
                with self.assertRaises(ValueError): self.build(positions=p)

    def test_invalid_shape_dtype(self):
        for p in (self.e.positions[:,:1],self.e.positions[...,0],self.e.positions[:0]):
            with self.assertRaises(ValueError): self.build(positions=p)
        for p in (self.e.positions.astype(float),self.e.positions.tolist(),self.e.positions.astype(bool)):
            with self.assertRaises(TypeError): self.build(positions=p)

    def test_invalid_metadata(self):
        for kw in (dict(agent_seeds=()),dict(requested_hours=()),dict(target_steps=()),dict(elapsed_seconds=())):
            with self.assertRaises(ValueError): self.build(**kw)

    def test_invalid_zero(self):
        p = self.e.positions.copy(); p[0,0] = (51,50)
        with self.assertRaises(ValueError): self.build(positions=p)

    def test_input_types(self):
        for t,e in ((None,self.e),(self.t,None)):
            with self.assertRaises(TypeError): build_probability_map(t,e)

    def test_repeat_and_unchanged(self):
        before = [a.copy() for a in (*terrain_arrays(self.t),self.e.positions,self.e.boundary_reached)]
        a,b = self.build(),self.build()
        np.testing.assert_array_equal(a.counts,b.counts)
        np.testing.assert_array_equal(a.probabilities,b.probabilities)
        for x,y in zip((*terrain_arrays(self.t),self.e.positions,self.e.boundary_reached),before):
            np.testing.assert_array_equal(x,y)
            self.assertFalse(x.flags.writeable)

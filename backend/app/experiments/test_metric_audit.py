"""Small deterministic checks of the existing evaluation policy."""
import unittest
from types import SimpleNamespace
import numpy as np
from app.evaluation.evaluate_experiment import frame_metrics, energy, aggregate, centers
from app.experiments.metrics import additional_metrics

class MetricAudit(unittest.TestCase):
    def setUp(self):
        self.g = SimpleNamespace(origin_x=0, origin_y=300, columns=3, cell_size_m=100)
        self.ix = np.array([0,1,4]); self.ct = np.array([4,3,3]); self.f = np.array([150.,150.])
    def frame(self, cell=(1,1)):
        return frame_metrics(self.ix,self.ct,10,self.g,self.f,cell)
    def test_mass_rank_ties(self):
        r=self.frame(); self.assertEqual(r['mass'],1); self.assertEqual(r['found_probability'],.3)
        self.assertEqual((r['rank_best'],r['rank_worst']),(2,3)); self.assertAlmostEqual(r['required_area_km2'],.03)
    def test_fractional_budget(self):
        g=SimpleNamespace(origin_x=0,origin_y=1000,columns=20,cell_size_m=100)
        ix=np.arange(12); ct=np.array([2]*8+[1]*4)
        r=frame_metrics(ix,ct,20,g,centers(g,np.array([8]))[0],(8,0))
        self.assertAlmostEqual(r['recall_at_0.1km2'],.5)
    def test_distance(self):
        r=self.frame(); self.assertAlmostEqual(r['expected_distance_m'],.4*100*2**.5+30); self.assertEqual(r['min_distance_m'],0)
        self.assertAlmostEqual(r['mass_within_100m'],.6)
    def test_zero_and_outside(self):
        r=self.frame((2,2)); self.assertEqual(r['found_probability'],0); self.assertIsNone(r['required_area_km2']); self.assertEqual(r['recall_at_25km2'],0)
        r=self.frame(None); self.assertIsNone(r['found_probability']); self.assertIsNone(r['recall_at_25km2'])
    def test_energy(self):
        self.assertAlmostEqual(energy(np.array([[0.,0.],[4.,0.]]),np.array([0.,0.])),2)
    def test_bins_and_radius(self):
        r=additional_metrics(self.ix,self.ct,10,self.g,self.f,True)
        self.assertEqual(r['mass_within_50m'],.3); self.assertEqual(r['bin_100m_mass'],1); self.assertEqual(r['bin_250m_mass'],1)
        self.assertAlmostEqual(r['bin_250m_found_probability'],.3)
        self.assertEqual(r['bin_250m_occupied_bins'],2)
    def test_aggregate(self):
        rows=[dict(case_id=str(i),condition_id='a',paper_compatible=i==0,metric=v) for i,v in enumerate([2.,4.,None])]
        a=aggregate(rows,False); r=next(x for x in a if x['cohort']=='all_runnable' and x['metric']=='metric')
        self.assertEqual((r['cases_total'],r['cases_valid'],r['mean'],r['median'],r['std']),(3,2,3,3,1))
        with self.assertRaises(ValueError): aggregate([rows[0],rows[0]],False)

if __name__=='__main__': unittest.main()

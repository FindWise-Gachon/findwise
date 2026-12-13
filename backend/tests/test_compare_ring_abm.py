import unittest

import numpy as np

from app.evaluation.compare_ring_abm import map_metrics

# 1 km square, 10 m cells: 16 bins of 250 m, 100 bins of 100 m. Synthetic, no case data.
GRID = (0.0, 1000.0, 10.0, 100, 100)
FOUND = (125.0, 875.0)  # north-west 250 m bin


def cell(x, y):
    return int((1000 - y) // 10) * 100 + int(x // 10)


class MapMetricsTest(unittest.TestCase):
    def test_all_mass_in_the_found_bin(self):
        m = map_metrics(np.array([cell(105, 905)]), np.array([1.0]), GRID, FOUND, True)
        self.assertEqual(m["bin_250m_found_probability"], 1.0)
        self.assertEqual(m["bin_250m_recall_at_0.1km2"], 1.0)
        self.assertAlmostEqual(m["bin_250m_required_area_km2"], 0.0625)
        self.assertAlmostEqual(m["bin_250m_area_to_find_km2"], 0.0625)
        self.assertEqual(m["mass_within_100m"], 1.0)
        self.assertAlmostEqual(m["expected_distance_m"], float(np.hypot(20, 30)))

    def test_uniform_map_ties_are_fractional(self):
        # Like a ring annulus: every cell equal, so every bin ties despite float noise.
        m = map_metrics(np.arange(10000), np.full(10000, 1e-4), GRID, FOUND, True)
        self.assertEqual(m["bin_250m_rank_tied"], 16)
        self.assertAlmostEqual(m["bin_250m_recall_at_0.5km2"], 0.5)
        self.assertEqual(m["bin_250m_recall_at_0.5km2"], m["bin_250m_recall_zl_at_0.5km2"])
        self.assertAlmostEqual(m["bin_250m_area_to_find_km2"], 8.5 * 0.0625)
        self.assertAlmostEqual(m["bin_250m_required_area_km2"], 1.0)

    def test_empty_found_bin_under_both_policies(self):
        m = map_metrics(np.array([cell(905, 105)]), np.array([1.0]), GRID, FOUND, True)
        self.assertEqual(m["bin_250m_found_probability"], 0.0)
        self.assertEqual(m["bin_250m_recall_at_1km2"], 0.0)  # zero bins never searched
        self.assertIsNone(m["bin_250m_required_area_km2"])
        self.assertAlmostEqual(m["bin_250m_recall_zl_at_0.5km2"], 7 / 15)  # searched last
        self.assertEqual(m["bin_250m_recall_zl_at_1km2"], 1.0)
        self.assertAlmostEqual(m["bin_250m_area_to_find_km2"], 9 * 0.0625)

    def test_found_outside_the_grid(self):
        m = map_metrics(np.array([cell(905, 105)]), np.array([1.0]), GRID, (2000.0, 2000.0), False)
        self.assertIsNone(m["bin_250m_recall_at_1km2"])
        self.assertIsNone(m["bin_250m_area_to_find_km2"])
        self.assertGreater(m["expected_distance_m"], 2000)


if __name__ == "__main__":
    unittest.main()

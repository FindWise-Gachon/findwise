"""Regression tests for terrain-based candidate policies."""

import unittest

import numpy as np

from ..agent import Agent
from ..config import ABMConfig
from ..grid import TerrainGrid
from ..behaviors import random_walking_candidate

from .route_traveling import (
    route_traveling_candidate,
    route_traveling_step,
)

from .view_enhancing import (
    view_enhancing_candidate,
    view_enhancing_step,
)


class CandidatePolicyTests(unittest.TestCase):

    def setUp(self):

        self.config = ABMConfig(
            map_size_m=110.0,
            grid_rows=11,
            grid_cols=11,
        )

        valid = np.ones(
            self.config.grid_shape,
            dtype=bool,
        )

        blocked = np.zeros(
            self.config.grid_shape,
            dtype=bool,
        )

        self.grid = TerrainGrid(
            self.config,
            valid,
            blocked,
        )

        self.agent = Agent(4, 5)

        self.agent.move_to(5, 5, self.grid)

        self.previous = (4, 5)

        self.elevation = np.full(
            self.config.grid_shape,
            90.0,
            dtype=np.float64,
        )

        self.elevation[5, 5] = 100.0

        self.features = np.zeros(
            self.config.grid_shape,
            dtype=bool,
        )

        self.rng = np.random.default_rng(42)

    def ve_candidate(self):

        return view_enhancing_candidate(
            self.agent,
            self.grid,
            self.elevation,
            self.rng,
        )

    def ve_step(self):

        return view_enhancing_step(
            self.agent,
            self.grid,
            self.elevation,
            self.previous,
            self.rng,
        )

    def rt_candidate(self):

        return route_traveling_candidate(
            self.agent,
            self.grid,
            self.features,
            self.previous,
            self.rng,
        )

    def rt_step(self):

        return route_traveling_step(
            self.agent,
            self.grid,
            self.features,
            self.previous,
            self.rng,
        )

    # ------------------------------------
    # View Enhancing
    # ------------------------------------

    def test_ve_selects_highest_neighbor(self):

        self.elevation[5, 6] = 200.0

        self.assertEqual(
            self.ve_candidate(),
            (6, 5),
        )

    def test_ve_moves_uphill_when_forward(self):

        self.elevation[5, 6] = 200.0

        self.assertTrue(self.ve_step())

        self.assertEqual(
            self.agent.position,
            (6, 5),
        )

        self.assertEqual(
            self.elevation[
                self.agent.y,
                self.agent.x,
            ],
            200.0,
        )

    def test_ve_reverse_candidate_cancelled(self):

        self.elevation[5, 4] = 200.0

        self.assertEqual(
            self.ve_candidate(),
            (4, 5),
        )

        before = self.agent.history.copy()

        self.assertTrue(self.ve_step())

        self.assertEqual(
            self.agent.position,
            (5, 5),
        )

        self.assertEqual(
            self.agent.history,
            before,
        )

    def test_ve_smoothing_can_reduce_elevation(self):

        self.elevation[6, 4] = 200.0
        self.elevation[6, 5] = 50.0

        self.assertEqual(
            self.ve_candidate(),
            (4, 6),
        )

        self.assertTrue(self.ve_step())

        self.assertEqual(
            self.agent.position,
            (5, 6),
        )

        self.assertEqual(
            self.elevation[
                self.agent.y,
                self.agent.x,
            ],
            50.0,
        )

    def test_ve_blocked_highest_cell_is_candidate(self):

        self.elevation[5, 6] = 200.0

        self.grid.inaccessible_mask[5, 6] = True

        self.assertEqual(
            self.ve_candidate(),
            (6, 5),
        )

    def test_ve_blocked_final_destination_rejected(self):

        self.elevation[5, 6] = 200.0

        self.grid.inaccessible_mask[5, 6] = True

        before = self.agent.history.copy()

        self.assertFalse(self.ve_step())

        self.assertEqual(
            self.agent.position,
            (5, 5),
        )

        self.assertEqual(
            self.agent.history,
            before,
        )

    def test_ve_invalid_highest_cell_ignored(self):

        self.elevation[5, 6] = 300.0
        self.elevation[6, 5] = 200.0

        self.grid.valid_mask[5, 6] = False

        self.assertEqual(
            self.ve_candidate(),
            (5, 6),
        )

    def test_ve_local_maximum_stays(self):

        self.assertEqual(
            self.ve_candidate(),
            (5, 5),
        )

        before = self.agent.history.copy()

        self.assertTrue(self.ve_step())

        self.assertEqual(
            self.agent.position,
            (5, 5),
        )

        self.assertEqual(
            self.agent.history,
            before,
        )

    def test_ve_equal_elevation_stays(self):

        self.elevation.fill(100.0)

        self.assertEqual(
            self.ve_candidate(),
            (5, 5),
        )

    def test_ve_tied_highest_neighbors(self):

        self.elevation[5, 6] = 200.0
        self.elevation[6, 5] = 200.0

        observed = {
            self.ve_candidate()
            for _ in range(100)
        }

        self.assertEqual(
            observed,
            {(6, 5), (5, 6)},
        )

    # ------------------------------------
    # Route Traveling
    # ------------------------------------

    def test_rt_enters_feature_from_nonfeature_cell(self):

        self.features[5, 6] = True

        self.assertFalse(
            self.features[5, 5]
        )

        self.assertEqual(
            self.rt_candidate(),
            (6, 5),
        )

        self.assertTrue(self.rt_step())

        self.assertEqual(
            self.agent.position,
            (6, 5),
        )

    def test_rt_selects_feature_from_feature_cell(self):

        self.features[5, 5] = True
        self.features[5, 6] = True

        self.assertEqual(
            self.rt_candidate(),
            (6, 5),
        )

    def test_rt_multiple_forward_features(self):

        self.features[4, 6] = True
        self.features[5, 6] = True
        self.features[6, 6] = True

        observed = {
            self.rt_candidate()
            for _ in range(100)
        }

        self.assertEqual(
            observed,
            {(6, 4), (6, 5), (6, 6)},
        )

    def test_rt_ignores_nonforward_features(self):

        self.features[5, 4] = True
        self.features[4, 5] = True
        self.features[5, 6] = True

        self.assertEqual(
            self.rt_candidate(),
            (6, 5),
        )

    def test_rt_blocked_feature_is_candidate(self):

        self.features[5, 6] = True

        self.grid.inaccessible_mask[5, 6] = True

        self.assertEqual(
            self.rt_candidate(),
            (6, 5),
        )

    def test_rt_blocked_final_destination_rejected(self):

        self.features[5, 6] = True

        self.grid.inaccessible_mask[5, 6] = True

        before = self.agent.history.copy()

        self.assertFalse(self.rt_step())

        self.assertEqual(
            self.agent.position,
            (5, 5),
        )

        self.assertEqual(
            self.agent.history,
            before,
        )

    def test_rt_no_forward_feature_uses_rw(self):

        self.features[5, 4] = True

        reference_rng = np.random.default_rng(42)

        for _ in range(100):

            self.assertEqual(
                self.rt_candidate(),
                random_walking_candidate(
                    self.agent,
                    reference_rng,
                ),
            )

    def test_rt_blocked_and_accessible_features(self):

        self.features[4, 6] = True
        self.features[5, 6] = True

        self.grid.inaccessible_mask[5, 6] = True

        observed = {
            self.rt_candidate()
            for _ in range(100)
        }

        self.assertEqual(
            observed,
            {(6, 4), (6, 5)},
        )

    # ------------------------------------
    # Shared terrain data
    # ------------------------------------

    def test_ve_does_not_modify_elevation(self):

        self.elevation[5, 6] = 200.0

        before = self.elevation.copy()

        self.ve_step()

        np.testing.assert_array_equal(
            self.elevation,
            before,
        )

    def test_rt_does_not_modify_feature_mask(self):

        self.features[5, 6] = True

        before = self.features.copy()

        self.rt_step()

        np.testing.assert_array_equal(
            self.features,
            before,
        )


if __name__ == "__main__":
    unittest.main()

"""Integration tests for shared run parameter validation."""

import math
import unittest

from copy import deepcopy

import numpy as np

from .agent import Agent
from .config import ABMConfig
from .grid import TerrainGrid

from .simulation import (
    initialize_simulation,
    run_random_walking,
    run_random_walking_continuous,
)

from .strategies.route_traveling import (
    run_route_traveling_continuous,
)

from .strategies.direction_traveling import (
    run_direction_traveling_continuous,
)

from .strategies.staying_put import (
    run_staying_put_continuous,
)

from .strategies.view_enhancing import (
    run_view_enhancing_continuous,
)

from .strategies.backtracking import (
    BacktrackState,
    run_backtracking_continuous,
)


RUNNERS = (
    "RW",
    "RW_CONTINUOUS",
    "RT",
    "DT",
    "SP",
    "VE",
    "BT",
)


class RunParameterIntegrationTests(unittest.TestCase):

    def setUp(self):

        config = ABMConfig(
            map_size_m=210.0,
            grid_rows=21,
            grid_cols=21,
        )

        valid = np.ones(
            config.grid_shape,
            dtype=bool,
        )

        inaccessible = np.zeros(
            config.grid_shape,
            dtype=bool,
        )

        inaccessible[2:4, 2:4] = True

        self.grid = TerrainGrid(
            config,
            valid,
            inaccessible,
        )

        self.linear = np.zeros(
            config.grid_shape,
            dtype=bool,
        )

        self.linear[10, :] = True
        self.linear[:, 10] = True

        yy, xx = np.indices(
            config.grid_shape,
        )

        self.elevation = (
            1000.0
            + xx * 0.5
            + yy * 0.3
        )

        self.rng = np.random.default_rng(42)

        self.agent = Agent(
            x=10,
            y=10,
        )

        self.state = initialize_simulation(
            self.agent,
            self.grid,
            self.rng,
        )

        self.backtrack = BacktrackState()

    # ------------------------------------
    # Shared helpers
    # ------------------------------------

    def execute(
        self,
        runner,
        num_steps,
        steps_per_hour,
    ):

        kwargs = {
            "agent": self.agent,
            "grid": self.grid,
            "num_steps": num_steps,
            "rng": self.rng,
            "steps_per_hour": steps_per_hour,
        }

        if runner == "RW":

            return run_random_walking(
                **kwargs,
            )

        kwargs["state"] = self.state

        if runner == "RW_CONTINUOUS":

            return run_random_walking_continuous(
                **kwargs,
            )

        if runner == "RT":

            return run_route_traveling_continuous(
                linear_feature_mask=self.linear,
                **kwargs,
            )

        if runner == "DT":

            return run_direction_traveling_continuous(
                **kwargs,
            )

        if runner == "SP":

            return run_staying_put_continuous(
                **kwargs,
            )

        if runner == "VE":

            return run_view_enhancing_continuous(
                elevation=self.elevation,
                **kwargs,
            )

        if runner == "BT":

            return run_backtracking_continuous(
                backtrack=self.backtrack,
                **kwargs,
            )

        raise ValueError(
            f"Unknown runner: {runner}"
        )

    def snapshot(self):

        return {
            "agent": deepcopy(self.agent),
            "state": deepcopy(self.state),
            "backtrack": deepcopy(self.backtrack),
            "rng": deepcopy(
                self.rng.bit_generator.state
            ),
            "valid": self.grid.valid_mask.copy(),
            "inaccessible": (
                self.grid.inaccessible_mask.copy()
            ),
            "linear": self.linear.copy(),
            "elevation": self.elevation.copy(),
        }

    def assert_unchanged(self, before):

        self.assertEqual(
            self.agent,
            before["agent"],
        )

        self.assertEqual(
            self.state,
            before["state"],
        )

        self.assertEqual(
            self.backtrack,
            before["backtrack"],
        )

        self.assertEqual(
            self.rng.bit_generator.state,
            before["rng"],
        )

        np.testing.assert_array_equal(
            self.grid.valid_mask,
            before["valid"],
        )

        np.testing.assert_array_equal(
            self.grid.inaccessible_mask,
            before["inaccessible"],
        )

        np.testing.assert_array_equal(
            self.linear,
            before["linear"],
        )

        np.testing.assert_array_equal(
            self.elevation,
            before["elevation"],
        )

    def assert_invalid(
        self,
        num_steps,
        rate,
        expected_error,
    ):

        for runner in RUNNERS:

            with self.subTest(
                runner=runner,
                num_steps=num_steps,
                rate=rate,
            ):

                before = self.snapshot()

                with self.assertRaises(
                    expected_error
                ):

                    self.execute(
                        runner,
                        num_steps,
                        rate,
                    )

                self.assert_unchanged(before)

    # ------------------------------------
    # Invalid step counts
    # ------------------------------------

    def test_negative_step_counts(self):

        for value in (
            -1,
            np.int64(-1),
        ):

            self.assert_invalid(
                value,
                850,
                ValueError,
            )

    def test_float_step_counts(self):

        for value in (
            1.0,
            1.5,
            np.float64(1),
        ):

            self.assert_invalid(
                value,
                850,
                TypeError,
            )

    def test_boolean_step_counts(self):

        for value in (
            True,
            False,
            np.bool_(True),
        ):

            self.assert_invalid(
                value,
                850,
                TypeError,
            )

    def test_other_invalid_step_counts(self):

        for value in (
            "10",
            None,
            [10],
            math.nan,
            math.inf,
        ):

            self.assert_invalid(
                value,
                850,
                TypeError,
            )

    # ------------------------------------
    # Invalid step rates
    # ------------------------------------

    def test_zero_step_rates(self):

        for rate in (
            0,
            0.0,
        ):

            self.assert_invalid(
                1,
                rate,
                ValueError,
            )

    def test_negative_step_rates(self):

        for rate in (
            -850,
            -0.5,
        ):

            self.assert_invalid(
                1,
                rate,
                ValueError,
            )

    def test_nonfinite_step_rates(self):

        for rate in (
            math.nan,
            math.inf,
            -math.inf,
            np.float64(np.nan),
        ):

            self.assert_invalid(
                1,
                rate,
                ValueError,
            )

    def test_boolean_step_rates(self):

        for rate in (
            True,
            False,
            np.bool_(True),
        ):

            self.assert_invalid(
                1,
                rate,
                TypeError,
            )

    def test_other_invalid_step_rates(self):

        for rate in (
            "850",
            None,
            [850],
            np.array(850),
        ):

            self.assert_invalid(
                1,
                rate,
                TypeError,
            )

    def test_rate_conversion_overflow(self):

        self.assert_invalid(
            1,
            10**400,
            ValueError,
        )

    def test_step_duration_overflow(self):

        for rate in (
            1e-308,
            math.ulp(0.0),
        ):

            self.assert_invalid(
                1,
                rate,
                ValueError,
            )

    def test_zero_steps_reject_invalid_rates(self):

        for rate in (
            0,
            math.nan,
            math.inf,
            1e-308,
        ):

            self.assert_invalid(
                0,
                rate,
                ValueError,
            )

        for rate in (
            True,
            "850",
            None,
        ):

            self.assert_invalid(
                0,
                rate,
                TypeError,
            )

    # ------------------------------------
    # Valid execution
    # ------------------------------------

    def test_zero_steps_preserve_all_state(self):

        for runner in RUNNERS:

            with self.subTest(runner=runner):

                before = self.snapshot()

                records = self.execute(
                    runner,
                    0,
                    850,
                )

                self.assertEqual(
                    records,
                    [],
                )

                self.assert_unchanged(before)

    def assert_valid_execution(
        self,
        num_steps,
        rate,
    ):

        for runner in RUNNERS:

            with self.subTest(
                runner=runner,
                num_steps=num_steps,
                rate=rate,
            ):

                self.setUp()

                records = self.execute(
                    runner,
                    num_steps,
                    rate,
                )

                self.assertEqual(
                    len(records),
                    num_steps,
                )

                expected_seconds = (
                    num_steps
                    * 3600.0
                    / float(rate)
                )

                self.assertAlmostEqual(
                    self.agent.elapsed_seconds,
                    expected_seconds,
                    places=9,
                )

                self.assertEqual(
                    records[-1].position,
                    self.agent.position,
                )

                self.assertAlmostEqual(
                    records[-1].elapsed_seconds,
                    expected_seconds,
                    places=9,
                )

                for record in records:

                    self.assertTrue(
                        self.grid.is_accessible(
                            *record.position
                        )
                    )

                if runner != "RW":

                    self.assertEqual(
                        self.state.step_count,
                        num_steps,
                    )

    def test_valid_paper_rate(self):

        self.assert_valid_execution(
            10,
            850,
        )

    def test_valid_fractional_rate(self):

        self.assert_valid_execution(
            10,
            566.6666666666667,
        )

    def test_valid_numpy_parameters(self):

        self.assert_valid_execution(
            np.int64(10),
            np.float64(850),
        )


if __name__ == "__main__":
    unittest.main()

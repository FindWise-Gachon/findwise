"""Integration tests for mixed behavior execution.

The execution helpers in this module are test-only.
They are not the production simulation runner.
"""

import math
import unittest
from copy import deepcopy

from collections import Counter
from dataclasses import dataclass

import numpy as np

from .agent import Agent
from .behavior_types import Behavior
from .behavior_selector import select_behavior
from .config import ABMConfig
from .grid import TerrainGrid

from .simulation import (
    SimulationState,
    initialize_simulation,
    random_walking_step,
)

from .time_policy import (
    TimePolicy,
    PAPER_CELL_SIZE_M,
    PAPER_AXIAL_SPEED_MPS,
)

from .strategies.route_traveling import (
    route_traveling_step,
)

from .strategies.direction_traveling import (
    direction_traveling_step,
)

from .strategies.staying_put import (
    staying_put_step,
)

from .strategies.view_enhancing import (
    view_enhancing_step,
)

from .strategies.backtracking import (
    BacktrackState,
    backtracking_step,
)

from contextlib import ExitStack
from unittest.mock import patch


# ============================================================
# 1. Test-only data structures
# ============================================================

@dataclass(frozen=True)
class MixedFixture:
    """Shared synthetic terrain and physical time policy."""

    grid: TerrainGrid
    linear_feature_mask: np.ndarray
    elevation: np.ndarray
    policy: TimePolicy


@dataclass
class MixedContext:
    """Independent mutable state of one simulation."""

    agent: Agent
    state: SimulationState
    backtrack: BacktrackState
    rng: np.random.Generator


@dataclass(frozen=True)
class MixedStepRecord:
    """Result of one mixed behavior step."""

    step: int
    behavior: Behavior

    previous_position: tuple[int, int]
    position: tuple[int, int]

    elapsed_seconds: float

    success: bool
    moved: bool


# ============================================================
# 2. Synthetic terrain fixture
# ============================================================

def create_fixture(
    cell_size_m: float,
) -> MixedFixture:

    size = 101

    config = ABMConfig(
        map_size_m=size * cell_size_m,
        grid_rows=size,
        grid_cols=size,
    )

    valid = np.ones(
        config.grid_shape,
        dtype=bool,
    )

    valid[10:20, 10:20] = False

    inaccessible = np.zeros(
        config.grid_shape,
        dtype=bool,
    )

    inaccessible[30:40, 30:40] = True
    inaccessible[60:70, 60:70] = True

    linear = np.zeros(
        config.grid_shape,
        dtype=bool,
    )

    linear[50, :] = True
    linear[:, 50] = True
    linear[35, :] = True

    yy, xx = np.indices(
        config.grid_shape
    )

    elevation = (
        1000.0
        + 0.5 * xx
        + 0.3 * yy
    )

    elevation[~valid] = np.nan

    grid = TerrainGrid(
        config,
        valid,
        inaccessible,
    )

    policy = TimePolicy.from_config(
        config
    )

    return MixedFixture(
        grid=grid,
        linear_feature_mask=linear,
        elevation=elevation,
        policy=policy,
    )


# ============================================================
# 3. Independent simulation context
# ============================================================

def create_context(
    fixture: MixedFixture,
    seed: int = 42,
    ipp: tuple[int, int] = (50, 50),
) -> MixedContext:

    agent = Agent(
        x=ipp[0],
        y=ipp[1],
    )

    rng = np.random.default_rng(
        seed
    )

    state = initialize_simulation(
        agent,
        fixture.grid,
        rng,
    )

    return MixedContext(
        agent=agent,
        state=state,
        backtrack=BacktrackState(),
        rng=rng,
    )


# ============================================================
# 4. Single behavior dispatch
# ============================================================

def execute_behavior(
    behavior: Behavior,
    fixture: MixedFixture,
    context: MixedContext,
) -> bool:
    """Dispatch one existing behavior step."""

    agent = context.agent
    state = context.state
    rng = context.rng

    grid = fixture.grid

    previous = state.previous_position

    if behavior is Behavior.RW:

        return random_walking_step(
            agent,
            grid,
            previous,
            rng,
        )

    if behavior is Behavior.RT:

        return route_traveling_step(
            agent,
            grid,
            fixture.linear_feature_mask,
            previous,
            rng,
        )

    if behavior is Behavior.DT:

        return direction_traveling_step(
            agent,
            grid,
            previous,
            rng,
        )

    if behavior is Behavior.SP:

        return staying_put_step(
            agent,
            grid,
            previous,
            rng,
        )

    if behavior is Behavior.VE:

        return view_enhancing_step(
            agent,
            grid,
            fixture.elevation,
            previous,
            rng,
        )

    if behavior is Behavior.BT:

        return backtracking_step(
            agent,
            grid,
            context.backtrack,
            state,
        )

    raise ValueError(
        f"Unsupported behavior: {behavior!r}"
    )


# ============================================================
# 5. Test-only mixed behavior execution
# ============================================================

def run_mixed_steps(
    fixture: MixedFixture,
    context: MixedContext,
    pmf: dict[str, float],
    num_steps: int,
) -> list[MixedStepRecord]:
    """Execute mixed behavior steps using persistent state."""

    if num_steps < 0:

        raise ValueError(
            "num_steps must be non-negative"
        )

    agent = context.agent
    state = context.state

    records = []

    for _ in range(num_steps):

        # Select a behavior using the actual PMF selector.

        behavior = select_behavior(
            pmf,
            context.rng,
        )

        agent.behavior = behavior

        # Save the position before the movement attempt.

        position_before = agent.position

        # Execute exactly one behavior step.

        success = execute_behavior(
            behavior,
            fixture,
            context,
        )

        # Distinguish successful stays from actual movement.

        moved = (
            agent.position != position_before
        )

        # Advance physical time exactly once.

        agent.elapsed_seconds += (
            fixture.policy.seconds_per_step
        )

        # Update temporal position and step number.

        state.previous_position = (
            position_before
        )

        state.step_count += 1

        # Record the completed step.

        records.append(
            MixedStepRecord(
                step=state.step_count,
                behavior=behavior,
                previous_position=position_before,
                position=agent.position,
                elapsed_seconds=agent.elapsed_seconds,
                success=success,
                moved=moved,
            )
        )

    return records


# ============================================================
# 6. Integration tests
# ============================================================

class MixedBehaviorIntegrationTests(
    unittest.TestCase
):

    def setUp(self):

        self.fixture = create_fixture(
            PAPER_CELL_SIZE_M
        )

        self.context = create_context(
            self.fixture,
            seed=42,
        )

        self.uniform_pmf = {
            behavior.value: 1.0 / 6.0
            for behavior in Behavior
        }

    # --------------------------------------------------------
    # Fixture verification
    # --------------------------------------------------------

    def test_fixture_geometry_and_masks(self):

        fixture = self.fixture

        grid = fixture.grid

        valid = grid.valid_mask

        inaccessible = (
            grid.inaccessible_mask
        )

        linear = (
            fixture.linear_feature_mask
        )

        accessible = (
            valid & ~inaccessible
        )

        self.assertEqual(
            grid.config.grid_shape,
            (101, 101),
        )

        self.assertEqual(
            valid.size,
            10201,
        )

        self.assertEqual(
            int(valid.sum()),
            10101,
        )

        self.assertEqual(
            int(inaccessible.sum()),
            200,
        )

        self.assertEqual(
            int(accessible.sum()),
            9901,
        )

        self.assertEqual(
            int(linear.sum()),
            301,
        )

        self.assertEqual(
            int(
                (linear & inaccessible).sum()
            ),
            10,
        )

        self.assertFalse(
            np.any(linear & ~valid)
        )

        self.assertTrue(
            np.isnan(
                fixture.elevation[~valid]
            ).all()
        )

        self.assertTrue(
            np.isfinite(
                fixture.elevation[valid]
            ).all()
        )

        self.assertAlmostEqual(
            fixture.elevation[50, 50],
            1040.0,
        )

    def test_fixture_cross_resolution_consistency(self):

        paper = self.fixture

        evaluation = create_fixture(
            10.0
        )

        np.testing.assert_array_equal(
            paper.grid.valid_mask,
            evaluation.grid.valid_mask,
        )

        np.testing.assert_array_equal(
            paper.grid.inaccessible_mask,
            evaluation.grid.inaccessible_mask,
        )

        np.testing.assert_array_equal(
            paper.linear_feature_mask,
            evaluation.linear_feature_mask,
        )

        np.testing.assert_array_equal(
            paper.elevation,
            evaluation.elevation,
        )

        self.assertAlmostEqual(
            paper.policy.axial_speed_mps,
            PAPER_AXIAL_SPEED_MPS,
            places=12,
        )

        self.assertAlmostEqual(
            evaluation.policy.axial_speed_mps,
            PAPER_AXIAL_SPEED_MPS,
            places=12,
        )

        self.assertAlmostEqual(
            evaluation.policy.seconds_per_step
            / paper.policy.seconds_per_step,
            1.5,
            places=12,
        )

    # --------------------------------------------------------
    # Initialization verification
    # --------------------------------------------------------

    def test_initialized_context(self):

        context = self.context

        self.assertEqual(
            context.agent.history,
            [(50, 50)],
        )

        self.assertNotEqual(
            context.agent.position,
            (50, 50),
        )

        self.assertEqual(
            context.state.previous_position,
            (50, 50),
        )

        self.assertEqual(
            context.state.step_count,
            0,
        )

        self.assertEqual(
            context.agent.elapsed_seconds,
            0.0,
        )

        self.assertTrue(
            self.fixture.grid.is_accessible(
                *context.agent.position
            )
        )

    def test_independent_contexts(self):

        first = self.context

        second = create_context(
            self.fixture,
            seed=42,
        )

        self.assertEqual(
            first.agent,
            second.agent,
        )

        self.assertEqual(
            first.state,
            second.state,
        )

        self.assertIsNot(
            first.agent,
            second.agent,
        )

        self.assertIsNot(
            first.agent.history,
            second.agent.history,
        )

        self.assertIsNot(
            first.state,
            second.state,
        )

        self.assertIsNot(
            first.backtrack,
            second.backtrack,
        )

        self.assertIsNot(
            first.rng,
            second.rng,
        )

        self.assertEqual(
            first.rng.bit_generator.state,
            second.rng.bit_generator.state,
        )

    # --------------------------------------------------------
    # Mixed execution verification
    # --------------------------------------------------------

    def test_single_step_record_and_state_update(self):

        context = self.context

        position_before = (
            context.agent.position
        )

        records = run_mixed_steps(
            self.fixture,
            context,
            self.uniform_pmf,
            num_steps=1,
        )

        self.assertEqual(
            len(records),
            1,
        )

        record = records[0]

        self.assertEqual(
            record.step,
            1,
        )

        self.assertIsInstance(
            record.behavior,
            Behavior,
        )

        self.assertIs(
            context.agent.behavior,
            record.behavior,
        )

        self.assertEqual(
            record.previous_position,
            position_before,
        )

        self.assertEqual(
            record.position,
            context.agent.position,
        )

        self.assertEqual(
            record.moved,
            record.position != position_before,
        )

        self.assertEqual(
            context.state.previous_position,
            position_before,
        )

        self.assertEqual(
            context.state.step_count,
            1,
        )

        self.assertAlmostEqual(
            record.elapsed_seconds,
            self.fixture.policy.seconds_per_step,
        )

        self.assertEqual(
            context.agent.elapsed_seconds,
            record.elapsed_seconds,
        )

    def test_zero_steps_preserve_context(self):

        context = self.context

        position_before = (
            context.agent.position
        )

        history_before = (
            context.agent.history.copy()
        )

        direction_before = (
            context.agent.dx,
            context.agent.dy,
        )

        behavior_before = (
            context.agent.behavior
        )

        previous_before = (
            context.state.previous_position
        )

        rng_before = (
            context.rng.bit_generator.state
        )

        backtrack_before = (
            vars(context.backtrack).copy()
        )

        records = run_mixed_steps(
            self.fixture,
            context,
            self.uniform_pmf,
            num_steps=0,
        )

        self.assertEqual(records, [])

        self.assertEqual(
            context.agent.position,
            position_before,
        )

        self.assertEqual(
            context.agent.history,
            history_before,
        )

        self.assertEqual(
            (context.agent.dx, context.agent.dy),
            direction_before,
        )

        self.assertIs(
            context.agent.behavior,
            behavior_before,
        )

        self.assertEqual(
            context.state.previous_position,
            previous_before,
        )

        self.assertEqual(
            context.state.step_count,
            0,
        )

        self.assertEqual(
            context.agent.elapsed_seconds,
            0.0,
        )

        self.assertEqual(
            context.rng.bit_generator.state,
            rng_before,
        )

        self.assertEqual(
            vars(context.backtrack),
            backtrack_before,
        )

    def test_negative_steps_rejected(self):

        with self.assertRaises(ValueError):

            run_mixed_steps(
                self.fixture,
                self.context,
                self.uniform_pmf,
                num_steps=-1,
            )

        self.assertEqual(
            self.context.state.step_count,
            0,
        )

        self.assertEqual(
            self.context.agent.elapsed_seconds,
            0.0,
        )

    def test_uniform_pmf_basic_integration(self):

        context = self.context

        initial_position = (
            context.agent.position
        )

        expected_history = (
            context.agent.history.copy()
        )

        records = run_mixed_steps(
            self.fixture,
            context,
            self.uniform_pmf,
            num_steps=1000,
        )

        self.assertEqual(
            len(records),
            1000,
        )

        counts = Counter(
            record.behavior
            for record in records
        )

        self.assertEqual(
            set(counts),
            set(Behavior),
        )

        previous = initial_position

        for index, record in enumerate(
            records,
            start=1,
        ):

            with self.subTest(step=index):

                self.assertEqual(
                    record.step,
                    index,
                )

                self.assertEqual(
                    record.previous_position,
                    previous,
                )

                self.assertTrue(
                    self.fixture.grid.is_accessible(
                        *record.position
                    )
                )

                dx = (
                    record.position[0]
                    - previous[0]
                )

                dy = (
                    record.position[1]
                    - previous[1]
                )

                self.assertLessEqual(
                    abs(dx),
                    1,
                )

                self.assertLessEqual(
                    abs(dy),
                    1,
                )

                self.assertEqual(
                    record.moved,
                    record.position != previous,
                )

                if record.moved:

                    self.assertTrue(
                        record.success
                    )

                    expected_history.append(
                        previous
                    )

                if not record.success:

                    self.assertFalse(
                        record.moved
                    )

                if record.behavior is Behavior.SP:

                    self.assertTrue(
                        record.success
                    )

                    self.assertFalse(
                        record.moved
                    )

                self.assertTrue(
                    math.isclose(
                        record.elapsed_seconds,
                        index
                        * self.fixture.policy.seconds_per_step,
                        rel_tol=0.0,
                        abs_tol=1e-8,
                    )
                )

                previous = record.position

        self.assertEqual(
            context.agent.history,
            expected_history,
        )

        self.assertEqual(
            context.agent.position,
            records[-1].position,
        )

        self.assertEqual(
            context.state.previous_position,
            records[-1].previous_position,
        )

        self.assertEqual(
            context.state.step_count,
            1000,
        )

        self.assertEqual(
            context.agent.elapsed_seconds,
            records[-1].elapsed_seconds,
        )

        self.assertIs(
            context.agent.behavior,
            records[-1].behavior,
        )


# ============================================================
# 7. One-hot PMF integration tests
# ============================================================

class OneHotPMFIntegrationTests(
    unittest.TestCase
):

    def setUp(self):

        self.fixture = create_fixture(
            PAPER_CELL_SIZE_M
        )

        self.step_functions = {
            Behavior.RW: random_walking_step,
            Behavior.RT: route_traveling_step,
            Behavior.DT: direction_traveling_step,
            Behavior.SP: staying_put_step,
            Behavior.VE: view_enhancing_step,
            Behavior.BT: backtracking_step,
        }

    def make_one_hot_pmf(
        self,
        selected_behavior,
    ):

        return {
            behavior.value: (
                1.0
                if behavior is selected_behavior
                else 0.0
            )
            for behavior in Behavior
        }

    def run_reference_step(
        self,
        context,
        pmf,
        selected_behavior,
    ):
        """Execute a reference step without mixed dispatch."""

        fixture = self.fixture

        agent = context.agent
        state = context.state
        rng = context.rng

        grid = fixture.grid

        # Consume the same PMF selection draw.

        behavior = select_behavior(
            pmf,
            rng,
        )

        self.assertIs(
            behavior,
            selected_behavior,
        )

        agent.behavior = behavior

        position_before = agent.position

        previous = state.previous_position

        # Call the expected behavior function directly.

        step_function = self.step_functions[
            selected_behavior
        ]

        if selected_behavior is Behavior.RT:

            success = step_function(
                agent,
                grid,
                fixture.linear_feature_mask,
                previous,
                rng,
            )

        elif selected_behavior is Behavior.VE:

            success = step_function(
                agent,
                grid,
                fixture.elevation,
                previous,
                rng,
            )

        elif selected_behavior is Behavior.BT:

            success = step_function(
                agent,
                grid,
                context.backtrack,
                state,
            )

        else:

            success = step_function(
                agent,
                grid,
                previous,
                rng,
            )

        # Independently update the common state.

        agent.elapsed_seconds += (
            fixture.policy.seconds_per_step
        )

        state.previous_position = (
            position_before
        )

        state.step_count += 1

        return MixedStepRecord(
            step=state.step_count,
            behavior=selected_behavior,
            previous_position=position_before,
            position=agent.position,
            elapsed_seconds=agent.elapsed_seconds,
            success=success,
            moved=(
                agent.position
                != position_before
            ),
        )

    def assert_contexts_equal(
        self,
        actual,
        expected,
    ):

        self.assertEqual(
            actual.agent,
            expected.agent,
        )

        self.assertEqual(
            actual.state,
            expected.state,
        )

        self.assertEqual(
            actual.backtrack,
            expected.backtrack,
        )

        self.assertEqual(
            actual.rng.bit_generator.state,
            expected.rng.bit_generator.state,
        )

    def verify_one_hot_behavior(
        self,
        selected_behavior,
        num_steps=100,
    ):

        fixture = self.fixture

        pmf = self.make_one_hot_pmf(
            selected_behavior
        )

        actual = create_context(
            fixture,
            seed=42,
        )

        expected = create_context(
            fixture,
            seed=42,
        )

        expected_history = (
            actual.agent.history.copy()
        )

        records = []

        # Track calls to all six real behavior functions.

        with ExitStack() as stack:

            tracked = {}

            for behavior, function in (
                self.step_functions.items()
            ):

                tracked[behavior] = (
                    stack.enter_context(
                        patch(
                            f"{__name__}.{function.__name__}",
                            wraps=function,
                        )
                    )
                )

            for step in range(
                1,
                num_steps + 1,
            ):

                with self.subTest(
                    behavior=selected_behavior.value,
                    step=step,
                ):

                    position_before = (
                        actual.agent.position
                    )

                    direction_before = (
                        actual.agent.dx,
                        actual.agent.dy,
                    )

                    history_length_before = (
                        len(actual.agent.history)
                    )

                    # Execute through the mixed runner.

                    actual_records = run_mixed_steps(
                        fixture,
                        actual,
                        pmf,
                        num_steps=1,
                    )

                    self.assertEqual(
                        len(actual_records),
                        1,
                    )

                    record = actual_records[0]

                    records.append(record)

                    # Execute the direct reference step.

                    expected_record = (
                        self.run_reference_step(
                            expected,
                            pmf,
                            selected_behavior,
                        )
                    )

                    # Compare complete records.

                    self.assertEqual(
                        record,
                        expected_record,
                    )

                    # Compare complete simulation states.

                    self.assert_contexts_equal(
                        actual,
                        expected,
                    )

                    self.assertIs(
                        record.behavior,
                        selected_behavior,
                    )

                    self.assertIs(
                        actual.agent.behavior,
                        selected_behavior,
                    )

                    self.assertEqual(
                        record.step,
                        step,
                    )

                    self.assertEqual(
                        record.previous_position,
                        position_before,
                    )

                    self.assertEqual(
                        actual.state.previous_position,
                        position_before,
                    )

                    self.assertTrue(
                        fixture.grid.is_accessible(
                            *record.position
                        )
                    )

                    dx = (
                        record.position[0]
                        - position_before[0]
                    )

                    dy = (
                        record.position[1]
                        - position_before[1]
                    )

                    self.assertLessEqual(
                        abs(dx),
                        1,
                    )

                    self.assertLessEqual(
                        abs(dy),
                        1,
                    )

                    self.assertEqual(
                        record.moved,
                        record.position
                        != position_before,
                    )

                    if record.moved:

                        self.assertTrue(
                            record.success
                        )

                        self.assertEqual(
                            len(actual.agent.history),
                            history_length_before + 1,
                        )

                        self.assertEqual(
                            actual.agent.history[-1],
                            position_before,
                        )

                        self.assertEqual(
                            (
                                actual.agent.dx,
                                actual.agent.dy,
                            ),
                            (dx, dy),
                        )

                        expected_history.append(
                            position_before
                        )

                    else:

                        self.assertEqual(
                            len(actual.agent.history),
                            history_length_before,
                        )

                        self.assertEqual(
                            (
                                actual.agent.dx,
                                actual.agent.dy,
                            ),
                            direction_before,
                        )

                    if not record.success:

                        self.assertFalse(
                            record.moved
                        )

                    self.assertTrue(
                        math.isclose(
                            record.elapsed_seconds,
                            step
                            * fixture.policy.seconds_per_step,
                            rel_tol=0.0,
                            abs_tol=1e-8,
                        )
                    )

            # Only the selected function must be called.

            for behavior, mock_function in (
                tracked.items()
            ):

                expected_calls = (
                    num_steps
                    if behavior is selected_behavior
                    else 0
                )

                self.assertEqual(
                    mock_function.call_count,
                    expected_calls,
                    msg=(
                        f"Unexpected call count for "
                        f"{behavior.value}"
                    ),
                )

        # Final trajectory and state checks.

        self.assertEqual(
            len(records),
            num_steps,
        )

        self.assertEqual(
            Counter(
                record.behavior
                for record in records
            ),
            Counter({
                selected_behavior: num_steps
            }),
        )

        self.assertEqual(
            actual.agent.history,
            expected_history,
        )

        self.assertEqual(
            actual.state.step_count,
            num_steps,
        )

        self.assertEqual(
            actual.agent.position,
            records[-1].position,
        )

        self.assert_contexts_equal(
            actual,
            expected,
        )

        return actual, records

    # --------------------------------------------------------
    # Individual one-hot PMF tests
    # --------------------------------------------------------

    def test_one_hot_rw(self):

        self.verify_one_hot_behavior(
            Behavior.RW
        )

    def test_one_hot_rt(self):

        self.verify_one_hot_behavior(
            Behavior.RT
        )

    def test_one_hot_dt(self):

        self.verify_one_hot_behavior(
            Behavior.DT
        )

    def test_one_hot_sp(self):

        context, records = (
            self.verify_one_hot_behavior(
                Behavior.SP
            )
        )

        initial_position = (
            records[0].previous_position
        )

        self.assertTrue(
            all(
                record.success
                for record in records
            )
        )

        self.assertTrue(
            all(
                not record.moved
                for record in records
            )
        )

        self.assertTrue(
            all(
                record.position
                == initial_position
                for record in records
            )
        )

        self.assertEqual(
            context.agent.history,
            [(50, 50)],
        )

    def test_one_hot_ve(self):

        self.verify_one_hot_behavior(
            Behavior.VE
        )

    def test_one_hot_bt(self):

        context, records = (
            self.verify_one_hot_behavior(
                Behavior.BT
            )
        )

        # The initialized agent first returns to the IPP.

        self.assertEqual(
            records[0].position,
            (50, 50),
        )

        self.assertTrue(
            records[0].success
        )

        self.assertTrue(
            records[0].moved
        )

        # Once the original history is exhausted,
        # subsequent BT steps remain at the IPP.

        self.assertTrue(
            all(
                record.position == (50, 50)
                for record in records[1:]
            )
        )

        self.assertTrue(
            all(
                record.success
                and not record.moved
                for record in records[1:]
            )
        )

        self.assertEqual(
            context.agent.position,
            (50, 50),
        )

        self.assertEqual(
            len(context.agent.history),
            2,
        )


# ============================================================
# 8. Behavior transition integration tests
# ============================================================

class BehaviorTransitionIntegrationTests(
    unittest.TestCase
):

    def setUp(self):

        self.fixture = create_fixture(
            PAPER_CELL_SIZE_M
        )

        self.context = create_context(
            self.fixture,
            seed=42,
        )

    def run_behavior(self, behavior):
        """Run one step with a one-hot PMF."""

        pmf = {
            item.value: (
                1.0 if item is behavior else 0.0
            )
            for item in Behavior
        }

        records = run_mixed_steps(
            self.fixture,
            self.context,
            pmf,
            num_steps=1,
        )

        self.assertEqual(
            len(records),
            1,
        )

        self.assertIs(
            records[0].behavior,
            behavior,
        )

        return records[0]

    def run_sequence(self, behaviors):
        """Run a prescribed sequence through the mixed runner."""

        return [
            self.run_behavior(behavior)
            for behavior in behaviors
        ]

    def assert_common_state(self, records):

        context = self.context

        self.assertEqual(
            context.state.step_count,
            len(records),
        )

        self.assertEqual(
            context.agent.position,
            records[-1].position,
        )

        self.assertEqual(
            context.state.previous_position,
            records[-1].previous_position,
        )

        self.assertIs(
            context.agent.behavior,
            records[-1].behavior,
        )

        self.assertAlmostEqual(
            context.agent.elapsed_seconds,
            len(records)
            * self.fixture.policy.seconds_per_step,
            places=10,
        )

        for index, record in enumerate(
            records,
            start=1,
        ):

            self.assertEqual(
                record.step,
                index,
            )

            self.assertAlmostEqual(
                record.elapsed_seconds,
                index
                * self.fixture.policy.seconds_per_step,
                places=10,
            )

            self.assertTrue(
                self.fixture.grid.is_accessible(
                    *record.position
                )
            )

            if index > 1:

                self.assertEqual(
                    record.previous_position,
                    records[index - 2].position,
                )

    # --------------------------------------------------------
    # DT -> SP -> DT
    # --------------------------------------------------------

    def test_dt_sp_dt_uses_temporal_heading(self):

        first, second = self.run_sequence(
            [
                Behavior.DT,
                Behavior.SP,
            ]
        )

        self.assertTrue(first.moved)

        self.assertTrue(second.success)

        self.assertFalse(second.moved)

        self.assertEqual(
            first.position,
            second.position,
        )

        agent = self.context.agent

        self.assertNotEqual(
            (agent.dx, agent.dy),
            (0, 0),
        )

        self.assertEqual(
            self.context.state.previous_position,
            agent.position,
        )

        x, y = agent.position

        target = (x + 1, y)

        # The zero temporal heading must trigger RW fallback.

        with patch(
            "app.abm_reproduction.strategies."
            "direction_traveling.random_walking_candidate",
            return_value=target,
        ) as fallback:

            third = self.run_behavior(
                Behavior.DT
            )

            fallback.assert_called_once_with(
                agent,
                self.context.rng,
            )

        self.assertTrue(third.success)

        self.assertTrue(third.moved)

        self.assertEqual(
            third.position,
            target,
        )

        self.assertEqual(
            (agent.dx, agent.dy),
            (1, 0),
        )

        self.assert_common_state(
            [first, second, third]
        )

    # --------------------------------------------------------
    # DT -> SP -> RT
    # --------------------------------------------------------

    def test_dt_sp_rt_uses_temporal_heading(self):

        first, second = self.run_sequence(
            [
                Behavior.DT,
                Behavior.SP,
            ]
        )

        self.assertTrue(first.moved)

        self.assertTrue(second.success)

        self.assertFalse(second.moved)

        agent = self.context.agent

        self.assertEqual(
            self.context.state.previous_position,
            agent.position,
        )

        self.assertNotEqual(
            (agent.dx, agent.dy),
            (0, 0),
        )

        x, y = agent.position

        target = (x, y + 1)

        with patch(
            "app.abm_reproduction.strategies."
            "route_traveling.random_walking_candidate",
            return_value=target,
        ) as fallback:

            third = self.run_behavior(
                Behavior.RT
            )

            fallback.assert_called_once_with(
                agent,
                self.context.rng,
            )

        self.assertTrue(third.success)

        self.assertTrue(third.moved)

        self.assertEqual(
            third.position,
            target,
        )

        self.assertEqual(
            (agent.dx, agent.dy),
            (0, 1),
        )

        self.assert_common_state(
            [first, second, third]
        )

    # --------------------------------------------------------
    # DT -> DT -> BT -> BT
    # --------------------------------------------------------

    def test_continuous_bt_retraces_history(self):

        initial_position = (
            self.context.agent.position
        )

        first, second = self.run_sequence(
            [
                Behavior.DT,
                Behavior.DT,
            ]
        )

        self.assertTrue(first.moved)
        self.assertTrue(second.moved)

        original_history = (
            self.context.agent.history.copy()
        )

        third = self.run_behavior(
            Behavior.BT
        )

        self.assertTrue(third.success)
        self.assertTrue(third.moved)

        self.assertEqual(
            third.position,
            first.position,
        )

        self.assertEqual(
            self.context.backtrack.index,
            len(original_history) - 2,
        )

        self.assertEqual(
            self.context.backtrack.last_step_count,
            3,
        )

        fourth = self.run_behavior(
            Behavior.BT
        )

        self.assertTrue(fourth.success)
        self.assertTrue(fourth.moved)

        self.assertEqual(
            fourth.position,
            initial_position,
        )

        self.assertEqual(
            self.context.backtrack.index,
            len(original_history) - 3,
        )

        self.assertEqual(
            self.context.backtrack.last_step_count,
            4,
        )

        self.assertIsNone(
            self.context.backtrack.pending_target
        )

        self.assert_common_state(
            [first, second, third, fourth]
        )

    # --------------------------------------------------------
    # DT -> DT -> BT -> SP -> BT
    # --------------------------------------------------------

    def test_bt_restarts_after_sp(self):

        first, second, third = (
            self.run_sequence(
                [
                    Behavior.DT,
                    Behavior.DT,
                    Behavior.BT,
                ]
            )
        )

        self.assertTrue(third.moved)

        old_index = (
            self.context.backtrack.index
        )

        old_last_step = (
            self.context.backtrack.last_step_count
        )

        fourth = self.run_behavior(
            Behavior.SP
        )

        self.assertTrue(fourth.success)
        self.assertFalse(fourth.moved)

        self.assertEqual(
            self.context.backtrack.index,
            old_index,
        )

        self.assertEqual(
            self.context.backtrack.last_step_count,
            old_last_step,
        )

        self.assertNotEqual(
            old_last_step,
            self.context.state.step_count,
        )

        history_before = (
            self.context.agent.history.copy()
        )

        fifth = self.run_behavior(
            Behavior.BT
        )

        # A new BT uses the previous temporal position.
        # After SP, this is the current position.

        self.assertTrue(fifth.success)
        self.assertFalse(fifth.moved)

        self.assertEqual(
            fifth.position,
            fourth.position,
        )

        self.assertEqual(
            self.context.agent.history,
            history_before,
        )

        self.assertEqual(
            self.context.backtrack.index,
            len(history_before) - 1,
        )

        self.assertEqual(
            self.context.backtrack.last_step_count,
            5,
        )

        self.assertIsNone(
            self.context.backtrack.pending_target
        )

        self.assert_common_state(
            [
                first,
                second,
                third,
                fourth,
                fifth,
            ]
        )

    # --------------------------------------------------------
    # Failed movement -> DT
    # --------------------------------------------------------

    def test_failed_movement_resets_temporal_heading(self):

        agent = self.context.agent

        position_before = agent.position

        history_before = agent.history.copy()

        direction_before = (
            agent.dx,
            agent.dy,
        )

        x, y = position_before

        blocked_target = (x - 1, y - 1)

        # Introduce a controlled obstacle for this test.

        self.fixture.grid.inaccessible_mask[
            blocked_target[1],
            blocked_target[0],
        ] = True

        # The initial heading is (-1, -1), so DT attempts
        # to move to the newly blocked forward cell.

        first = self.run_behavior(
            Behavior.DT
        )

        self.assertFalse(first.success)
        self.assertFalse(first.moved)

        self.assertEqual(
            agent.position,
            position_before,
        )

        self.assertEqual(
            agent.history,
            history_before,
        )

        self.assertEqual(
            (agent.dx, agent.dy),
            direction_before,
        )

        self.assertEqual(
            self.context.state.previous_position,
            agent.position,
        )

        target = (x + 1, y)

        with patch(
            "app.abm_reproduction.strategies."
            "direction_traveling.random_walking_candidate",
            return_value=target,
        ) as fallback:

            second = self.run_behavior(
                Behavior.DT
            )

            fallback.assert_called_once_with(
                agent,
                self.context.rng,
            )

        self.assertTrue(second.success)
        self.assertTrue(second.moved)

        self.assertEqual(
            second.position,
            target,
        )

        self.assertEqual(
            agent.history,
            history_before + [position_before],
        )

        self.assert_common_state(
            [first, second]
        )

    # --------------------------------------------------------
    # All six behaviors in one prescribed sequence
    # --------------------------------------------------------

    def test_all_six_behaviors_share_common_state(self):

        sequence = [
            Behavior.RW,
            Behavior.RT,
            Behavior.DT,
            Behavior.SP,
            Behavior.VE,
            Behavior.BT,
        ]

        initial_history = (
            self.context.agent.history.copy()
        )

        expected_history = initial_history.copy()

        records = self.run_sequence(
            sequence
        )

        self.assertEqual(
            [
                record.behavior
                for record in records
            ],
            sequence,
        )

        for record in records:

            if record.moved:

                self.assertTrue(
                    record.success
                )

                expected_history.append(
                    record.previous_position
                )

            dx = (
                record.position[0]
                - record.previous_position[0]
            )

            dy = (
                record.position[1]
                - record.previous_position[1]
            )

            self.assertLessEqual(
                abs(dx),
                1,
            )

            self.assertLessEqual(
                abs(dy),
                1,
            )

            if not record.success:

                self.assertFalse(
                    record.moved
                )

        self.assertEqual(
            self.context.agent.history,
            expected_history,
        )

        self.assertTrue(
            records[3].success
        )

        self.assertFalse(
            records[3].moved
        )

        self.assertEqual(
            self.context.backtrack.last_step_count,
            6,
        )

        self.assert_common_state(
            records
        )

    # --------------------------------------------------------
    # Failed BT -> retry
    # --------------------------------------------------------

    def test_failed_bt_retries_pending_target(self):

        agent = self.context.agent

        target = (
            self.context.state.previous_position
        )

        position_before = agent.position

        history_before = agent.history.copy()

        self.fixture.grid.inaccessible_mask[
            target[1],
            target[0],
        ] = True

        first = self.run_behavior(
            Behavior.BT
        )

        self.assertFalse(first.success)
        self.assertFalse(first.moved)

        self.assertEqual(
            self.context.backtrack.pending_target,
            target,
        )

        self.assertEqual(
            self.context.backtrack.index,
            len(history_before) - 1,
        )

        self.assertEqual(
            self.context.backtrack.last_step_count,
            1,
        )

        self.assertEqual(
            agent.history,
            history_before,
        )

        # Restore accessibility before retrying BT.

        self.fixture.grid.inaccessible_mask[
            target[1],
            target[0],
        ] = False

        second = self.run_behavior(
            Behavior.BT
        )

        self.assertTrue(second.success)
        self.assertTrue(second.moved)

        self.assertEqual(
            second.position,
            target,
        )

        self.assertIsNone(
            self.context.backtrack.pending_target
        )

        self.assertEqual(
            self.context.backtrack.index,
            len(history_before) - 2,
        )

        self.assertEqual(
            agent.history,
            history_before + [position_before],
        )

        self.assert_common_state(
            [first, second]
        )

    # --------------------------------------------------------
    # Failed BT -> SP -> new BT
    # --------------------------------------------------------

    def test_interrupted_bt_discards_old_pending_target(self):

        agent = self.context.agent

        target = (
            self.context.state.previous_position
        )

        position_before = agent.position

        history_before = agent.history.copy()

        self.fixture.grid.inaccessible_mask[
            target[1],
            target[0],
        ] = True

        first = self.run_behavior(
            Behavior.BT
        )

        self.assertFalse(first.success)

        self.assertEqual(
            self.context.backtrack.pending_target,
            target,
        )

        second = self.run_behavior(
            Behavior.SP
        )

        self.assertTrue(second.success)
        self.assertFalse(second.moved)

        # The old target is accessible again, but the next
        # BT must start a new backtracking sequence.

        self.fixture.grid.inaccessible_mask[
            target[1],
            target[0],
        ] = False

        third = self.run_behavior(
            Behavior.BT
        )

        self.assertTrue(third.success)
        self.assertFalse(third.moved)

        self.assertEqual(
            third.position,
            position_before,
        )

        self.assertEqual(
            agent.history,
            history_before,
        )

        self.assertIsNone(
            self.context.backtrack.pending_target
        )

        self.assertEqual(
            self.context.backtrack.index,
            len(history_before) - 1,
        )

        self.assertEqual(
            self.context.backtrack.last_step_count,
            3,
        )

        self.assert_common_state(
            [first, second, third]
        )


# ============================================================
# 9. Reproducibility and execution independence tests
# ============================================================

class ReproducibilityIntegrationTests(
    unittest.TestCase
):

    def setUp(self):

        self.fixture = create_fixture(
            PAPER_CELL_SIZE_M
        )

        self.uniform_pmf = {
            behavior.value: 1.0 / 6.0
            for behavior in Behavior
        }

    # --------------------------------------------------------
    # Shared verification helpers
    # --------------------------------------------------------

    def make_one_hot_pmf(
        self,
        selected_behavior,
    ):

        return {
            behavior.value: (
                1.0
                if behavior is selected_behavior
                else 0.0
            )
            for behavior in Behavior
        }

    def snapshot_context(
        self,
        context,
    ):
        """Capture independent copies of mutable state."""

        return (
            deepcopy(context.agent),
            deepcopy(context.state),
            deepcopy(context.backtrack),
            deepcopy(
                context.rng.bit_generator.state
            ),
        )

    def assert_contexts_equal(
        self,
        actual,
        expected,
    ):

        self.assertEqual(
            self.snapshot_context(actual),
            self.snapshot_context(expected),
        )

    def run_chunks(
        self,
        context,
        pmf,
        chunks,
    ):
        """Execute multiple chunks without reinitialization."""

        records = []

        for num_steps in chunks:

            chunk_records = run_mixed_steps(
                self.fixture,
                context,
                pmf,
                num_steps=num_steps,
            )

            self.assertEqual(
                len(chunk_records),
                num_steps,
            )

            records.extend(
                chunk_records
            )

        return records

    # --------------------------------------------------------
    # 1. Same-seed reproducibility
    # --------------------------------------------------------

    def test_same_seed_reproduces_full_trajectory(self):

        first = create_context(
            self.fixture,
            seed=42,
        )

        second = create_context(
            self.fixture,
            seed=42,
        )

        first_records = run_mixed_steps(
            self.fixture,
            first,
            self.uniform_pmf,
            num_steps=1000,
        )

        second_records = run_mixed_steps(
            self.fixture,
            second,
            self.uniform_pmf,
            num_steps=1000,
        )

        self.assertEqual(
            len(first_records),
            1000,
        )

        self.assertEqual(
            first_records,
            second_records,
        )

        self.assert_contexts_equal(
            first,
            second,
        )

        self.assertEqual(
            first.state.step_count,
            1000,
        )

    # --------------------------------------------------------
    # 2. Reproducibility across multiple seeds
    # --------------------------------------------------------

    def test_multiple_seeds_are_reproducible(self):

        seeds = [
            0,
            7,
            42,
            2022,
            2026,
        ]

        for seed in seeds:

            with self.subTest(seed=seed):

                first = create_context(
                    self.fixture,
                    seed=seed,
                )

                second = create_context(
                    self.fixture,
                    seed=seed,
                )

                first_records = run_mixed_steps(
                    self.fixture,
                    first,
                    self.uniform_pmf,
                    num_steps=200,
                )

                second_records = run_mixed_steps(
                    self.fixture,
                    second,
                    self.uniform_pmf,
                    num_steps=200,
                )

                self.assertEqual(
                    first_records,
                    second_records,
                )

                self.assert_contexts_equal(
                    first,
                    second,
                )

    # --------------------------------------------------------
    # 3. Different-seed trajectory diversity
    # --------------------------------------------------------

    def test_different_seeds_generate_diverse_trajectories(self):

        seeds = [
            0,
            7,
            42,
            2022,
            2026,
        ]

        trajectories = set()

        for seed in seeds:

            context = create_context(
                self.fixture,
                seed=seed,
            )

            records = run_mixed_steps(
                self.fixture,
                context,
                self.uniform_pmf,
                num_steps=200,
            )

            trajectory = tuple(
                record.position
                for record in records
            )

            trajectories.add(
                trajectory
            )

            self.assertEqual(
                len(records),
                200,
            )

            self.assertEqual(
                context.state.step_count,
                200,
            )

            self.assertTrue(
                all(
                    self.fixture.grid.is_accessible(
                        *record.position
                    )
                    for record in records
                )
            )

        # The selected seeds must not all collapse
        # to the same spatial trajectory.

        self.assertGreater(
            len(trajectories),
            1,
        )

    # --------------------------------------------------------
    # 4. Full execution vs chunked execution
    # --------------------------------------------------------

    def test_chunked_execution_matches_full_execution(self):

        full = create_context(
            self.fixture,
            seed=42,
        )

        chunked = create_context(
            self.fixture,
            seed=42,
        )

        full_records = run_mixed_steps(
            self.fixture,
            full,
            self.uniform_pmf,
            num_steps=1000,
        )

        chunks = [
            100,
            250,
            150,
            500,
        ]

        chunked_records = self.run_chunks(
            chunked,
            self.uniform_pmf,
            chunks,
        )

        self.assertEqual(
            sum(chunks),
            1000,
        )

        self.assertEqual(
            len(chunked_records),
            1000,
        )

        self.assertEqual(
            full_records,
            chunked_records,
        )

        self.assert_contexts_equal(
            full,
            chunked,
        )

        self.assertEqual(
            [
                record.step
                for record in chunked_records
            ],
            list(range(1, 1001)),
        )

    # --------------------------------------------------------
    # 5. Chunked execution including zero-step chunks
    # --------------------------------------------------------

    def test_zero_step_chunks_preserve_execution(self):

        full = create_context(
            self.fixture,
            seed=7,
        )

        chunked = create_context(
            self.fixture,
            seed=7,
        )

        full_records = run_mixed_steps(
            self.fixture,
            full,
            self.uniform_pmf,
            num_steps=300,
        )

        chunks = [
            0,
            100,
            0,
            50,
            0,
            150,
            0,
        ]

        chunked_records = []

        for num_steps in chunks:

            before = self.snapshot_context(
                chunked
            )

            records = run_mixed_steps(
                self.fixture,
                chunked,
                self.uniform_pmf,
                num_steps=num_steps,
            )

            if num_steps == 0:

                self.assertEqual(
                    records,
                    [],
                )

                self.assertEqual(
                    self.snapshot_context(chunked),
                    before,
                )

            chunked_records.extend(
                records
            )

        self.assertEqual(
            full_records,
            chunked_records,
        )

        self.assert_contexts_equal(
            full,
            chunked,
        )

    # --------------------------------------------------------
    # 6. Backtracking continuity across chunk boundaries
    # --------------------------------------------------------

    def test_chunk_boundary_preserves_backtracking(self):

        full = create_context(
            self.fixture,
            seed=42,
        )

        chunked = create_context(
            self.fixture,
            seed=42,
        )

        dt_pmf = self.make_one_hot_pmf(
            Behavior.DT
        )

        bt_pmf = self.make_one_hot_pmf(
            Behavior.BT
        )

        # Build the same forward movement history.

        full_forward = run_mixed_steps(
            self.fixture,
            full,
            dt_pmf,
            num_steps=8,
        )

        chunked_forward = run_mixed_steps(
            self.fixture,
            chunked,
            dt_pmf,
            num_steps=8,
        )

        self.assertEqual(
            full_forward,
            chunked_forward,
        )

        self.assertTrue(
            all(
                record.success
                and record.moved
                for record in full_forward
            )
        )

        original_history = (
            full.agent.history.copy()
        )

        self.assertEqual(
            len(original_history),
            9,
        )

        # Reference: execute all BT steps at once.

        full_backtrack = run_mixed_steps(
            self.fixture,
            full,
            bt_pmf,
            num_steps=12,
        )

        # Alternative: interrupt execution after 3 BT steps.

        first_chunk = run_mixed_steps(
            self.fixture,
            chunked,
            bt_pmf,
            num_steps=3,
        )

        self.assertEqual(
            chunked.backtrack.index,
            len(original_history) - 4,
        )

        self.assertEqual(
            chunked.backtrack.last_step_count,
            11,
        )

        before = self.snapshot_context(
            chunked
        )

        zero_chunk = run_mixed_steps(
            self.fixture,
            chunked,
            bt_pmf,
            num_steps=0,
        )

        self.assertEqual(
            zero_chunk,
            [],
        )

        self.assertEqual(
            self.snapshot_context(chunked),
            before,
        )

        remaining_chunks = self.run_chunks(
            chunked,
            bt_pmf,
            [2, 7],
        )

        chunked_backtrack = (
            first_chunk
            + remaining_chunks
        )

        self.assertEqual(
            full_backtrack,
            chunked_backtrack,
        )

        self.assert_contexts_equal(
            full,
            chunked,
        )

        # The original movement history is retraced.

        self.assertEqual(
            [
                record.position
                for record in full_backtrack[:9]
            ],
            list(reversed(original_history)),
        )

        # After history exhaustion, remain at the IPP.

        self.assertTrue(
            all(
                record.position == (50, 50)
                and record.success
                and not record.moved
                for record in full_backtrack[9:]
            )
        )

        self.assertEqual(
            full.agent.position,
            (50, 50),
        )

        self.assertEqual(
            full.state.step_count,
            20,
        )

    # --------------------------------------------------------
    # 7. Independent agent state
    # --------------------------------------------------------

    def test_running_one_agent_does_not_modify_another(self):

        first = create_context(
            self.fixture,
            seed=42,
        )

        second = create_context(
            self.fixture,
            seed=42,
        )

        second_before = self.snapshot_context(
            second
        )

        self.assertIsNot(
            first.agent,
            second.agent,
        )

        self.assertIsNot(
            first.agent.history,
            second.agent.history,
        )

        self.assertIsNot(
            first.state,
            second.state,
        )

        self.assertIsNot(
            first.backtrack,
            second.backtrack,
        )

        self.assertIsNot(
            first.rng,
            second.rng,
        )

        run_mixed_steps(
            self.fixture,
            first,
            self.uniform_pmf,
            num_steps=300,
        )

        self.assertEqual(
            self.snapshot_context(second),
            second_before,
        )

        first_before = self.snapshot_context(
            first
        )

        run_mixed_steps(
            self.fixture,
            second,
            self.uniform_pmf,
            num_steps=100,
        )

        self.assertEqual(
            self.snapshot_context(first),
            first_before,
        )

        self.assertEqual(
            first.state.step_count,
            300,
        )

        self.assertEqual(
            second.state.step_count,
            100,
        )

    # --------------------------------------------------------
    # 8. Interleaved execution independence
    # --------------------------------------------------------

    def test_interleaved_execution_matches_isolated_execution(self):

        seeds = [
            42,
            7,
            2022,
        ]

        isolated = {
            seed: create_context(
                self.fixture,
                seed=seed,
            )
            for seed in seeds
        }

        interleaved = {
            seed: create_context(
                self.fixture,
                seed=seed,
            )
            for seed in seeds
        }

        isolated_records = {}

        for seed in seeds:

            isolated_records[seed] = run_mixed_steps(
                self.fixture,
                isolated[seed],
                self.uniform_pmf,
                num_steps=300,
            )

        interleaved_records = {
            seed: []
            for seed in seeds
        }

        # Alternate between independent agents.

        for num_steps in [100, 50, 150]:

            for seed in seeds:

                records = run_mixed_steps(
                    self.fixture,
                    interleaved[seed],
                    self.uniform_pmf,
                    num_steps=num_steps,
                )

                interleaved_records[seed].extend(
                    records
                )

        for seed in seeds:

            with self.subTest(seed=seed):

                self.assertEqual(
                    isolated_records[seed],
                    interleaved_records[seed],
                )

                self.assert_contexts_equal(
                    isolated[seed],
                    interleaved[seed],
                )

                self.assertEqual(
                    interleaved[seed].state.step_count,
                    300,
                )

    # --------------------------------------------------------
    # 9. Agent execution order independence
    # --------------------------------------------------------

    def test_agent_execution_order_does_not_change_results(self):

        seeds = [
            0,
            7,
            42,
            2022,
            2026,
        ]

        def execute_batch(order):

            results = {}

            for seed in order:

                context = create_context(
                    self.fixture,
                    seed=seed,
                )

                records = run_mixed_steps(
                    self.fixture,
                    context,
                    self.uniform_pmf,
                    num_steps=200,
                )

                results[seed] = (
                    records,
                    self.snapshot_context(context),
                )

            return results

        forward = execute_batch(
            seeds
        )

        reverse = execute_batch(
            list(reversed(seeds))
        )

        shuffled = execute_batch(
            [42, 2026, 0, 2022, 7]
        )

        self.assertEqual(
            forward,
            reverse,
        )

        self.assertEqual(
            forward,
            shuffled,
        )


# ============================================================
# 10. Time policy and map immutability integration tests
# ============================================================

class TimeAndMapIntegrationTests(unittest.TestCase):

    def setUp(self):

        self.uniform_pmf = {
            behavior.value: 1.0 / 6.0
            for behavior in Behavior
        }

        self.cell_sizes = (
            PAPER_CELL_SIZE_M,
            10.0,
        )

    # --------------------------------------------------------
    # Shared verification helpers
    # --------------------------------------------------------

    def make_one_hot_pmf(self, selected_behavior):

        return {
            behavior.value: (
                1.0
                if behavior is selected_behavior
                else 0.0
            )
            for behavior in Behavior
        }

    def map_arrays(self, fixture):

        return {
            "valid": fixture.grid.valid_mask,
            "inaccessible": fixture.grid.inaccessible_mask,
            "linear": fixture.linear_feature_mask,
            "elevation": fixture.elevation,
        }

    def snapshot_map(self, fixture):
        """Capture map values and array properties."""

        return {
            name: {
                "reference": array,
                "values": array.copy(),
                "shape": array.shape,
                "dtype": array.dtype,
                "writeable": array.flags.writeable,
            }
            for name, array in (
                self.map_arrays(fixture).items()
            )
        }

    def assert_map_unchanged(self, fixture, snapshot):

        arrays = self.map_arrays(fixture)

        self.assertEqual(
            set(arrays),
            set(snapshot),
        )

        for name, array in arrays.items():

            with self.subTest(array=name):

                original = snapshot[name]

                self.assertIs(
                    array,
                    original["reference"],
                )

                self.assertEqual(
                    array.shape,
                    original["shape"],
                )

                self.assertEqual(
                    array.dtype,
                    original["dtype"],
                )

                self.assertEqual(
                    array.flags.writeable,
                    original["writeable"],
                )

                np.testing.assert_array_equal(
                    array,
                    original["values"],
                )

    def trajectory_distance(self, records, cell_size):
        """Calculate physical distance independently."""

        return math.fsum(
            math.hypot(
                record.position[0]
                - record.previous_position[0],

                record.position[1]
                - record.previous_position[1],
            )
            * cell_size

            for record in records
        )

    # --------------------------------------------------------
    # 1. Resolution-adjusted time policy
    # --------------------------------------------------------

    def test_resolution_adjusted_time_policy(self):

        expected_speed = (
            (20000.0 / 3000.0)
            * 850.0
            / 3600.0
        )

        for cell_size in self.cell_sizes:

            with self.subTest(cell_size=cell_size):

                fixture = create_fixture(cell_size)

                policy = fixture.policy

                expected_rate = (
                    850.0
                    * (20000.0 / 3000.0)
                    / cell_size
                )

                self.assertAlmostEqual(
                    policy.steps_per_hour,
                    expected_rate,
                    places=10,
                )

                self.assertAlmostEqual(
                    policy.seconds_per_step,
                    3600.0 / expected_rate,
                    places=10,
                )

                self.assertAlmostEqual(
                    policy.axial_speed_mps,
                    expected_speed,
                    places=10,
                )

                self.assertAlmostEqual(
                    policy.diagonal_speed_mps,
                    math.sqrt(2) * expected_speed,
                    places=10,
                )

    # --------------------------------------------------------
    # 2. Equal step counts across resolutions
    # --------------------------------------------------------

    def test_equal_step_counts_scale_time_and_distance(self):

        results = []

        for cell_size in self.cell_sizes:

            fixture = create_fixture(cell_size)

            context = create_context(
                fixture,
                seed=42,
            )

            records = run_mixed_steps(
                fixture,
                context,
                self.uniform_pmf,
                num_steps=1000,
            )

            results.append(
                (
                    records,
                    context.agent.elapsed_seconds,
                    self.trajectory_distance(
                        records,
                        cell_size,
                    ),
                )
            )

        paper_records, paper_time, paper_distance = (
            results[0]
        )

        eval_records, eval_time, eval_distance = (
            results[1]
        )

        self.assertEqual(
            len(paper_records),
            1000,
        )

        self.assertEqual(
            len(eval_records),
            1000,
        )

        for paper, evaluation in zip(
            paper_records,
            eval_records,
        ):

            self.assertEqual(
                paper.behavior,
                evaluation.behavior,
            )

            self.assertEqual(
                paper.previous_position,
                evaluation.previous_position,
            )

            self.assertEqual(
                paper.position,
                evaluation.position,
            )

            self.assertEqual(
                paper.success,
                evaluation.success,
            )

            self.assertEqual(
                paper.moved,
                evaluation.moved,
            )

            self.assertAlmostEqual(
                evaluation.elapsed_seconds,
                paper.elapsed_seconds * 1.5,
                places=8,
            )

        self.assertAlmostEqual(
            eval_time / paper_time,
            1.5,
            places=10,
        )

        self.assertGreater(
            paper_distance,
            0.0,
        )

        self.assertAlmostEqual(
            eval_distance / paper_distance,
            1.5,
            places=10,
        )

    # --------------------------------------------------------
    # 3. Physical movement distances
    # --------------------------------------------------------

    def test_physical_movement_distances(self):

        origin = (50, 50)

        for cell_size in self.cell_sizes:

            fixture = create_fixture(cell_size)

            policy = fixture.policy

            cases = (
                ((51, 50), cell_size),
                ((49, 50), cell_size),
                ((50, 51), cell_size),
                ((50, 49), cell_size),
                ((51, 51), math.sqrt(2) * cell_size),
                ((49, 49), math.sqrt(2) * cell_size),
                ((51, 49), math.sqrt(2) * cell_size),
                ((49, 51), math.sqrt(2) * cell_size),
                ((50, 50), 0.0),
            )

            for target, expected in cases:

                with self.subTest(
                    cell_size=cell_size,
                    target=target,
                ):

                    actual = policy.movement_distance_m(
                        origin,
                        target,
                    )

                    self.assertAlmostEqual(
                        actual,
                        expected,
                        places=10,
                    )

    # --------------------------------------------------------
    # 4. Equal physical time and distance
    # --------------------------------------------------------

    def test_equal_physical_time_matches_dt_distance(self):

        results = []

        pmf = self.make_one_hot_pmf(
            Behavior.DT
        )

        for cell_size, num_steps in (
            (PAPER_CELL_SIZE_M, 30),
            (10.0, 20),
        ):

            fixture = create_fixture(cell_size)

            context = create_context(
                fixture,
                seed=42,
            )

            # Configure a controlled eastward heading.
            # This synthetic state is only for this test.

            context.agent.x = 20
            context.agent.y = 50

            context.agent.dx = 1
            context.agent.dy = 0

            context.agent.history = [
                (19, 50)
            ]

            context.state.previous_position = (
                19, 50
            )

            self.assertEqual(
                context.state.step_count,
                0,
            )

            records = run_mixed_steps(
                fixture,
                context,
                pmf,
                num_steps=num_steps,
            )

            self.assertEqual(
                len(records),
                num_steps,
            )

            self.assertTrue(
                all(
                    record.success
                    and record.moved
                    for record in records
                )
            )

            self.assertEqual(
                [
                    record.position
                    for record in records
                ],
                [
                    (20 + step, 50)
                    for step in range(
                        1,
                        num_steps + 1,
                    )
                ],
            )

            distance = self.trajectory_distance(
                records,
                cell_size,
            )

            self.assertAlmostEqual(
                distance,
                200.0,
                places=10,
            )

            results.append(
                (
                    context.agent.elapsed_seconds,
                    distance,
                )
            )

        self.assertAlmostEqual(
            results[0][0],
            results[1][0],
            places=10,
        )

        self.assertAlmostEqual(
            results[0][1],
            results[1][1],
            places=10,
        )

    # --------------------------------------------------------
    # 5. Time budget conversion
    # --------------------------------------------------------

    def test_time_budget_conversion(self):

        budgets = (
            0.0,
            1.0,
            60.0,
            600.0,
            3600.0,
            21600.0,
            360000.0,
        )

        for cell_size in self.cell_sizes:

            fixture = create_fixture(cell_size)

            policy = fixture.policy

            for seconds in budgets:

                with self.subTest(
                    cell_size=cell_size,
                    seconds=seconds,
                ):

                    steps = policy.steps_for_seconds(
                        seconds
                    )

                    elapsed = policy.elapsed_seconds(
                        steps
                    )

                    self.assertGreaterEqual(
                        steps,
                        0,
                    )

                    self.assertLessEqual(
                        elapsed,
                        seconds + 1e-8,
                    )

                    self.assertLess(
                        seconds - elapsed,
                        policy.seconds_per_step + 1e-8,
                    )

    # --------------------------------------------------------
    # 6. Time advances for every attempted step
    # --------------------------------------------------------

    def test_time_advances_for_all_movement_outcomes(self):

        for cell_size in self.cell_sizes:

            with self.subTest(cell_size=cell_size):

                fixture = create_fixture(cell_size)

                context = create_context(
                    fixture,
                    seed=42,
                )

                records = run_mixed_steps(
                    fixture,
                    context,
                    self.uniform_pmf,
                    num_steps=1000,
                )

                moved = 0
                stayed = 0
                failed = 0

                previous_time = 0.0

                for record in records:

                    self.assertAlmostEqual(
                        record.elapsed_seconds
                        - previous_time,

                        fixture.policy.seconds_per_step,

                        places=9,
                    )

                    previous_time = (
                        record.elapsed_seconds
                    )

                    if record.moved:

                        self.assertTrue(
                            record.success
                        )

                        moved += 1

                    elif record.success:

                        stayed += 1

                    else:

                        failed += 1

                self.assertGreater(moved, 0)
                self.assertGreater(stayed, 0)
                self.assertGreater(failed, 0)

                self.assertEqual(
                    moved + stayed + failed,
                    1000,
                )

                self.assertAlmostEqual(
                    context.agent.elapsed_seconds,

                    fixture.policy.elapsed_seconds(
                        1000
                    ),

                    places=8,
                )

    # --------------------------------------------------------
    # 7. Map immutability during one-agent execution
    # --------------------------------------------------------

    def test_single_agent_preserves_map_arrays(self):

        for cell_size in self.cell_sizes:

            with self.subTest(cell_size=cell_size):

                fixture = create_fixture(cell_size)

                snapshot = self.snapshot_map(
                    fixture
                )

                config_before = deepcopy(
                    fixture.grid.config
                )

                policy_before = deepcopy(
                    fixture.policy
                )

                context = create_context(
                    fixture,
                    seed=42,
                )

                self.assert_map_unchanged(
                    fixture,
                    snapshot,
                )

                run_mixed_steps(
                    fixture,
                    context,
                    self.uniform_pmf,
                    num_steps=1000,
                )

                self.assert_map_unchanged(
                    fixture,
                    snapshot,
                )

                self.assertEqual(
                    fixture.grid.config,
                    config_before,
                )

                self.assertEqual(
                    fixture.policy,
                    policy_before,
                )

    # --------------------------------------------------------
    # 8. Shared map immutability
    # --------------------------------------------------------

    def test_multiple_agents_preserve_shared_map(self):

        for cell_size in self.cell_sizes:

            with self.subTest(cell_size=cell_size):

                fixture = create_fixture(cell_size)

                snapshot = self.snapshot_map(
                    fixture
                )

                contexts = [
                    create_context(
                        fixture,
                        seed=seed,
                    )
                    for seed in (
                        0, 7, 42, 2022, 2026
                    )
                ]

                self.assert_map_unchanged(
                    fixture,
                    snapshot,
                )

                for num_steps in (
                    100, 50, 150
                ):

                    for context in contexts:

                        run_mixed_steps(
                            fixture,
                            context,
                            self.uniform_pmf,
                            num_steps=num_steps,
                        )

                        self.assert_map_unchanged(
                            fixture,
                            snapshot,
                        )

                for context in contexts:

                    self.assertEqual(
                        context.state.step_count,
                        300,
                    )

    # --------------------------------------------------------
    # 9. Input PMF immutability
    # --------------------------------------------------------

    def test_execution_does_not_modify_input_pmf(self):

        fixture = create_fixture(
            PAPER_CELL_SIZE_M
        )

        pmfs = [
            self.uniform_pmf.copy(),

            {
                "RW": 0.055,
                "RT": 0.377,
                "DT": 0.559,
                "SP": 0.003,
                "VE": 0.006,
                "BT": 0.0,
            },
        ]

        pmfs.extend(
            self.make_one_hot_pmf(behavior)
            for behavior in Behavior
        )

        for index, pmf in enumerate(pmfs):

            with self.subTest(pmf_index=index):

                original = deepcopy(pmf)

                context = create_context(
                    fixture,
                    seed=42,
                )

                run_mixed_steps(
                    fixture,
                    context,
                    pmf,
                    num_steps=100,
                )

                self.assertEqual(
                    pmf,
                    original,
                )

                self.assertEqual(
                    list(pmf.items()),
                    list(original.items()),
                )


if __name__ == "__main__":

    unittest.main()
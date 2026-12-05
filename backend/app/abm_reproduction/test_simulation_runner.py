"""Regression tests for the production mixed-behavior simulation runner."""

import unittest
from dataclasses import fields, FrozenInstanceError
from unittest.mock import patch
from contextlib import ExitStack
from copy import deepcopy
from types import MappingProxyType

import numpy as np

from app.map_module.grid_spec import GridSpec
from . import simulation_runner as runner
from .grid import TerrainGrid
from .terrain_loader import ABMTerrain, config_from_grid_spec, agent_xy_to_lonlat

CELLS = (10.0, 20000.0 / 3000)
SEEDS = (0, 7, 42, 2022, 2026)
BEHAVIORS = tuple(runner.Behavior)
IPP = (50, 50)


def make_one_hot_pmf(behavior):
    return {b.value: float(b == behavior) for b in BEHAVIORS}


def make_terrain(cell=10.0, *, isolated=False):
    spec = GridSpec(grid_id='runner-test', crs='EPSG:32611',
                    origin_x=260000.0, origin_y=4190000.0,
                    cell_size_m=cell, rows=101, columns=101)
    config = config_from_grid_spec(spec)
    valid = np.ones(config.grid_shape, dtype=bool)
    valid[:10, :10] = False
    blocked = ~valid
    blocked[20:40, 60:70] = True
    if isolated:
        blocked[49:52, 49:52] = True
        blocked[50, 50] = False
    grid = TerrainGrid(config, valid, blocked)
    y, x = np.indices(config.grid_shape)
    elevation = (1500 + 2*y + x + 30*np.sin(x/10)).astype(np.float32)
    elevation[~valid] = np.nan
    linear = np.zeros_like(valid)
    linear[50, :] = linear[:, 50] = linear[:, 60] = True
    linear &= valid
    terrain = ABMTerrain(spec, config, grid, elevation, linear, {})
    for array in terrain_arrays(terrain):
        array.setflags(write=False)
    return terrain


def terrain_arrays(terrain):
    return (terrain.terrain_grid.valid_mask,
            terrain.terrain_grid.inaccessible_mask,
            terrain.elevation, terrain.linear_feature_mask)


def snapshot_context(c):
    return (c.agent.position, c.agent.dx, c.agent.dy, c.agent.behavior,
            c.agent.elapsed_seconds, tuple(c.agent.history),
            c.state.previous_position, c.state.step_count,
            c.backtrack.index, c.backtrack.last_step_count,
            c.backtrack.pending_target, deepcopy(c.rng.bit_generator.state),
            c.ipp, c.initialized_position, dict(c.pmf), c.seed,
            c.time_policy, id(c.terrain))


class SimulationRunnerFixture(unittest.TestCase):
    def setUp(self):
        self.terrain = make_terrain()
        self.original_arrays = tuple(a.copy() for a in terrain_arrays(self.terrain))
        self.addCleanup(self.assert_terrain_unchanged)

    def make_context(self, *, terrain=None, ipp=IPP, pmf=None, seed=42):
        return runner.create_simulation_context(
            self.terrain if terrain is None else terrain, ipp=ipp,
            pmf={b.value: 1/6 for b in BEHAVIORS} if pmf is None else pmf,
            seed=seed)

    def assert_context_equal(self, a, b):
        self.assertEqual(snapshot_context(a), snapshot_context(b))

    def assert_terrain_unchanged(self):
        for actual, expected in zip(terrain_arrays(self.terrain), self.original_arrays):
            np.testing.assert_array_equal(actual, expected)
            self.assertFalse(actual.flags.writeable)

    def assert_record_consistent(self, record, previous, step, terrain):
        self.assertEqual(record.step, step)
        self.assertEqual(record.previous_position, previous)
        self.assertTrue(terrain.terrain_grid.is_accessible(*record.position))
        self.assertLessEqual(max(abs(a-b) for a,b in zip(previous, record.position)), 1)
        self.assertEqual(record.moved, previous != record.position)
        if not record.success:
            self.assertFalse(record.moved)


class TestFixture(SimulationRunnerFixture):
    def test_geometry(self):
        for cell in CELLS:
            with self.subTest(cell=cell):
                t = make_terrain(cell)
                self.assertEqual(t.config.grid_shape, (101, 101))
                self.assertAlmostEqual(t.config.cell_size_m, cell)
                self.assertEqual(t.grid_spec.crs, 'EPSG:32611')

    def test_masks(self):
        valid, blocked, elevation, linear = terrain_arrays(self.terrain)
        self.assertEqual(int(valid.sum()), 10101)
        self.assertEqual(int(blocked.sum()), 300)
        self.assertEqual(int((valid & ~blocked).sum()), 9901)
        self.assertEqual(int(linear.sum()), 301)
        self.assertEqual(int((linear & blocked).sum()), 20)
        self.assertTrue(np.all(np.isnan(elevation[~valid])))
        self.assertTrue(np.all(np.isfinite(elevation[valid])))
        self.assertEqual(elevation.dtype, np.float32)
        for mask in (valid, blocked, linear):
            self.assertEqual(mask.dtype, np.bool_)

    def test_arrays_read_only(self):
        for array in terrain_arrays(self.terrain):
            with self.subTest(dtype=array.dtype):
                with self.assertRaises(ValueError):
                    array[50, 50] = 0

    def test_fresh_terrain_arrays(self):
        other = make_terrain()
        for a, b in zip(terrain_arrays(self.terrain), terrain_arrays(other)):
            self.assertFalse(np.shares_memory(a, b))
            np.testing.assert_array_equal(a, b)


class TestContextCreation(SimulationRunnerFixture):
    def test_initial_state(self):
        for cell in CELLS:
            t = make_terrain(cell)
            for seed in SEEDS:
                with self.subTest(cell=cell, seed=seed):
                    c = self.make_context(terrain=t, seed=seed)
                    self.assertIs(c.terrain, t)
                    self.assertEqual(c.ipp, IPP)
                    self.assertEqual(c.initialized_position, c.agent.position)
                    self.assertNotEqual(c.agent.position, IPP)
                    self.assertTrue(t.terrain_grid.can_move(IPP, c.agent.position))
                    self.assertEqual(tuple(c.agent.history), (IPP,))
                    self.assertEqual((c.agent.dx, c.agent.dy), tuple(a-b for a,b in zip(c.agent.position, IPP)))
                    self.assertEqual(c.state.previous_position, IPP)
                    self.assertEqual(c.state.step_count, 0)
                    self.assertEqual(c.agent.elapsed_seconds, 0)
                    self.assertEqual((c.backtrack.index, c.backtrack.last_step_count, c.backtrack.pending_target), (None, None, None))
                    self.assertAlmostEqual(c.time_policy.steps_per_hour, 850 if cell != 10 else 850*2/3)

    def test_initial_rng_reference(self):
        for ipp in (IPP, (0, 100), (59, 20)):
            candidates = [(ipp[0]+dx, ipp[1]+dy) for dy in (-1,0,1) for dx in (-1,0,1)
                          if (dx,dy) != (0,0) and self.terrain.terrain_grid.can_move(ipp, (ipp[0]+dx, ipp[1]+dy))]
            for seed in SEEDS:
                with self.subTest(ipp=ipp, seed=seed):
                    rng = np.random.default_rng(seed)
                    expected = candidates[int(rng.integers(len(candidates)))]
                    c = self.make_context(ipp=ipp, seed=seed)
                    self.assertEqual(c.agent.position, expected)
                    self.assertEqual(c.rng.bit_generator.state, rng.bit_generator.state)

    def test_numpy_integer_canonicalization(self):
        c = self.make_context(ipp=(np.int64(50), np.uint32(50)), seed=np.int64(7))
        self.assertEqual(c.ipp, IPP)
        self.assertTrue(all(type(v) is int for v in c.ipp))
        self.assertIs(type(c.seed), int)

    def test_pmf_copy_and_order(self):
        p = {b: np.float64(1/6) for b in reversed(BEHAVIORS)}
        c = self.make_context(pmf=p)
        self.assertIsInstance(c.pmf, MappingProxyType)
        self.assertEqual(tuple(c.pmf), tuple(b.value for b in BEHAVIORS))
        self.assertTrue(all(type(v) is float for v in c.pmf.values()))
        p.clear()
        self.assertEqual(dict(c.pmf), {b.value: 1/6 for b in BEHAVIORS})
        with self.assertRaises(TypeError):
            c.pmf['RW'] = 0

    def test_pmf_preserves_valid_near_unit_sum(self):
        p = make_one_hot_pmf(runner.Behavior.RW)
        p['RW'] = 1 - 5e-10
        self.assertEqual(dict(self.make_context(pmf=p).pmf), p)


class TestContextInputValidation(SimulationRunnerFixture):
    def test_invalid_terrain(self):
        for value in (None, {}, self.terrain.terrain_grid):
            with self.subTest(value=type(value)):
                with self.assertRaises(TypeError):
                    runner.create_simulation_context(value, ipp=IPP, pmf=make_one_hot_pmf(runner.Behavior.RW), seed=0)

    def test_invalid_seed_types(self):
        for value in (True, np.bool_(False), 1.0, '1', None, np.array(1)):
            with self.subTest(value=value), self.assertRaises(TypeError):
                self.make_context(seed=value)

    def test_negative_seed(self):
        for value in (-1, np.int64(-7)):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.make_context(seed=value)

    def test_invalid_ipp_types(self):
        for value in ([50,50], None, (True,50), (50,np.bool_(False)), (50.0,50), ('50',50)):
            with self.subTest(value=value), self.assertRaises(TypeError):
                self.make_context(ipp=value)

    def test_invalid_ipp_length(self):
        for value in ((), (50,), (50,50,50)):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.make_context(ipp=value)

    def test_outside_ipp(self):
        for value in ((-1,50),(101,50),(50,-1),(50,101)):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'outside'):
                self.make_context(ipp=value)

    def test_inaccessible_ipp(self):
        for value in ((0,0),(60,20)):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'inaccessible'):
                self.make_context(ipp=value)

    def test_isolated_ipp(self):
        with self.assertRaisesRegex(ValueError, 'No accessible adjacent'):
            self.make_context(terrain=make_terrain(isolated=True))

    def test_invalid_pmf_container(self):
        for value in ([], 1, 'RW'):
            with self.subTest(value=value), self.assertRaises(TypeError):
                self.make_context(pmf=value)

    def test_invalid_pmf_keys(self):
        p = make_one_hot_pmf(runner.Behavior.RW)
        for value, error in (({'RW':1}, ValueError), (dict(p, extra=0), ValueError), ({**p, 1:0}, TypeError)):
            with self.subTest(value=value), self.assertRaises(error):
                self.make_context(pmf=value)

    def test_invalid_pmf_values(self):
        for value, error in ((True,TypeError), ('1',TypeError), (np.nan,ValueError), (np.inf,ValueError), (-1,ValueError), (.5,ValueError)):
            p = make_one_hot_pmf(runner.Behavior.RW)
            p['RW'] = value
            with self.subTest(value=value), self.assertRaises(error):
                self.make_context(pmf=p)


class TestGeographicContextCreation(SimulationRunnerFixture):
    def test_cell_center_equivalence(self):
        for cell in CELLS:
            t = make_terrain(cell)
            for ipp in (IPP, (0,100), (59,20)):
                with self.subTest(cell=cell, ipp=ipp):
                    lon, lat = agent_xy_to_lonlat(t, *ipp)
                    p = make_one_hot_pmf(runner.Behavior.DT)
                    a = runner.create_simulation_context_from_lonlat(t, lon=lon, lat=lat, pmf=p, seed=42)
                    b = self.make_context(terrain=t, ipp=ipp, pmf=p)
                    self.assert_context_equal(a,b)

    def test_outside(self):
        with self.assertRaisesRegex(ValueError, 'outside'):
            runner.create_simulation_context_from_lonlat(self.terrain, lon=0, lat=0, pmf=make_one_hot_pmf(runner.Behavior.RW), seed=0)

    def test_no_snapping(self):
        for ipp in ((0,0),(60,20)):
            lon, lat = agent_xy_to_lonlat(self.terrain, *ipp)
            with self.subTest(ipp=ipp), self.assertRaisesRegex(ValueError, 'inaccessible'):
                runner.create_simulation_context_from_lonlat(self.terrain, lon=lon, lat=lat, pmf=make_one_hot_pmf(runner.Behavior.RW), seed=0)

    def test_invalid_coordinates(self):
        for lon,lat,error in ((True,37,TypeError), ('1',37,TypeError), (np.nan,37,ValueError), (181,37,ValueError), (0,91,ValueError)):
            with self.subTest(lon=lon,lat=lat), self.assertRaises(error):
                runner.create_simulation_context_from_lonlat(self.terrain, lon=lon, lat=lat, pmf=make_one_hot_pmf(runner.Behavior.RW), seed=0)


class TestContextIndependence(SimulationRunnerFixture):
    def test_owned_state(self):
        a,b = self.make_context(),self.make_context()
        self.assert_context_equal(a,b)
        self.assertIs(a.terrain,b.terrain)
        for name in ('agent','state','backtrack','rng','pmf'):
            self.assertIsNot(getattr(a,name),getattr(b,name))
        self.assertIsNot(a.agent.history,b.agent.history)

    def test_mutation_isolation(self):
        a,b = self.make_context(),self.make_context()
        before = snapshot_context(b)
        a.agent.history.append((1,1))
        a.state.step_count += 1
        a.backtrack.index = 0
        a.rng.random()
        self.assertEqual(snapshot_context(b),before)

    def test_execution_isolation_and_reproducibility(self):
        for seed in SEEDS:
            with self.subTest(seed=seed):
                a,b = self.make_context(seed=seed),self.make_context(seed=seed)
                before = snapshot_context(b)
                first = runner.run_simulation_steps(a,100)
                self.assertEqual(snapshot_context(b),before)
                second = runner.run_simulation_steps(b,100)
                self.assertEqual(first,second)
                self.assert_context_equal(a,b)


STRATEGIES = dict(zip(BEHAVIORS, (
    'random_walking_step', 'route_traveling_step', 'direction_traveling_step',
    'staying_put_step', 'view_enhancing_step', 'backtracking_step',
)))


class TestBehaviorDispatch(SimulationRunnerFixture):
    def test_exact_strategy_and_arguments(self):
        for behavior in BEHAVIORS:
            for success in (True, False):
                with self.subTest(behavior=behavior, success=success), ExitStack() as stack:
                    c = self.make_context()
                    before = snapshot_context(c)
                    mocks = {b: stack.enter_context(patch.object(runner, name, return_value=success))
                             for b, name in STRATEGIES.items()}
                    self.assertIs(runner._dispatch_behavior(c, behavior), success)
                    expected = dict(agent=c.agent, grid=c.terrain.terrain_grid)
                    if behavior is runner.Behavior.BT:
                        expected.update(backtrack=c.backtrack, state=c.state)
                    else:
                        expected.update(previous_position=c.state.previous_position, rng=c.rng)
                        if behavior is runner.Behavior.RT:
                            expected['linear_feature_mask'] = c.terrain.linear_feature_mask
                        if behavior is runner.Behavior.VE:
                            expected['elevation'] = c.terrain.elevation
                    selected = mocks[behavior]
                    self.assertEqual(selected.call_count, 1)
                    self.assertEqual(selected.call_args.args, ())
                    self.assertEqual(set(selected.call_args.kwargs), set(expected))
                    for key, value in expected.items():
                        self.assertIs(selected.call_args.kwargs[key], value)
                    for b, mock in mocks.items():
                        if b != behavior:
                            mock.assert_not_called()
                    self.assertEqual(snapshot_context(c), before)

    def test_invalid_behavior(self):
        c = self.make_context()
        before = snapshot_context(c)
        for value in ('RW', None, 0, True):
            with self.subTest(value=value), self.assertRaises(TypeError):
                runner._dispatch_behavior(c, value)
        self.assertEqual(snapshot_context(c), before)

    def test_strategy_exception_propagates(self):
        for b, name in STRATEGIES.items():
            c = self.make_context()
            before = snapshot_context(c)
            error = RuntimeError('strategy failure')
            with self.subTest(behavior=b), patch.object(runner, name, side_effect=error):
                with self.assertRaises(RuntimeError) as caught:
                    runner._dispatch_behavior(c, b)
                self.assertIs(caught.exception, error)
                self.assertEqual(snapshot_context(c), before)


class TestBehaviorSelection(SimulationRunnerFixture):
    def test_selection_then_dispatch_once(self):
        for success in (True, False):
            c = self.make_context()
            calls = []
            def select(**kwargs):
                self.assertIs(kwargs['pmf'], c.pmf)
                self.assertIs(kwargs['rng'], c.rng)
                calls.append('select')
                return runner.Behavior.RT
            def dispatch(**kwargs):
                self.assertIs(kwargs['context'], c)
                self.assertIs(kwargs['behavior'], runner.Behavior.RT)
                calls.append('dispatch')
                return success
            before = snapshot_context(c)
            with patch.object(runner, 'select_behavior', side_effect=select), patch.object(runner, '_dispatch_behavior', side_effect=dispatch):
                self.assertEqual(runner._select_and_dispatch_behavior(c), (runner.Behavior.RT, success))
            self.assertEqual(calls, ['select', 'dispatch'])
            self.assertEqual(snapshot_context(c), before)

    def test_selection_exception_prevents_dispatch(self):
        c = self.make_context()
        with patch.object(runner, 'select_behavior', side_effect=RuntimeError('selection')), patch.object(runner, '_dispatch_behavior') as dispatch:
            with self.assertRaisesRegex(RuntimeError, 'selection'):
                runner._select_and_dispatch_behavior(c)
            dispatch.assert_not_called()

    def test_real_selection_rng(self):
        for seed in SEEDS:
            c = self.make_context(seed=seed)
            ref = deepcopy(c.rng)
            with patch.object(runner, '_dispatch_behavior', return_value=True):
                for _ in range(100):
                    expected = BEHAVIORS[int(ref.choice(6, p=[1/6]*6))]
                    self.assertEqual(runner._select_and_dispatch_behavior(c), (expected, True))
                self.assertEqual(c.rng.bit_generator.state, ref.bit_generator.state)


class TestSingleStepExecution(SimulationRunnerFixture):
    def test_one_hot_real_strategies(self):
        for cell in CELLS:
            t = make_terrain(cell)
            original = tuple(a.copy() for a in terrain_arrays(t))
            for b in BEHAVIORS:
                for seed in SEEDS:
                    with self.subTest(cell=cell, behavior=b, seed=seed):
                        c = self.make_context(terrain=t, pmf=make_one_hot_pmf(b), seed=seed)
                        ref = self.make_context(terrain=t, pmf=make_one_hot_pmf(b), seed=seed)
                        for step in range(1, 51):
                            previous = ref.agent.position
                            selected = runner.select_behavior(pmf=ref.pmf, rng=ref.rng)
                            self.assertIs(selected, b)
                            kwargs = dict(agent=ref.agent, grid=t.terrain_grid)
                            if b is runner.Behavior.BT:
                                kwargs.update(backtrack=ref.backtrack, state=ref.state)
                            else:
                                kwargs.update(previous_position=ref.state.previous_position, rng=ref.rng)
                                if b is runner.Behavior.RT:
                                    kwargs['linear_feature_mask'] = t.linear_feature_mask
                                if b is runner.Behavior.VE:
                                    kwargs['elevation'] = t.elevation
                            success = getattr(runner, STRATEGIES[b])(**kwargs)
                            ref.agent.behavior = b
                            ref.agent.elapsed_seconds += ref.time_policy.seconds_per_step
                            ref.state.previous_position = previous
                            ref.state.step_count += 1
                            r = runner.run_simulation_step(c)
                            self.assert_record_consistent(r, previous, step, t)
                            self.assertEqual(r, runner.SimulationStepRecord(step, b, previous, ref.agent.position, ref.agent.elapsed_seconds, success, previous != ref.agent.position))
                            self.assert_context_equal(c, ref)
            for a, old in zip(terrain_arrays(t), original):
                np.testing.assert_array_equal(a, old)
                self.assertFalse(a.flags.writeable)

    def test_stationary_advances_time_without_history(self):
        c = self.make_context(pmf=make_one_hot_pmf(runner.Behavior.SP))
        pos, history, heading = c.agent.position, tuple(c.agent.history), (c.agent.dx,c.agent.dy)
        r = runner.run_simulation_step(c)
        self.assertTrue(r.success)
        self.assertFalse(r.moved)
        self.assertEqual(c.agent.position, pos)
        self.assertEqual(tuple(c.agent.history), history)
        self.assertEqual((c.agent.dx,c.agent.dy), heading)
        self.assertEqual(c.state.previous_position, pos)
        self.assertEqual(c.state.step_count, 1)
        self.assertEqual(c.agent.elapsed_seconds, c.time_policy.seconds_per_step)

    def test_real_blocked_dt_advances_time(self):
        c = self.make_context(ipp=(59,20), pmf=make_one_hot_pmf(runner.Behavior.DT))
        # Set a consistent temporal heading toward the blocked rectangle.
        c.agent.x, c.agent.y = 59,20
        c.agent.dx, c.agent.dy = 1,0
        c.state.previous_position = (58,20)
        history = tuple(c.agent.history)
        r = runner.run_simulation_step(c)
        self.assertFalse(r.success)
        self.assertFalse(r.moved)
        self.assertEqual(r.position, (59,20))
        self.assertEqual(tuple(c.agent.history), history)
        self.assertEqual((c.agent.dx,c.agent.dy), (1,0))
        self.assertEqual(c.state.previous_position, (59,20))
        self.assertEqual(c.state.step_count, 1)
        self.assertEqual(c.agent.elapsed_seconds, c.time_policy.seconds_per_step)

    def test_mixed_history_and_time(self):
        for seed in SEEDS:
            c = self.make_context(seed=seed)
            history = list(c.agent.history)
            seen = set()
            for step in range(1,301):
                previous = c.agent.position
                elapsed = c.agent.elapsed_seconds
                r = runner.run_simulation_step(c)
                seen.add(r.behavior)
                self.assert_record_consistent(r, previous, step, c.terrain)
                if r.moved:
                    history.append(previous)
                    self.assertEqual((c.agent.dx,c.agent.dy), tuple(a-b for a,b in zip(r.position,previous)))
                self.assertEqual(r.elapsed_seconds, elapsed+c.time_policy.seconds_per_step)
                self.assertEqual(c.agent.behavior, r.behavior)
                self.assertEqual(c.state.previous_position, previous)
                self.assertEqual(c.state.step_count, step)
            self.assertEqual(c.agent.history, history)
            self.assertEqual(seen, set(BEHAVIORS))

    def test_invalid_context(self):
        for value in (None, {}, self.terrain):
            with self.subTest(value=type(value)), self.assertRaises(TypeError):
                runner.run_simulation_step(value)


class TestStepRecord(SimulationRunnerFixture):
    def test_fields_and_frozen(self):
        c = self.make_context()
        r = runner.run_simulation_step(c)
        self.assertEqual(tuple(f.name for f in fields(r)), ('step','behavior','previous_position','position','elapsed_seconds','success','moved'))
        for f in fields(r):
            with self.subTest(field=f.name), self.assertRaises(FrozenInstanceError):
                setattr(r, f.name, None)
        for pos in (r.position,r.previous_position):
            self.assertIsInstance(pos, tuple)
            self.assertTrue(all(type(v) is int for v in pos))
        self.assertIs(type(r.success), bool)
        self.assertIs(type(r.moved), bool)

    def test_record_preserved_after_later_execution(self):
        c = self.make_context()
        r = runner.run_simulation_step(c)
        before = tuple(getattr(r,f.name) for f in fields(r))
        runner.run_simulation_steps(c, 100)
        self.assertEqual(tuple(getattr(r,f.name) for f in fields(r)), before)


class TestContinuousExecution(SimulationRunnerFixture):
    def test_direct_step_equivalence(self):
        for cell in CELLS:
            terrain = make_terrain(cell)
            for seed in SEEDS:
                with self.subTest(cell=cell, seed=seed):
                    c = self.make_context(terrain=terrain, seed=seed)
                    ref = self.make_context(terrain=terrain, seed=seed)
                    for n in (0, 17, np.int64(83), 0):
                        start = c.state.step_count
                        result = runner.run_simulation_steps(c, n)
                        expected = tuple(runner.run_simulation_step(ref) for _ in range(n))
                        self.assertEqual(result.records, expected)
                        self.assertEqual((result.start_step, result.end_step), (start, start+n))
                        self.assert_context_equal(c, ref)

    def test_zero_preserves_state(self):
        c = self.make_context()
        runner.run_simulation_steps(c, 20)
        before = snapshot_context(c)
        with patch.object(runner, 'run_simulation_step') as step:
            result = runner.run_simulation_steps(c, 0)
            step.assert_not_called()
        self.assertEqual(result.records, ())
        self.assertEqual(result.start_step, result.end_step)
        self.assertEqual(snapshot_context(c), before)

    def test_invalid_steps(self):
        c = self.make_context()
        runner.run_simulation_steps(c, 10)
        before = snapshot_context(c)
        for value, error in [(v, TypeError) for v in (True, np.bool_(False), 1.0, '1', None, [], np.array(1))] + [(-1, ValueError), (np.int64(-1), ValueError)]:
            with self.subTest(value=value), patch.object(runner, 'run_simulation_step') as step:
                with self.assertRaises(error):
                    runner.run_simulation_steps(c, value)
                step.assert_not_called()
                self.assertEqual(snapshot_context(c), before)

    def test_invalid_context(self):
        for value in (None, {}, self.terrain):
            with self.subTest(value=type(value)), self.assertRaises(TypeError):
                runner.run_simulation_steps(value, 0)


def check_time_inputs(test, function, hours=False):
    c = test.make_context()
    runner.run_simulation_steps(c, 10)
    before = snapshot_context(c)
    invalid = [(v, TypeError) for v in (True, np.bool_(False), '1', None, [], np.array(1), 1j)]
    invalid += [(v, ValueError) for v in (-1, -0.1, float('nan'), float('inf'), -float('inf'), 10**400)]
    if hours:
        invalid.append((1e308, ValueError))
    for value, error in invalid:
        with test.subTest(value=value), patch.object(runner, 'run_simulation_steps') as execute:
            with test.assertRaises(error):
                function(c, value)
            execute.assert_not_called()
            test.assertEqual(snapshot_context(c), before)


def check_time_boundaries(test, function, scale):
    for cell in CELLS:
        terrain = make_terrain(cell)
        c = test.make_context(terrain=terrain)
        ref = test.make_context(terrain=terrain)
        unit = c.time_policy.seconds_per_step / scale
        cases = [(0, 0), (unit/2, 0), (unit, 1), (np.nextafter(unit, 0), 1),
                 (unit*(1-1e-7), 0), (unit*(1+1e-7), 1), (unit*3.5, 3),
                 (np.float64(60/scale), 9 if cell == 10 else 14),
                 (3600/scale, 566 if cell == 10 else 850)]
        for budget, n in cases:
            with test.subTest(cell=cell, budget=budget):
                with patch.object(runner, 'run_simulation_steps', wraps=runner.run_simulation_steps) as execute:
                    result = function(c, budget)
                    execute.assert_called_once_with(c, n)
                test.assertEqual(result, runner.run_simulation_steps(ref, n))
                test.assert_context_equal(c, ref)


class TestSecondsExecution(SimulationRunnerFixture):
    def test_boundaries_and_delegation(self):
        check_time_boundaries(self, runner.run_simulation_for_seconds, 1)

    def test_invalid_seconds(self):
        check_time_inputs(self, runner.run_simulation_for_seconds)

    def test_invalid_context(self):
        with self.assertRaises(TypeError):
            runner.run_simulation_for_seconds(None, 0)


class TestHoursExecution(SimulationRunnerFixture):
    def test_boundaries_and_delegation(self):
        check_time_boundaries(self, runner.run_simulation_for_hours, 3600)

    def test_invalid_hours(self):
        check_time_inputs(self, runner.run_simulation_for_hours, hours=True)

    def test_invalid_context(self):
        with self.assertRaises(TypeError):
            runner.run_simulation_for_hours(None, 0)

    def test_seconds_equivalence(self):
        for cell in CELLS:
            terrain = make_terrain(cell)
            a = self.make_context(terrain=terrain)
            b = self.make_context(terrain=terrain)
            for hours in (0, 1/60, 1/6, np.int64(1)):
                self.assertEqual(runner.run_simulation_for_hours(a, hours),
                                 runner.run_simulation_for_seconds(b, float(hours)*3600))
                self.assert_context_equal(a, b)


class TestSegmentedExecution(SimulationRunnerFixture):
    def test_mixed_interfaces(self):
        profiles = [make_one_hot_pmf(b) for b in BEHAVIORS]
        profiles += [{b.value: 1/6 for b in BEHAVIORS}, dict(zip((b.value for b in BEHAVIORS), (.055,.377,.559,.003,.006,0)))]
        for cell in CELLS:
            terrain = make_terrain(cell)
            original = [a.copy() for a in terrain_arrays(terrain)]
            for pmf in profiles:
                for seed in SEEDS:
                    with self.subTest(cell=cell, pmf=pmf, seed=seed):
                        c = self.make_context(terrain=terrain, pmf=pmf, seed=seed)
                        ref = self.make_context(terrain=terrain, pmf=pmf, seed=seed)
                        dt = c.time_policy.seconds_per_step
                        records = []
                        for function, budget in ((runner.run_simulation_steps, 0), (runner.run_simulation_for_seconds, 20*dt), (runner.run_simulation_for_hours, 30*dt/3600), (runner.run_simulation_for_hours, 0), (runner.run_simulation_steps, 50)):
                            records.extend(function(c, budget).records)
                        self.assertEqual(tuple(records), runner.run_simulation_steps(ref, 100).records)
                        self.assert_context_equal(c, ref)
            for a, expected in zip(terrain_arrays(terrain), original):
                np.testing.assert_array_equal(a, expected)
                self.assertFalse(a.flags.writeable)

    def test_absolute_targets_and_incremental_budget(self):
        for cell in CELLS:
            terrain = make_terrain(cell)
            a, b, c = [self.make_context(terrain=terrain) for _ in range(3)]
            targets = (566, 1133) if cell == 10 else (850, 1700)
            records = []
            for hours, target in enumerate(targets, 1):
                self.assertEqual(a.time_policy.steps_for_hours(hours), target)
                records.extend(runner.run_simulation_steps(a, target-a.state.step_count).records)
            batch = runner.run_simulation_for_hours(b, 2)
            self.assertEqual(tuple(records), batch.records)
            self.assert_context_equal(a, b)
            split = runner.run_simulation_for_hours(c, 1).records + runner.run_simulation_for_hours(c, 1).records
            self.assertEqual(len(split), 2*targets[0])
            self.assertEqual(split, batch.records[:len(split)])
            self.assertEqual(len(batch.records)-len(split), int(cell == 10))


class TestSimulationResult(SimulationRunnerFixture):
    def test_fields_and_continuity(self):
        c = self.make_context()
        for n in (0, 20, 0, 30):
            start = (c.state.step_count, c.agent.position, c.agent.elapsed_seconds)
            r = runner.run_simulation_steps(c, n)
            self.assertEqual(tuple(f.name for f in fields(r)), ('ipp','initialized_position','start_step','end_step','start_position','end_position','start_elapsed_seconds','end_elapsed_seconds','records'))
            self.assertEqual((r.ipp,r.initialized_position), (c.ipp,c.initialized_position))
            self.assertEqual((r.start_step,r.start_position,r.start_elapsed_seconds), start)
            self.assertEqual((r.end_step,r.end_position,r.end_elapsed_seconds), (c.state.step_count,c.agent.position,c.agent.elapsed_seconds))
            self.assertEqual(len(r.records), n)
            previous, elapsed = start[1:]
            for i, record in enumerate(r.records, start[0]+1):
                self.assert_record_consistent(record, previous, i, c.terrain)
                self.assertEqual(record.elapsed_seconds, elapsed+c.time_policy.seconds_per_step)
                previous, elapsed = record.position, record.elapsed_seconds
            self.assertEqual((previous, elapsed), (r.end_position,r.end_elapsed_seconds))

    def test_frozen_fields_and_containers(self):
        r = runner.run_simulation_steps(self.make_context(), 2)
        for f in fields(r):
            with self.subTest(field=f.name), self.assertRaises(FrozenInstanceError):
                setattr(r, f.name, None)
        self.assertIsInstance(r.records, tuple)
        with self.assertRaises(TypeError):
            r.records[0] = None
        for pos in (r.ipp,r.initialized_position,r.start_position,r.end_position):
            self.assertIsInstance(pos, tuple)
            self.assertEqual(len(pos), 2)
            self.assertTrue(all(type(v) is int for v in pos))

    def test_historical_preservation(self):
        from dataclasses import astuple
        a, b = self.make_context(), self.make_context()
        saved = []
        for n in (0, 20, 30):
            r = runner.run_simulation_steps(a, n)
            saved.append((r, astuple(r)))
            for old, value in saved:
                self.assertEqual(astuple(old), value)
        before = snapshot_context(a)
        runner.run_simulation_steps(b, 100)
        self.assertEqual(snapshot_context(a), before)
        for old, value in saved:
            self.assertEqual(astuple(old), value)
        runner.run_simulation_steps(a, 100)
        for old, value in saved:
            self.assertEqual(astuple(old), value)


class TestExecutionExceptions(SimulationRunnerFixture):
    def test_partial_segment_and_resume(self):
        real_step = runner.run_simulation_step
        for completed in (0, 3, 9):
            with self.subTest(completed=completed):
                c, ref = self.make_context(), self.make_context()
                error = RuntimeError('injected before step')
                calls = 0
                def injected(context):
                    nonlocal calls
                    calls += 1
                    if calls == completed+1:
                        raise error
                    return real_step(context)
                with patch.object(runner, 'run_simulation_step', side_effect=injected):
                    with self.assertRaises(RuntimeError) as caught:
                        runner.run_simulation_steps(c, 10)
                self.assertIs(caught.exception, error)
                self.assertEqual(calls, completed+1)
                runner.run_simulation_steps(ref, completed)
                self.assert_context_equal(c, ref)
                self.assertEqual(runner.run_simulation_steps(c, 5), runner.run_simulation_steps(ref, 5))
                self.assert_context_equal(c, ref)

    def test_time_wrappers_propagate_execution_error(self):
        c = self.make_context()
        before = snapshot_context(c)
        error = OverflowError('execution error, not conversion error')
        for function in (runner.run_simulation_for_seconds, runner.run_simulation_for_hours):
            with self.subTest(function=function.__name__), patch.object(runner, 'run_simulation_steps', side_effect=error):
                with self.assertRaises(OverflowError) as caught:
                    function(c, 1)
                self.assertIs(caught.exception, error)
                self.assertEqual(snapshot_context(c), before)


class TestRunnerCoverageEdges(SimulationRunnerFixture):
    def test_duplicate_normalized_pmf_key(self):
        from collections.abc import Mapping

        class DuplicateItemsMapping(Mapping):
            def __init__(self, data):
                self.data = data

            def __getitem__(self, key):
                return self.data[key]

            def __iter__(self):
                return iter(self.data)

            def __len__(self):
                return len(self.data)

            def items(self):
                return [*self.data.items(), (runner.Behavior.RW, 0.0)]

        pmf = DuplicateItemsMapping(make_one_hot_pmf(runner.Behavior.RW))
        with patch.object(runner, 'initialize_simulation') as initialize:
            with self.assertRaisesRegex(ValueError, 'Duplicate PMF behavior key: RW'):
                self.make_context(pmf=pmf)
            initialize.assert_not_called()


if __name__ == '__main__':
    unittest.main()

"""Sequential Monte Carlo snapshots using the validated single-agent runner."""
from dataclasses import dataclass
from collections.abc import Mapping, Sequence
from numbers import Integral, Real
from types import MappingProxyType
import math

import numpy as np

from .simulation_runner import (
    create_simulation_context, run_simulation_steps,
    _prepare_pmf, _validate_ipp, _validate_seed,
)
from .terrain_loader import ABMTerrain, lonlat_to_agent_xy
from .time_policy import TimePolicy


@dataclass(frozen=True)
class EnsembleResult:
    ipp: tuple[int, int]
    master_seed: int
    agent_seeds: tuple[int, ...]
    pmf: Mapping[str, float]
    requested_hours: tuple[float, ...]
    target_steps: tuple[int, ...]
    elapsed_seconds: tuple[float, ...]
    positions: np.ndarray  # [time, agent, (x, y)]
    boundary_reached: np.ndarray  # cumulative [time, agent]


def generate_agent_seeds(master_seed: int, num_agents: int) -> tuple[int, ...]:
    """Stable prefix of independently spawned seed sequences."""
    master_seed = _validate_seed(master_seed)
    if isinstance(num_agents, (bool, np.bool_)) or not isinstance(num_agents, Integral):
        raise TypeError('num_agents must be an integer')
    num_agents = int(num_agents)
    if num_agents <= 0:
        raise ValueError('num_agents must be positive')
    seeds = tuple(int(child.generate_state(1, dtype=np.uint64)[0])
                  for child in np.random.SeedSequence(master_seed).spawn(num_agents))
    if len(set(seeds)) != num_agents:
        raise ValueError('Duplicate agent seeds generated')
    return seeds


def _prepare_hours(hours, policy):
    if not isinstance(hours, Sequence) or isinstance(hours, (str, bytes)):
        raise TypeError('hours must be a sequence of real numbers')
    if not hours:
        raise ValueError('hours must not be empty')
    values = []
    for value in hours:
        if isinstance(value, (bool, np.bool_)) or not isinstance(value, Real):
            raise TypeError('hours must contain real numbers')
        try:
            value = float(value)
        except OverflowError as exc:
            raise ValueError('hours must be finite') from exc
        if not math.isfinite(value) or value < 0:
            raise ValueError('hours must be finite and non-negative')
        if values and value <= values[-1]:
            raise ValueError('hours must be strictly increasing')
        values.append(value)
    targets = tuple(policy.steps_for_hours(value) for value in values)
    return tuple(values), targets


def run_ensemble(terrain: ABMTerrain, *, ipp: tuple[int, int],
                 pmf: Mapping[str, float], master_seed: int,
                 num_agents: int, hours: Sequence[float]) -> EnsembleResult:
    """Collect endpoint snapshots, not visit frequencies.

    Zero completed steps represent the original IPP. Distinct requested
    times may map to the same completed step. Boundary flags include
    the IPP and, for positive targets, the initialization and all steps.
    No parallel execution, smoothing or ground-truth input is used.
    """
    if not isinstance(terrain, ABMTerrain):
        raise TypeError('terrain must be ABMTerrain')
    ipp = _validate_ipp(ipp)
    if not terrain.terrain_grid.is_accessible(*ipp):
        raise ValueError('IPP must be accessible')
    pmf = _prepare_pmf(pmf)
    policy = TimePolicy.from_config(terrain.config)
    requested, targets = _prepare_hours(hours, policy)
    seeds = generate_agent_seeds(master_seed, num_agents)
    rows, cols = terrain.config.grid_shape
    positions = np.empty((len(targets), len(seeds), 2), dtype=np.int64)
    boundary = np.empty((len(targets), len(seeds)), dtype=bool)

    def on_edge(position):
        x, y = position
        return x == 0 or x == cols - 1 or y == 0 or y == rows - 1

    for i, seed in enumerate(seeds):
        context = create_simulation_context(terrain, ipp=ipp, pmf=pmf, seed=seed)
        reached = on_edge(ipp) or on_edge(context.initialized_position)
        for j, target in enumerate(targets):
            delta = target - context.state.step_count
            if delta:
                result = run_simulation_steps(context, delta)
                reached = reached or any(on_edge(record.position) for record in result.records)
                del result
            positions[j, i] = ipp if target == 0 else context.agent.position
            boundary[j, i] = on_edge(ipp) if target == 0 else reached
        del context
    positions.setflags(write=False)
    boundary.setflags(write=False)
    return EnsembleResult(ipp, int(master_seed), seeds, MappingProxyType(dict(pmf)),
                          requested, targets, tuple(policy.elapsed_seconds(t) for t in targets),
                          positions, boundary)


def run_ensemble_from_lonlat(terrain: ABMTerrain, *, lon: float, lat: float,
                             pmf: Mapping[str, float], master_seed: int,
                             num_agents: int, hours: Sequence[float]) -> EnsembleResult:
    if not isinstance(terrain, ABMTerrain):
        raise TypeError('terrain must be ABMTerrain')
    ipp = lonlat_to_agent_xy(terrain, lon, lat)
    if ipp is None:
        raise ValueError('IPP is outside the terrain grid')
    return run_ensemble(terrain, ipp=ipp, pmf=pmf, master_seed=master_seed,
                        num_agents=num_agents, hours=hours)

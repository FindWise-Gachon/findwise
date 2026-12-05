"""Mixed-behavior simulation runner for the 2022 ABM.

Agent coordinates use (x, y), corresponding to (column, row).
"""

from collections.abc import Mapping
from dataclasses import dataclass
from numbers import Integral
from types import MappingProxyType

import numpy as np

from .agent import Agent
from .behavior_selector import (
    select_behavior,
    validate_pmf,
)
from .behavior_types import Behavior
from .simulation import (
    SimulationState,
    initialize_simulation,
    random_walking_step,
)
from .strategies.backtracking import (
    BacktrackState,
    backtracking_step,
)
from .strategies.direction_traveling import (
    direction_traveling_step,
)
from .strategies.route_traveling import (
    route_traveling_step,
)
from .strategies.staying_put import (
    staying_put_step,
)
from .strategies.view_enhancing import (
    view_enhancing_step,
)
from .terrain_loader import (
    ABMTerrain,
    lonlat_to_agent_xy,
)
from .time_policy import TimePolicy


@dataclass
class SimulationContext:
    """Persistent execution state for one simulated agent.

    Terrain may be shared; mutable execution state must be independent.
    The initialization move does not advance simulation time.
    """

    terrain: ABMTerrain
    agent: Agent
    state: SimulationState
    backtrack: BacktrackState
    rng: np.random.Generator
    time_policy: TimePolicy
    ipp: tuple[int, int]
    initialized_position: tuple[int, int]
    pmf: Mapping[str, float]
    seed: int


@dataclass(frozen=True)
class SimulationStepRecord:
    """Immutable record of one completed simulation step.

    Success indicates acceptance; moved indicates spatial displacement.
    previous_position is the position immediately before this step.
    """

    step: int
    behavior: Behavior
    previous_position: tuple[int, int]
    position: tuple[int, int]
    elapsed_seconds: float
    success: bool
    moved: bool


@dataclass(frozen=True)
class SimulationResult:
    """Immutable result of one execution segment.

    Step boundaries count completed steps. Records cover only this segment.
    """

    ipp: tuple[int, int]
    initialized_position: tuple[int, int]
    start_step: int
    end_step: int
    start_position: tuple[int, int]
    end_position: tuple[int, int]
    start_elapsed_seconds: float
    end_elapsed_seconds: float
    records: tuple[SimulationStepRecord, ...]


def _validate_seed(seed: int) -> int:
    """Return a non-negative Python integer seed."""

    if (
        isinstance(seed, (bool, np.bool_))
        or not isinstance(seed, Integral)
    ):
        raise TypeError(
            "Seed must be an integer, not a Boolean."
        )

    seed = int(seed)

    if seed < 0:
        raise ValueError(
            "Seed must be non-negative."
        )

    return seed


def _validate_ipp(
    ipp: tuple[int, int],
) -> tuple[int, int]:
    """Validate coordinate format without checking terrain accessibility."""

    if not isinstance(ipp, tuple):
        raise TypeError(
            "IPP must be an (x, y) tuple."
        )

    if len(ipp) != 2:
        raise ValueError(
            "IPP must contain exactly two coordinates."
        )

    for coordinate in ipp:

        if (
            isinstance(coordinate, (bool, np.bool_))
            or not isinstance(coordinate, Integral)
        ):
            raise TypeError(
                "IPP coordinates must be integers, not Booleans."
            )

    return int(ipp[0]), int(ipp[1])


def _prepare_pmf(
    pmf: Mapping[str, float],
) -> Mapping[str, float]:
    """Validate and protect an independent copy of the input PMF."""

    if not isinstance(pmf, Mapping):
        raise TypeError(
            "PMF must be a Mapping."
        )

    normalized = {}

    for key, value in pmf.items():

        if isinstance(key, Behavior):
            key = key.value

        elif not isinstance(key, str):
            raise TypeError(
                "PMF keys must be strings or Behavior members."
            )

        if key in normalized:
            raise ValueError(
                f"Duplicate PMF behavior key: {key}"
            )

        normalized[key] = value

    # Reuse the existing probability validation without storing its
    # normalized output. select_behavior performs normalization itself.
    validate_pmf(normalized)

    return MappingProxyType({
        behavior.value: float(normalized[behavior.value])
        for behavior in Behavior
    })


def create_simulation_context(
    terrain: ABMTerrain,
    *,
    ipp: tuple[int, int],
    pmf: Mapping[str, float],
    seed: int,
) -> SimulationContext:
    """Create and initialize an independent simulation context.

    The terrain is shared without copying its arrays.

    Initialization establishes the initial heading by moving the
    agent to one accessible adjacent cell without advancing time.

    The original IPP and initialized position are preserved separately.

    Terrain should be obtained from the validated terrain loader.
    """

    # 1. Validate the terrain container.
    if not isinstance(terrain, ABMTerrain):
        raise TypeError(
            "terrain must be an ABMTerrain instance."
        )

    # 2. Validate and prepare external inputs.
    ipp = _validate_ipp(ipp)
    seed = _validate_seed(seed)
    prepared_pmf = _prepare_pmf(pmf)

    # 3. Validate the original IPP.
    if not terrain.terrain_grid.is_inside(*ipp):
        raise ValueError(
            "IPP is outside the terrain grid."
        )

    if not terrain.terrain_grid.is_accessible(*ipp):
        raise ValueError(
            "IPP is inaccessible."
        )

    # 4. Create the resolution-adjusted time policy.
    time_policy = TimePolicy.from_config(
        terrain.config
    )

    # 5. Create independent agent-specific state.
    agent = Agent(
        x=ipp[0],
        y=ipp[1],
    )

    rng = np.random.default_rng(seed)

    backtrack = BacktrackState()

    # 6. Establish the initial movement direction.
    state = initialize_simulation(
        agent=agent,
        grid=terrain.terrain_grid,
        rng=rng,
    )

    # 7. Return the initialized execution context.
    return SimulationContext(
        terrain=terrain,
        agent=agent,
        state=state,
        backtrack=backtrack,
        rng=rng,
        time_policy=time_policy,
        ipp=ipp,
        initialized_position=agent.position,
        pmf=prepared_pmf,
        seed=seed,
    )


def create_simulation_context_from_lonlat(
    terrain: ABMTerrain,
    *,
    lon: float,
    lat: float,
    pmf: Mapping[str, float],
    seed: int,
) -> SimulationContext:
    """Create a simulation context from geographic coordinates.

    Longitude and latitude are expressed in degrees.

    The existing terrain coordinate converter determines the
    containing grid cell without snapping to accessible cells.

    Locations outside the terrain grid are rejected.

    All remaining initialization and input validation are
    delegated to create_simulation_context.
    """

    # 1. Convert geographic coordinates to ABM coordinates.
    ipp = lonlat_to_agent_xy(
        terrain,
        lon,
        lat,
    )

    # 2. Reject locations outside the terrain grid.
    if ipp is None:
        raise ValueError(
            "IPP longitude/latitude is outside the terrain grid."
        )

    # 3. Reuse the grid-based initialization function.
    return create_simulation_context(
        terrain,
        ipp=ipp,
        pmf=pmf,
        seed=seed,
    )


def _dispatch_behavior(
    context: SimulationContext,
    behavior: Behavior,
) -> bool:
    """Execute exactly one existing behavior strategy.

    The selected strategy owns movement-related state changes.

    This function does not select a behavior, advance simulation
    time, increment the step count, or update the common previous
    position.

    The strategy's success result is returned without modification.
    """

    if not isinstance(behavior, Behavior):
        raise TypeError(
            "behavior must be a Behavior member."
        )

    agent = context.agent
    grid = context.terrain.terrain_grid
    previous_position = context.state.previous_position
    rng = context.rng

    if behavior is Behavior.RANDOM_WALKING:

        return random_walking_step(
            agent=agent,
            grid=grid,
            previous_position=previous_position,
            rng=rng,
        )

    if behavior is Behavior.ROUTE_TRAVELING:

        return route_traveling_step(
            agent=agent,
            grid=grid,
            linear_feature_mask=(
                context.terrain.linear_feature_mask
            ),
            previous_position=previous_position,
            rng=rng,
        )

    if behavior is Behavior.DIRECTION_TRAVELING:

        return direction_traveling_step(
            agent=agent,
            grid=grid,
            previous_position=previous_position,
            rng=rng,
        )

    if behavior is Behavior.STAYING_PUT:

        return staying_put_step(
            agent=agent,
            grid=grid,
            previous_position=previous_position,
            rng=rng,
        )

    if behavior is Behavior.VIEW_ENHANCING:

        return view_enhancing_step(
            agent=agent,
            grid=grid,
            elevation=context.terrain.elevation,
            previous_position=previous_position,
            rng=rng,
        )

    if behavior is Behavior.BACKTRACKING:

        return backtracking_step(
            agent=agent,
            grid=grid,
            backtrack=context.backtrack,
            state=context.state,
        )

    raise ValueError(
        f"Unsupported behavior: {behavior!r}"
    )


def _select_and_dispatch_behavior(
    context: SimulationContext,
) -> tuple[Behavior, bool]:
    """Select one behavior from the PMF and execute its strategy.

    Behavior selection and strategy execution use the same
    context-owned random number generator.

    An unsuccessful strategy result does not trigger another
    behavior selection or execution attempt.

    Common time and simulation state updates are handled separately.
    """

    # 1. Select exactly one behavior using the context PMF.
    behavior = select_behavior(
        pmf=context.pmf,
        rng=context.rng,
    )

    # 2. Execute the selected behavior.
    success = _dispatch_behavior(
        context=context,
        behavior=behavior,
    )

    # 3. Preserve the selected behavior and strategy result.
    return behavior, success


def run_simulation_step(
    context: SimulationContext,
) -> SimulationStepRecord:
    """Execute one complete mixed-behavior simulation step.

    A completed step advances simulation time even when
    movement fails or the agent remains stationary.

    Movement history, direction, and backtracking state
    are managed by the existing movement strategies.

    Unexpected exceptions propagate to the caller.
    This function does not provide transactional rollback.
    """

    # 1. Validate the execution context.
    if not isinstance(context, SimulationContext):
        raise TypeError(
            "context must be a SimulationContext instance."
        )

    # 2. Preserve the position immediately before execution.
    previous_position = context.agent.position

    # 3. Select and execute exactly one behavior.
    behavior, success = _select_and_dispatch_behavior(
        context
    )

    # 4. Record the selected behavior and movement outcome.
    context.agent.behavior = behavior

    position = context.agent.position
    moved = position != previous_position

    # 5. Advance simulation time exactly once.
    context.agent.elapsed_seconds += (
        context.time_policy.seconds_per_step
    )

    # 6. Advance common simulation state.
    context.state.previous_position = previous_position
    context.state.step_count += 1

    # 7. Return an immutable record of the completed step.
    return SimulationStepRecord(
        step=context.state.step_count,
        behavior=behavior,
        previous_position=previous_position,
        position=position,
        elapsed_seconds=context.agent.elapsed_seconds,
        success=success,
        moved=moved,
    )



def run_simulation_steps(
    context: SimulationContext,
    num_steps: int,
) -> SimulationResult:
    """Execute a segment of complete simulation steps.

    Records contain only the steps completed during this call.
    Zero steps return an empty segment without changing the context.
    Unexpected exceptions propagate without transactional rollback.
    """

    # 1. Validate inputs before executing any step.
    if not isinstance(context, SimulationContext):
        raise TypeError(
            "context must be a SimulationContext instance."
        )

    if (
        isinstance(num_steps, (bool, np.bool_))
        or not isinstance(num_steps, Integral)
    ):
        raise TypeError("num_steps must be an integer.")

    num_steps = int(num_steps)

    if num_steps < 0:
        raise ValueError("num_steps must be non-negative.")

    # 2. Capture the segment's starting state.
    start_step = context.state.step_count
    start_position = context.agent.position
    start_elapsed_seconds = context.agent.elapsed_seconds

    # 3. Delegate all movement and state updates to the step runner.
    records = tuple(
        run_simulation_step(context)
        for _ in range(num_steps)
    )

    # 4. Return an immutable snapshot of this execution segment.
    return SimulationResult(
        ipp=context.ipp,
        initialized_position=context.initialized_position,
        start_step=start_step,
        end_step=context.state.step_count,
        start_position=start_position,
        end_position=context.agent.position,
        start_elapsed_seconds=start_elapsed_seconds,
        end_elapsed_seconds=context.agent.elapsed_seconds,
        records=records,
    )


def run_simulation_for_seconds(
    context: SimulationContext,
    seconds: float,
) -> SimulationResult:
    """Execute complete steps for an additional time budget in seconds.

    The existing TimePolicy handles rounding near step boundaries.
    Unused fractional-step time is not carried into later calls.
    """
    if not isinstance(context, SimulationContext):
        raise TypeError("context must be a SimulationContext instance.")

    try:
        num_steps = context.time_policy.steps_for_seconds(seconds)
    except OverflowError as exc:
        raise ValueError("seconds must be representable as a finite time budget.") from exc

    return run_simulation_steps(context, num_steps)


def run_simulation_for_hours(
    context: SimulationContext,
    hours: float,
) -> SimulationResult:
    """Execute complete steps for an additional time budget in hours.

    Unused fractional-step time is not carried into later calls.
    """
    if not isinstance(context, SimulationContext):
        raise TypeError("context must be a SimulationContext instance.")

    try:
        num_steps = context.time_policy.steps_for_hours(hours)
    except OverflowError as exc:
        raise ValueError("hours must be representable as a finite time budget.") from exc

    return run_simulation_steps(context, num_steps)

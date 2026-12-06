# Backtracking (BT) 행동 파일 - 이전 경로 되짚기
# 직전 행동이 BT가 아니면 x(t-1)로, 직전 행동도 BT면
# BT가 아니었던 마지막 위치로 → 지나온 길을 한 칸씩 거꾸로 따라감

# agent.history를 스택처럼 사용
# move_to는 history 끝에만 위치를 추가하므로 앞쪽 인덱스는 바뀌지 않는다
# BacktrackState.index가 다음에 되돌아갈 history 위치를 가리킴

# 직전 행동이 BT였는지는 기존 코드를 고치지 않고 step_count로 판단
# 모든 연속 실행 함수는 한 스텝마다 state.step_count를 1 올린다
# last_step_count == state.step_count 이면 바로 앞 스텝이 BT

# 논문에 없어 정한 규칙
# - 평활화 없이 기록 위치로 바로 이동 (경로를 정확히 되짚기 위해)
# - 기록을 모두 되짚으면 제자리

# BacktrackState.index points to the next movement-history target.
# A new BT starts from state.previous_position.
# Continuous BT retraces the movement history.
# Failed targets are retained for retry.

from dataclasses import dataclass

import numpy as np

from ..agent import Agent
from ..grid import TerrainGrid
from ..simulation import SimulationState, StepRecord
from ..time_policy import validate_run_parameters


@dataclass
class BacktrackState:
    """Persistent state for Backtracking."""

    # Index of the next movement-history target.
    index: int | None = None

    # Simulation step count immediately after the last BT.
    last_step_count: int | None = None

    # Pending target retained after a failed movement.
    pending_target: tuple[int, int] | None = None


def is_continuing_backtrack(
    backtrack: BacktrackState,
    state: SimulationState,
) -> bool:
    """Check whether the previous time step was BT."""

    return (
        backtrack.index is not None
        and backtrack.last_step_count == state.step_count
    )


def backtracking_index(
    agent: Agent,
    backtrack: BacktrackState,
    state: SimulationState,
) -> int:
    """Return the next movement-history index."""

    if not is_continuing_backtrack(backtrack, state):

        return len(agent.history) - 1

    return backtrack.index


def backtracking_candidate(
    agent: Agent,
    backtrack: BacktrackState,
    state: SimulationState,
) -> tuple[int, int]:
    """Select the provisional BT destination."""

    continuing = is_continuing_backtrack(
        backtrack,
        state,
    )

    # A new BT starts from the previous temporal position.
    if not continuing:

        return state.previous_position

    # Retry a failed target before advancing the cursor.
    if backtrack.pending_target is not None:

        return backtrack.pending_target

    index = backtracking_index(
        agent,
        backtrack,
        state,
    )

    # Stay when the movement history is exhausted.
    if index < 0:

        return agent.position

    return agent.history[index]


def backtracking_step(
    agent: Agent,
    grid: TerrainGrid,
    backtrack: BacktrackState,
    state: SimulationState,
) -> bool:
    """Perform one Backtracking movement attempt."""

    continuing = is_continuing_backtrack(
        backtrack,
        state,
    )

    index = backtracking_index(
        agent,
        backtrack,
        state,
    )

    candidate = backtracking_candidate(
        agent,
        backtrack,
        state,
    )

    # Determine whether this target consumes a history entry.
    consumes_history = (
        index >= 0
        and candidate == agent.history[index]
    )

    # The initial stationary BT does not consume a history entry.
    if not continuing and candidate == agent.position:

        consumes_history = False

    # Retrace the route without smoothing.
    success = agent.move_to(
        *candidate,
        grid,
    )

    if success:

        backtrack.pending_target = None

        if consumes_history:

            backtrack.index = index - 1

        else:

            backtrack.index = index

    else:

        # Keep the cursor and retry the same target.
        backtrack.index = index
        backtrack.pending_target = candidate

    # The caller advances state.step_count after this step.
    backtrack.last_step_count = state.step_count + 1

    return success


def run_backtracking_continuous(
    agent: Agent,
    grid: TerrainGrid,
    state: SimulationState,
    backtrack: BacktrackState,
    num_steps: int,
    rng: np.random.Generator,
    steps_per_hour: float = 850,
) -> list[StepRecord]:
    """Continue BT without resetting the previous position."""

    # rng is unused; kept to match the RW runner signature

    seconds_per_step = validate_run_parameters(
        num_steps,
        steps_per_hour,
    )
    records = []

    for _ in range(num_steps):

        current_position = agent.position

        success = backtracking_step(
            agent=agent,
            grid=grid,
            backtrack=backtrack,
            state=state,
        )

        agent.elapsed_seconds += seconds_per_step

        state.previous_position = current_position
        state.step_count += 1

        records.append(
            StepRecord(
                step=state.step_count,
                position=agent.position,
                elapsed_seconds=agent.elapsed_seconds,
                success=success,
            )
        )

    return records

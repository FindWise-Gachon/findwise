# Staying Put (SP) 행동 파일 - 제자리에 머무르기
# 후보 위치는 항상 현재 위치

# alpha=0.55인 평활화 식을 적용하면 직전 이동의 0.45배만 남는다.
# 한 스텝 이동은 각 축 최대 1칸이므로 반올림 후 현재 위치와 같다.
# 따라서 SP에서는 평활화를 생략한다.

# move_to를 호출하여 현재 셀의 접근 가능 여부를 검증한다.
# 정상적인 제자리 머무르기는 위치, 이동 이력, 마지막 이동 방향을
# 변경하지 않으며, 접근 불가 셀에서는 실패로 처리한다.

import numpy as np

from ..agent import Agent
from ..grid import TerrainGrid
from ..simulation import SimulationState, StepRecord
from ..time_policy import validate_run_parameters


def staying_put_candidate(
    agent: Agent,
) -> tuple[int, int]:
    """Select the provisional SP position (the current cell)."""

    return agent.position


def staying_put_step(
    agent: Agent,
    grid: TerrainGrid,
    previous_position: tuple[int, int],
    rng: np.random.Generator,
) -> bool:
    """Perform one Staying Put step.

    A successful stay preserves position, movement history,
    and the last nonzero movement direction.
    """

    candidate = staying_put_candidate(agent)

    return agent.move_to(*candidate, grid)


def run_staying_put_continuous(
    agent: Agent,
    grid: TerrainGrid,
    state: SimulationState,
    num_steps: int,
    rng: np.random.Generator,
    steps_per_hour: float = 850,
) -> list[StepRecord]:
    """Continue SP without resetting the previous position."""

    seconds_per_step = validate_run_parameters(
        num_steps,
        steps_per_hour,
    )
    records = []

    for _ in range(num_steps):

        current_position = agent.position

        success = staying_put_step(
            agent=agent,
            grid=grid,
            previous_position=state.previous_position,
            rng=rng,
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

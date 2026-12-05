"""Direction Traveling (DT), Hashimoto et al. (2022), Modeling, Fig. 2.

DT selects only the directly forward cell in the agent-aligned
3x3 neighborhood, with probability 1.

When heading is zero, RW is used as an explicit implementation fallback.
"""

# 이전 이동 속도 방향에 맞춘 Body Coordinates를 사용해
# 정면의 한 셀로 이동하도록 정의

# 1. 이전 위치와 현재 위치로 진행 방향 계산
# 2. 진행 방향에 맞는 전방 후보 생성
# 3. 정면 셀 선택
# 4. 기존 smoothing 적용
# 5. 이동 가능 여부 확인 후 위치 갱신
# RT와 달리 선형 지형 데이터를 필요로 하지 않음

import numpy as np

from ..agent import Agent
from ..grid import TerrainGrid
from ..behaviors import random_walking_candidate, smooth_position
from ..simulation import SimulationState, StepRecord
from .direction_utils import forward_cells
from ..time_policy import validate_run_parameters


def direction_traveling_candidate(
    agent: Agent,
    previous_position: tuple[int, int],
    rng: np.random.Generator,
) -> tuple[int, int]:

    choices = forward_cells(agent, previous_position)

    if not choices:
        return random_walking_candidate(agent, rng)

    # The middle cell is directly forward.
    # Hashimoto et al. (2022), Fig. 2: probability = 1.
    return choices[1]


def direction_traveling_step(
    agent: Agent,
    grid: TerrainGrid,
    previous_position: tuple[int, int],
    rng: np.random.Generator,
) -> bool:

    candidate = direction_traveling_candidate(
        agent, previous_position, rng
    )

    smoothed = smooth_position(
        previous_position,
        agent.position,
        candidate,
    )

    return agent.move_to(
        round(smoothed[0]),
        round(smoothed[1]),
        grid,
    )


def run_direction_traveling_continuous(
    agent: Agent,
    grid: TerrainGrid,
    state: SimulationState,
    num_steps: int,
    rng: np.random.Generator,
    steps_per_hour: float = 850,
) -> list[StepRecord]:

    seconds_per_step = validate_run_parameters(
        num_steps,
        steps_per_hour,
    )

    records = []

    for _ in range(num_steps):

        current = agent.position

        success = direction_traveling_step(
            agent,
            grid,
            state.previous_position,
            rng,
        )

        agent.elapsed_seconds += seconds_per_step

        state.previous_position = current
        state.step_count += 1

        records.append(
            StepRecord(
                state.step_count,
                agent.position,
                agent.elapsed_seconds,
                success,
            )
        )

    return records
# from enum import Enum
from typing import Mapping
from .behavior_types import Behavior

import numpy as np
from numbers import Real


BEHAVIORS = tuple(Behavior)

PMF_SUM_ATOL = 1e-9


def validate_pmf(pmf: Mapping[str, float]) -> np.ndarray:
    """
    PMF가 올바른 확률 분포인지 검사한다.

    조건:
    1. 여섯 행동이 모두 존재해야 한다.
    2. 각 확률은 Boolean이 아닌 실수형 숫자여야 한다.
    3. 각 확률은 유한하고 0 이상이어야 한다.
    4. 확률의 합은 1이어야 한다.
    """
    normalized = {
        (key.value if isinstance(key, Behavior) else key): value
        for key, value in pmf.items()
    }

    expected = {
        behavior.value
        for behavior in BEHAVIORS
    }

    if set(normalized) != expected:
        missing = expected - set(normalized)
        extra = set(normalized) - expected

        raise ValueError(
            f"Invalid PMF keys. Missing={missing}, Extra={extra}"
        )

    # Validate probability types before NumPy conversion.
    values = []

    for behavior in BEHAVIORS:

        value = normalized[behavior.value]

        if (
            isinstance(value, (bool, np.bool_))
            or not isinstance(value, Real)
        ):
            raise TypeError(
                f"PMF probability for {behavior.value} "
                "must be a real number, not a Boolean."
            )

        values.append(value)

    try:
        probabilities = np.array(
            values,
            dtype=float,
        )

    except OverflowError as exc:
        raise ValueError(
            "PMF probabilities must be finite."
        ) from exc

    if not np.all(np.isfinite(probabilities)):
        raise ValueError(
            "PMF probabilities must be finite."
        )

    if np.any(probabilities < 0):
        raise ValueError(
            "PMF probabilities cannot be negative."
        )

    total = float(probabilities.sum())

    if not np.isclose(
        total,
        1.0,
        rtol=0.0,
        atol=PMF_SUM_ATOL,
    ):
        raise ValueError(
            "PMF probabilities must sum to 1.0"
        )

    # Normalize only after strict validation.
    # This removes negligible floating-point errors.
    return probabilities / total


def select_behavior(
    pmf: Mapping[str, float],
    rng: np.random.Generator,
) -> Behavior:
    """
    PMF에 따라 행동 전략 하나를 무작위로 선택한다.
    """
    probabilities = validate_pmf(pmf)

    selected = rng.choice(
        len(BEHAVIORS),
        p=probabilities,
    )

    return BEHAVIORS[int(selected)]

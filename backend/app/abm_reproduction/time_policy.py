"""Physical time policies for the 2022 ABM reproduction."""

import math

from dataclasses import dataclass
from numbers import Integral, Real

from .config import ABMConfig


SECONDS_PER_HOUR = 3600.0

PAPER_MAP_SIZE_M = 20_000.0
PAPER_GRID_COLUMNS = 3000

PAPER_CELL_SIZE_M = (
    PAPER_MAP_SIZE_M / PAPER_GRID_COLUMNS
)

PAPER_STEPS_PER_HOUR = 850.0

PAPER_AXIAL_SPEED_MPS = (
    PAPER_CELL_SIZE_M
    * PAPER_STEPS_PER_HOUR
    / SECONDS_PER_HOUR
)


def _validate_real(
    value: Real,
    name: str,
    *,
    allow_zero: bool = False,
) -> float:
    """Validate a finite real-valued parameter."""

    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError(
            f"{name} must be a real number"
        )

    value = float(value)

    if not math.isfinite(value):
        raise ValueError(
            f"{name} must be finite"
        )

    if value < 0 or (not allow_zero and value == 0):
        raise ValueError(
            f"Invalid {name}"
        )

    return value

def validate_run_parameters(
    num_steps: int,
    steps_per_hour: float,
) -> float:
    """Validate run parameters and return seconds per step."""

    if (
        isinstance(num_steps, bool)
        or not isinstance(num_steps, Integral)
    ):
        raise TypeError(
            "num_steps must be an integer"
        )

    if num_steps < 0:
        raise ValueError(
            "num_steps must be non-negative"
        )

    try:
        rate = _validate_real(
            steps_per_hour,
            "steps_per_hour",
        )

    except OverflowError as exc:
        raise ValueError(
            "steps_per_hour must be finite"
        ) from exc

    seconds_per_step = (
        SECONDS_PER_HOUR / rate
    )

    return _validate_real(
        seconds_per_step,
        "seconds_per_step",
    )

@dataclass(frozen=True)
class TimePolicy:
    """Fixed-duration steps with resolution-adjusted speed."""

    cell_size_m: float

    steps_per_hour: float

    def __post_init__(self):

        _validate_real(
            self.cell_size_m,
            "cell_size_m",
        )

        _validate_real(
            self.steps_per_hour,
            "steps_per_hour",
        )

        _validate_real(
            self.seconds_per_step,
            "seconds_per_step",
        )

        _validate_real(
            self.axial_speed_mps,
            "axial_speed_mps",
        )

    @classmethod
    def from_config(
        cls,
        config: ABMConfig,
    ) -> "TimePolicy":
        """Preserve the paper's nominal axial speed."""

        if not isinstance(config, ABMConfig):
            raise TypeError(
                "config must be an ABMConfig instance"
            )

        steps_per_hour = (
            PAPER_STEPS_PER_HOUR
            * (
                PAPER_CELL_SIZE_M
                / config.cell_size_m
            )
        )

        return cls(
            cell_size_m=config.cell_size_m,
            steps_per_hour=steps_per_hour,
        )

    @property
    def seconds_per_step(self) -> float:

        return (
            SECONDS_PER_HOUR
            / self.steps_per_hour
        )

    @property
    def axial_speed_mps(self) -> float:

        return (
            self.cell_size_m
            / self.seconds_per_step
        )

    @property
    def diagonal_speed_mps(self) -> float:

        return (
            math.sqrt(2.0)
            * self.axial_speed_mps
        )

    def steps_for_hours(
        self,
        hours: float,
    ) -> int:
        """Return the number of complete steps."""

        hours = _validate_real(
            hours,
            "hours",
            allow_zero=True,
        )

        return self.steps_for_seconds(
            hours * SECONDS_PER_HOUR
        )

    def steps_for_seconds(
        self,
        seconds: float,
    ) -> int:
        """Do not execute an incomplete final step."""

        seconds = _validate_real(
            seconds,
            "seconds",
            allow_zero=True,
        )

        raw_steps = (
            seconds / self.seconds_per_step
        )

        if not math.isfinite(raw_steps):
            raise ValueError(
                "Step count must be finite"
            )

        nearest = round(raw_steps)

        # Correct floating-point noise near integers.
        if math.isclose(
            raw_steps,
            nearest,
            rel_tol=0.0,
            abs_tol=1e-9,
        ):
            return nearest

        return math.floor(raw_steps)

    def elapsed_seconds(
        self,
        num_steps: int,
    ) -> float:
        """Convert completed steps to elapsed seconds."""

        if (
            isinstance(num_steps, bool)
            or not isinstance(num_steps, Integral)
        ):
            raise TypeError(
                "num_steps must be an integer"
            )

        if num_steps < 0:
            raise ValueError(
                "num_steps must be non-negative"
            )

        return (
            int(num_steps)
            * self.seconds_per_step
        )

    def movement_distance_m(
        self,
        start: tuple[int, int],
        destination: tuple[int, int],
    ) -> float:
        """Return the physical displacement of one step."""

        for position in (start, destination):

            if len(position) != 2:
                raise ValueError(
                    "Position must contain two coordinates"
                )

            for coordinate in position:

                if (
                    isinstance(coordinate, bool)
                    or not isinstance(coordinate, Integral)
                ):
                    raise TypeError(
                        "Coordinates must be integers"
                    )

        dx = int(destination[0]) - int(start[0])
        dy = int(destination[1]) - int(start[1])

        if abs(dx) > 1 or abs(dy) > 1:
            raise ValueError(
                "Movement must be between adjacent cells"
            )

        return (
            math.hypot(dx, dy)
            * self.cell_size_m
        )
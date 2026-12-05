# 격자 검사 기능 파일 - 이동 전, 목적지가 유효한지 확인하는 기능

from numbers import Integral
import numpy as np

try:
    from .config import ABMConfig
except ImportError:
    from config import ABMConfig


class TerrainGrid:
    """Grid boundary and accessibility checks for ABM."""

    # 격자 객체 초기화
    def __init__(
        self,
        config: ABMConfig,
        valid_mask: np.ndarray,
        inaccessible_mask: np.ndarray,
    ):

        if not isinstance(config, ABMConfig):
            raise TypeError(
                "config must be an ABMConfig instance"
            )

        expected_shape = config.grid_shape

        self._validate_mask(
            valid_mask,
            expected_shape,
            "valid_mask",
        )

        self._validate_mask(
            inaccessible_mask,
            expected_shape,
            "inaccessible_mask",
        )

        self.config = config

        # Keep independent copies of the input masks.
        self.valid_mask = valid_mask.copy()
        self.inaccessible_mask = inaccessible_mask.copy()

    @staticmethod
    def _validate_mask(
        mask: np.ndarray,
        expected_shape: tuple[int, int],
        name: str,
    ) -> None:
        """Validate a Boolean terrain mask."""

        if not isinstance(mask, np.ndarray):
            raise TypeError(
                f"{name} must be a numpy.ndarray"
            )

        if mask.ndim != 2:
            raise ValueError(
                f"Invalid {name} shape"
            )

        if mask.shape != expected_shape:
            raise ValueError(
                f"Invalid {name} shape"
            )

        if mask.dtype != np.dtype(bool):
            raise TypeError(
                f"{name} must have Boolean dtype"
            )

    @staticmethod
    def _is_integer_coordinate(value) -> bool:
        """Check whether a coordinate is a non-Boolean integer."""

        return (
            isinstance(value, Integral)
            and not isinstance(value, (bool, np.bool_))
        )

    # 격자 범위 확인
    def is_inside(self, x: int, y: int) -> bool:
        """Check whether a cell is inside the grid."""

        if not self._is_integer_coordinate(x):
            return False

        if not self._is_integer_coordinate(y):
            return False

        return bool(
            0 <= x < self.config.grid_cols
            and 0 <= y < self.config.grid_rows
        )

    # 실제 이동 가능한지 확인
    def is_accessible(self, x: int, y: int) -> bool:
        """Check whether an agent may enter a cell."""

        if not self.is_inside(x, y):
            return False

        if not self.valid_mask[y, x]:
            return False

        if self.inaccessible_mask[y, x]:
            return False

        return True


    def can_move(
        self,
        start: tuple[int, int],
        destination: tuple[int, int],
    ) -> bool:
        """Check a local move between accessible grid cells.

        The agent may stay in its current cell or move
        to one of its eight adjacent cells.

        Diagonal moves use destination-cell accessibility
        without an additional corner-cutting restriction.
        """

        start_x, start_y = start
        dest_x, dest_y = destination

        # Both cells must be accessible.
        if not self.is_accessible(start_x, start_y):
            return False

        if not self.is_accessible(dest_x, dest_y):
            return False

        # Use Python integers for safe coordinate arithmetic.
        dx = abs(int(dest_x) - int(start_x))
        dy = abs(int(dest_y) - int(start_y))

        # Restrict movement to the 3x3 neighborhood.
        if dx > 1 or dy > 1:
            return False

        return True


if __name__ == "__main__":
    config = ABMConfig()

    valid = np.ones(config.grid_shape, dtype=bool)
    inaccessible = np.zeros(config.grid_shape, dtype=bool)

    # Mark one cell as inaccessible
    inaccessible[1500, 1502] = True

    # Mark one cell as missing terrain data
    valid[1501, 1500] = False

    grid = TerrainGrid(config, valid, inaccessible)

    print("Inside grid:", grid.is_inside(1500, 1500))
    print("Outside grid:", grid.is_inside(3000, 1500))

    print("Normal cell:", grid.is_accessible(1500, 1500))
    print("Blocked cell:", grid.is_accessible(1502, 1500))
    print("Invalid terrain:", grid.is_accessible(1500, 1501))

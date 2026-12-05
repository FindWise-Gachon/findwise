import math
from numbers import Integral, Real
from dataclasses import dataclass


@dataclass(frozen=True)
class ABMConfig:
    """Configuration for the paper-reproduction ABM."""

    # Spatial grid: 20 km x 20 km, 3000 x 3000 cells
    map_size_m: float = 20_000.0
    grid_rows: int = 3000
    grid_cols: int = 3000

    def __post_init__(self) -> None:

        # Validate the physical map size.
        if (
            isinstance(self.map_size_m, bool)
            or not isinstance(self.map_size_m, Real)
        ):
            raise TypeError(
                "map_size_m must be a real number"
            )

        if (
            not math.isfinite(self.map_size_m)
            or self.map_size_m <= 0
        ):
            raise ValueError(
                "map_size_m must be finite and positive"
            )

        # Validate grid dimensions.
        for name, value in (
            ("grid_rows", self.grid_rows),
            ("grid_cols", self.grid_cols),
        ):

            if (
                isinstance(value, bool)
                or not isinstance(value, Integral)
            ):
                raise TypeError(
                    f"{name} must be an integer"
                )

            if value <= 0:
                raise ValueError(
                    f"{name} must be positive"
                )

        # The current ABM uses a square map.
        if self.grid_rows != self.grid_cols:
            raise ValueError(
                "ABMConfig requires a square grid"
            )

        # Ensure the derived cell size is usable.
        if (
            not math.isfinite(self.cell_size_m)
            or self.cell_size_m <= 0
        ):
            raise ValueError(
                "cell_size_m must be finite and positive"
            )

    @property
    def cell_size_m(self) -> float:
        return self.map_size_m / self.grid_cols

    @property
    def grid_shape(self) -> tuple[int, int]:
        return (self.grid_rows, self.grid_cols)


if __name__ == "__main__":
    config = ABMConfig()

    print("Map size:", config.map_size_m, "m")
    print("Grid shape:", config.grid_shape)
    print("Cell size:", config.cell_size_m, "m")

# 고도 조회 기능 파일 - VE 등 고도를 쓰는 행동이 사용
# 기존 TerrainGrid는 고치지 않고, 고도 배열을 따로 받아 검사한다

# check_elevation
# 고도 배열의 타입, 모양, dtype을 확인

# elevation_at
# 셀의 고도를 반환
# 격자 밖, 지형 데이터가 없는 셀, 비유한 고도이면 None

import numpy as np

from ..grid import TerrainGrid


# 고도 배열 확인
def check_elevation(
    grid: TerrainGrid,
    elevation: np.ndarray,
) -> None:
    """Validate the elevation array type, shape and dtype."""

    if not isinstance(elevation, np.ndarray):
        raise TypeError(
            "elevation must be a numpy.ndarray"
        )

    if (
        elevation.ndim != 2
        or elevation.shape != grid.config.grid_shape
    ):
        raise ValueError(
            "Invalid elevation shape"
        )

    if elevation.dtype.kind not in ("i", "u", "f"):
        raise TypeError(
            "elevation must have a real numeric dtype"
        )


# 셀 고도 조회
def elevation_at(
    grid: TerrainGrid,
    elevation: np.ndarray,
    x: int,
    y: int,
) -> float | None:
    """Return a finite cell elevation, or None if unknown."""

    if not grid.is_inside(x, y):
        return None

    if not grid.valid_mask[y, x]:
        return None

    value = float(elevation[y, x])

    if not np.isfinite(value):
        return None

    return value

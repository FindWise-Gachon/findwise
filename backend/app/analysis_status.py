"""Inspect the configured analysis DEM using the model's own input validation."""
import json
import os
from pathlib import Path
import sys

import numpy as np

from .abm_preview import load_dem, PreviewInputError


def analysis_status(grid, dem_path):
    path = Path(dem_path)
    dem = {
        "state": "missing",
        "message": "이 지역의 분석용 고도 자료가 없습니다. 지도 담당자에게 자료 준비를 요청해 주세요.",
    }
    if path.is_file():
        try:
            elevation, slope, version = load_dem(grid, path)
            dem = {
                "state": "ready",
                "message": "현재 격자에 맞는 고도·경사 자료를 확인했습니다.",
                "valid_cells": int((np.isfinite(elevation) & np.isfinite(slope)).sum()),
                "total_cells": grid["rows"] * grid["columns"],
                "source_version": version,
            }
        except PreviewInputError:
            dem = {
                "state": "invalid",
                "message": "고도 자료의 격자·단위·유효 셀이 맞지 않습니다. 지도 담당자에게 확인을 요청해 주세요.",
            }
    return {"schema_version": 1, "grid_id": grid["grid_id"], "dem": dem}


if __name__ == "__main__":
    print(json.dumps(analysis_status(json.loads(sys.argv[1]), os.environ["FINDWISE_DEM_NPZ"]),
                     ensure_ascii=False, allow_nan=False))

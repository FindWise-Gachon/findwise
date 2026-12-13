"""ABM 희소 확률(probability_map.npz)을 case_eval/화면용 timeline JSON(frames[].cells)으로 바꾼다.

입력 파일의 SHA-256을 먼저 검증한다(--sha256 이름=해시). 변환 규칙
  - 확률 = counts / num_agents, 셀 = [row*columns+col, 확률]
  - 프레임마다 확률 합 1, 셀 수 <= --max-cells(기본 512), 셀 번호 중복·범위 밖이면 오류
  - elapsed_seconds는 원본(내부 경과 초)을 그대로 두고, 명목 시간은 hour에 함께 기록한다
"""
import argparse, hashlib, json, sys
from pathlib import Path
import numpy as np


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def convert(npz_path, grid_path, max_cells=512):
    grid = json.loads(Path(grid_path).read_text(encoding="utf-8"))
    rows, cols = int(grid["rows"]), int(grid["columns"])
    with np.load(npz_path, allow_pickle=False) as d:
        if tuple(int(v) for v in d["grid_shape"]) != (rows, cols):
            raise ValueError("npz와 grid.json의 격자 크기가 다릅니다")
        n = int(d["num_agents"])
        off, ci, ct = d["frame_offsets"], d["cell_indices"], d["counts"]
        hours, secs = d["requested_hours"], d["elapsed_seconds"]
        frames = []
        for i in range(len(hours)):
            s, e = int(off[i]), int(off[i + 1])
            idx, cnt = ci[s:e], ct[s:e]
            if len(idx) == 0 or len(idx) > max_cells:
                raise ValueError(f"프레임 {i}: 셀 수 {len(idx)}가 1~{max_cells} 범위를 벗어납니다")
            if len(np.unique(idx)) != len(idx) or idx.min() < 0 or idx.max() >= rows * cols:
                raise ValueError(f"프레임 {i}: 셀 번호가 중복이거나 격자 밖입니다")
            if int(cnt.sum()) != n or (cnt <= 0).any():
                raise ValueError(f"프레임 {i}: 에이전트 수 합이 {n}이 아닙니다")
            frames.append({"hour": float(hours[i]), "elapsed_seconds": float(secs[i]),
                           "cells": [[int(a), int(b) / n] for a, b in zip(idx, cnt)]})
    return {"schema": "findwise-timeline-from-abm-npz-v1", "grid_id": grid.get("grid_id", ""),
            "num_agents": n, "frames": frames}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--npz", required=True); p.add_argument("--grid", required=True)
    p.add_argument("--out", required=True); p.add_argument("--max-cells", type=int, default=512)
    p.add_argument("--sha256", action="append", default=[], help="npz=해시 또는 grid=해시")
    a = p.parse_args()
    actual = {"npz": sha256_file(a.npz), "grid": sha256_file(a.grid)}
    for item in a.sha256:
        name, want = item.split("=", 1)
        if actual.get(name) != want.lower():
            sys.exit(f"{name}의 SHA-256이 다릅니다 (기대 {want[:12]}…, 실제 {actual.get(name, '?')[:12]}…)")
    out = convert(a.npz, a.grid, a.max_cells)
    out["source_sha256"] = actual
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print(f"frames={len(out['frames'])} out={a.out}")
    print(json.dumps(actual, indent=1))


if __name__ == "__main__":
    main()

"""사례 비교 평가: 한 사건에서 '모델만'과 '모델+무전'의 시간별 확률 지도를 비교한다.

무전 시나리오는 결과를 보기 전에 정한 규칙으로 만든다(사람이 고르지 않는다).
  1. 보고 시각: 첫 보고 시각부터 일정 간격(기본 2시간)으로, 발견 시각보다 먼저인 시각만 쓴다.
  2. 보고 내용: 모두 "수색 완료, 이상 없음"(미발견)이다. 발견 전의 수색 결과는 정의상 모두 못 찾은 곳이라 사실과 일치한다.
  3. 장소: 구역명 사전에서 고른다. 발견점이 그 반경(+발견점 위치 오차) 안에 들어가는 장소는 뺀다.
     (그런 곳을 '이상 없이 수색 완료'라고 보고하면 사실과 맞지 않고, 정답을 직접 가리키게 된다.)
     고르는 방식 greedy는 그 시각 지도에서 확률이 가장 큰 장소, random은 시험 비교용 무작위(seed 고정)다.
  4. 문장은 템플릿으로 만들어 실제 파이프라인(extract_report → 승인 → apply_event)을 그대로 통과시킨다.
  5. 한 번 반영한 보고는 이후 모든 시간 프레임에도 적용한다(가정: 수색한 곳의 확률은 줄어든 채 유지).

비교 지표(발견점 기준, 모두 확률 가중)
  - 평균 거리(m): 지도의 확률이 발견점에서 평균 얼마나 떨어져 있는가 (작을수록 좋음)
  - 반경 250·500·1000m 안의 확률: 발견점 근처에 있는 확률 합 (클수록 좋음)
ABM은 셀 수가 적어(수백 개) 발견점 한 칸의 확률은 대개 0이므로 한 칸 값은 지표로 쓰지 않는다.

입력 파일(격자, 시간별 결과, 구역명 사전, 발견점)의 SHA-256을 결과에 적고, --sha256으로 기대값을 주면 다르면 멈춘다.
발견점은 모델 입력에 쓰지 않으며, 이 모듈에서도 지표 계산과 '장소 제외'에만 쓴다.

  PYTHONPATH=backend python -m app.radio.case_eval --grid grid.json --timeline timeline.json \\
      --gazetteer gazetteer.json --find find.json --find-hour 20 --order greedy --out result.json
find.json: {"lon": ..., "lat": ..., "unc_m": 41}  (또는 "x", "y"가 격자와 같은 투영좌표)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Optional

import numpy as np

from .extract import extract_report
from .locate import Gazetteer, Place
from .review import APPROVE, review_event
from .schema import Confidence, EventType, Status
from .update_map import GridSpec, apply_event, new_state

RADII_M = (250, 500, 1000)
FRAME_TOLERANCE_S = 120  # 시각에 가장 가까운 프레임을 찾을 때 허용하는 차이(초)
SENTENCE = {Confidence.THOROUGH: "{name} 꼼꼼히 수색 완료했습니다. 이상 없습니다.",
            Confidence.NORMAL: "{name} 수색 완료했습니다. 이상 없습니다.",
            Confidence.ROUGH: "{name} 대충 수색 완료했습니다. 이상 없습니다."}


def sha256_file(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verify_hashes(paths: dict, expected: Optional[dict]) -> dict:
    """파일별 SHA-256을 계산하고, 기대값이 주어진 항목이 다르면 ValueError를 낸다."""
    actual = {name: sha256_file(path) for name, path in paths.items()}
    for name, want in (expected or {}).items():
        if name not in actual:
            raise ValueError(f"알 수 없는 파일 이름: {name}")
        if actual[name] != want.lower():
            raise ValueError(f"{name}의 SHA-256이 다릅니다 (기대 {want[:12]}…, 실제 {actual[name][:12]}…)")
    return actual


def _dense(cells, size: int) -> np.ndarray:
    prob = np.zeros(size, dtype=float)
    for index, mass in cells:
        prob[int(index)] = float(mass)
    return prob


def _frame_at(frames: list, hour: float) -> dict:
    target = hour * 3600
    best = min(frames, key=lambda f: abs(f["elapsed_seconds"] - target))
    if abs(best["elapsed_seconds"] - target) > FRAME_TOLERANCE_S:
        raise ValueError(f"{hour}시간에 가까운 프레임이 없습니다")
    return best


def metrics(prob: np.ndarray, grid: GridSpec, find_xy: tuple) -> dict:
    """확률 격자(1차원, 합 1)의 발견점 기준 지표."""
    index = np.flatnonzero(prob)
    mass = prob[index]
    rows, cols = np.divmod(index, grid.cols)
    x = grid.x0 + (cols + 0.5) * grid.cell_m
    y = grid.y0 - (rows + 0.5) * grid.cell_m
    distance = np.hypot(x - find_xy[0], y - find_xy[1])
    total = float(mass.sum())
    result = {"mean_distance_m": float((mass * distance).sum() / total)}
    for radius in RADII_M:
        result[f"mass_within_{radius}m"] = float(mass[distance <= radius].sum() / total)
    return result


def read_find(path, grid: GridSpec) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if "x" in data and "y" in data:
        x, y = float(data["x"]), float(data["y"])
    else:
        from rasterio.warp import transform  # lon/lat를 격자 좌표계로 바꿀 때만 불러온다
        xs, ys = transform("EPSG:4326", grid.crs, [float(data["lon"])], [float(data["lat"])])
        x, y = xs[0], ys[0]
    unc = float(data.get("unc_m", 0.0))
    if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(unc) and unc >= 0):
        raise ValueError("발견점 값을 확인해 주세요")
    return {"x": x, "y": y, "unc_m": unc}


def build_scenario(grid: GridSpec, gazetteer: Gazetteer, frames: list, find: dict, *, find_hour: float,
                   order: str = "greedy", seed: int = 0, first_hour: float = 2.0, interval_hours: float = 2.0,
                   confidence: Confidence = Confidence.NORMAL) -> dict:
    """규칙대로 보고 목록을 만들어 반영 가능한 이벤트와 영역 마스크까지 돌려준다."""
    if order not in ("greedy", "random"):
        raise ValueError("order는 greedy 또는 random이어야 합니다")
    if first_hour <= 0 or interval_hours <= 0:
        raise ValueError("보고 시각 설정을 확인해 주세요")
    size = grid.rows * grid.cols
    hours = []
    hour = first_hour
    while hour < find_hour - 1e-9:
        hours.append(hour)
        hour += interval_hours
    excluded, candidates = [], []
    for place in gazetteer.places:
        if place.radius_m is None:
            continue
        gap = math.hypot(place.x - find["x"], place.y - find["y"])
        (excluded if gap <= place.radius_m + find["unc_m"] else candidates).append(place)
    masks = {place.name: grid.circle_mask(place.x, place.y, place.radius_m).ravel() for place in candidates}
    rng = np.random.default_rng(seed)
    used: set = set()
    reports = []
    for number, hour in enumerate(hours, start=1):
        remaining = [p for p in candidates if p.name not in used]
        if not remaining:
            break
        state = _dense(_frame_at(frames, hour)["cells"], size)
        for earlier in reports:
            state = _apply(state, earlier["_event"], grid, earlier["_mask"])
        if order == "greedy":
            place = max(remaining, key=lambda p: (float(state[masks[p.name]].sum()), p.name))
        else:
            place = remaining[int(rng.integers(len(remaining)))]
        used.add(place.name)
        sentence = SENTENCE[confidence].format(name=place.name)
        extraction = extract_report(sentence, f"case-{number}", "case-eval", None, gazetteer=gazetteer, grid=grid)
        events = extraction.report.events
        ok = (len(events) == 1 and events[0].type == EventType.SEARCHED and events[0].location.resolved
              and bool(events[0].location.radius_m))
        if not ok:
            raise ValueError(f"문장을 수색 완료로 읽지 못했습니다: {sentence}")
        event, _ = review_event(events[0], APPROVE, "case-eval")
        reports.append({"hour": hour, "place": place.name, "sentence": sentence, "type": event.type.value,
                        "radius_m": event.location.radius_m, "confidence": event.confidence.value,
                        "_event": event, "_mask": masks[place.name].reshape(grid.shape)})
    return {"reports": reports, "excluded": [p.name for p in excluded], "candidates": [p.name for p in candidates]}


def _apply(flat: np.ndarray, event, grid: GridSpec, mask: np.ndarray) -> np.ndarray:
    state = apply_event(new_state(flat.reshape(grid.shape)), event, grid, area_mask=mask)
    if event.event_id not in state.applied_ids:
        raise ValueError(f"보고가 반영되지 않았습니다: {state.log[-1].get('reason', '') if state.log else ''}")
    return state.prob.ravel()


def evaluate(grid: GridSpec, gazetteer: Gazetteer, frames: list, find: dict, *, find_hour: float,
             order: str = "greedy", seed: int = 0, first_hour: float = 2.0, interval_hours: float = 2.0,
             confidence: Confidence = Confidence.NORMAL) -> dict:
    scenario = build_scenario(grid, gazetteer, frames, find, find_hour=find_hour, order=order, seed=seed,
                              first_hour=first_hour, interval_hours=interval_hours, confidence=confidence)
    reports = scenario["reports"]
    size = grid.rows * grid.cols
    find_xy = (find["x"], find["y"])
    series = []
    for frame in sorted(frames, key=lambda f: f["elapsed_seconds"]):
        hour = frame["elapsed_seconds"] / 3600
        if hour > find_hour + FRAME_TOLERANCE_S / 3600:
            continue
        base = _dense(frame["cells"], size)
        after = base
        for report in reports:
            if report["hour"] <= hour + FRAME_TOLERANCE_S / 3600:
                after = _apply(after, report["_event"], grid, report["_mask"])
        series.append({"hour": round(hour, 3), "model_only": metrics(base, grid, find_xy),
                       "with_radio": metrics(after, grid, find_xy)})
    last = series[-1]
    delta = {key: last["with_radio"][key] - last["model_only"][key] for key in last["model_only"]}
    return {"order": order, "seed": seed, "find_hour": find_hour,
            "reports": [{k: v for k, v in r.items() if not k.startswith("_")} for r in reports],
            "excluded_places": scenario["excluded"], "series": series,
            "at_find_hour": {"hour": last["hour"], "model_only": last["model_only"],
                             "with_radio": last["with_radio"], "delta": delta}}


def main(argv: Optional[list] = None) -> None:
    parser = argparse.ArgumentParser(description="사례 비교: 모델만 vs 모델+무전")
    parser.add_argument("--grid", required=True)
    parser.add_argument("--timeline", required=True)
    parser.add_argument("--gazetteer", required=True)
    parser.add_argument("--find", required=True)
    parser.add_argument("--find-hour", type=float, required=True, help="마지막 목격 시점(T+0)부터 발견까지 시간")
    parser.add_argument("--order", choices=("greedy", "random"), default="greedy")
    parser.add_argument("--runs", type=int, default=1, help="random일 때 seed 0부터 반복할 횟수")
    parser.add_argument("--first-hour", type=float, default=2.0)
    parser.add_argument("--interval-hours", type=float, default=2.0)
    parser.add_argument("--confidence", choices=[c.value for c in Confidence], default=Confidence.NORMAL.value)
    parser.add_argument("--sha256", nargs="*", default=[], metavar="이름=해시",
                        help="grid, timeline, gazetteer, find 중 검증할 파일의 기대 SHA-256")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    paths = {"grid": args.grid, "timeline": args.timeline, "gazetteer": args.gazetteer, "find": args.find}
    expected = dict(item.split("=", 1) for item in args.sha256)
    hashes = verify_hashes(paths, expected)
    grid = GridSpec.from_json_file(args.grid)
    gazetteer = Gazetteer.from_json_file(args.gazetteer, grid)
    frames = json.loads(Path(args.timeline).read_text(encoding="utf-8"))["frames"]
    find = read_find(args.find, grid)
    confidence = Confidence(args.confidence)
    seeds = range(max(args.runs, 1)) if args.order == "random" else [0]
    runs = [evaluate(grid, gazetteer, frames, find, find_hour=args.find_hour, order=args.order, seed=seed,
                     first_hour=args.first_hour, interval_hours=args.interval_hours, confidence=confidence)
            for seed in seeds]
    result = {"input_sha256": hashes, "grid_id": grid.grid_id,
              "protocol": {"first_hour": args.first_hour, "interval_hours": args.interval_hours,
                           "confidence": args.confidence, "order": args.order, "find_hour": args.find_hour,
                           "applies_to_later_frames": True},
              "runs": runs}
    text = json.dumps(result, ensure_ascii=False, indent=1) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    delta = [r["at_find_hour"]["delta"] for r in runs]
    print(f"입력 해시: " + ", ".join(f"{k} {v[:12]}…" for k, v in hashes.items()))
    for key in delta[0]:
        values = [d[key] for d in delta]
        print(f"  발견 시점 변화 {key}: 평균 {sum(values) / len(values):+.4f} (최소 {min(values):+.4f}, 최대 {max(values):+.4f}, {len(values)}회)")
    if not args.out:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()

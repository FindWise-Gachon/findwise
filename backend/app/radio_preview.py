"""무전 텍스트 해석(extract)과 지휘관 처리(review)를 한 번의 호출로 실행한다.

ring_preview.py·abm_preview.py와 같은 방식으로 쓴다. 로컬 개발 서버(`frontend/radioPreview.ts`)와 Vercel 함수(`api/radio.py`)가 이 모듈을 부른다. 격자 JSON은 인자, 요청 JSON은 표준입력, 결과 JSON은 표준출력이다.
    python -m app.radio_preview '<격자 JSON>' < request.json

서버에 상태를 두지 않는다. 요청마다 필요한 값(현재 확률 셀, 반영된 event_id)을 화면이 보낸다.
이력 파일(history.py)은 쓰지 않는다. 저장소가 정해지면 workflow.py를 연결한다.

요청 형식
  {"action": "extract", "text": "...", "report_id": "r1", "reporter": "", "time": "ISO",
   "reference_point": [x, y], "gazetteer": {"places": [...]}}
      → {"report": {...}, "warnings": [...], "pending": ["r1-0", ...]}
  {"action": "review", "event": {...}, "decision": "승인|수정|거절", "reviewer": "...",
   "edits": {...}, "reason": "...", "cells": [[index, 확률], ...], "applied_ids": [...]}
      cells는 확률을 바꾸는 처리(수색 완료·흔적 발견의 승인·수정 후 승인)에서만 필요하다.
      진입 불가·위험 요소의 승인과 모든 거절은 cells 없이 처리하고, 응답의 cells는 빈 목록이다.
      → {"event": {...}, "record": {...}, "applied": bool, "reason": "...", "changed": bool,
         "cells": [[index, 확률], ...], "markers": [...]}
"""
import json
import math
import os
import sys

import numpy as np

from .radio.extract import extract_report
from .radio.history import event_from_dict, event_to_dict
from .radio.llm_assist import make_fallback
from .radio.llm_client import from_env as llm_from_env
from .radio.locate import Gazetteer
from .radio.review import MAX_RADIUS_M, review_event
from .radio.schema import APPLICABLE_STATUS, EventType, Status
from .radio.update_map import ClueParams, GridSpec, apply_event, new_state

MAX_TEXT = 4000
MAX_CELLS = 512
MAX_PLACES = 500


def _text(data, key, *, required=False, limit=80):
    value = data.get(key)
    if value is None or value == "":
        if required:
            raise ValueError(f"'{key}' 값이 필요합니다.")
        return ""
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(f"'{key}' 값을 확인해 주세요.")
    return value


def _point(value, name):
    if (not isinstance(value, list) or len(value) != 2 or
            not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in value)):
        raise ValueError(f"{name}은(는) [x, y] 숫자 쌍이어야 합니다.")
    return float(value[0]), float(value[1])


def _gazetteer(data, grid):
    raw = data.get("gazetteer")
    if raw is None and os.environ.get("FINDWISE_GAZETTEER"):
        return Gazetteer.from_json_file(os.environ["FINDWISE_GAZETTEER"], grid)
    if raw is None:
        return None
    if isinstance(raw, dict) and isinstance(raw.get("places"), list) and len(raw["places"]) > MAX_PLACES:
        raise ValueError("구역명 사전이 너무 큽니다.")
    return Gazetteer.from_dict(raw, grid)


def missing_fields(event) -> list:
    """승인하려면 사람이 채워야 하는 항목. 화면이 승인 버튼을 막고 필수 표시를 하는 근거다.
    수색 완료는 위치와 반경, 흔적 발견은 위치가 있어야 지도에 반영된다. 나머지 유형은 없어도 처리할 수 있다."""
    if event.type not in (EventType.SEARCHED, EventType.CLUE):
        return []
    if not event.location.resolved:
        return ["location"]
    if event.type == EventType.SEARCHED and not event.location.radius_m:
        return ["radius_m"]
    return []


def _extract(grid, data, llm_client=None):
    text = _text(data, "text", required=True, limit=MAX_TEXT)
    report_id = _text(data, "report_id", required=True, limit=64)
    reference = _point(data["reference_point"], "reference_point") if data.get("reference_point") is not None else None
    result = extract_report(text, report_id, _text(data, "reporter"), _text(data, "time", limit=40) or None,
                            gazetteer=_gazetteer(data, grid), reference_xy=reference, grid=grid,
                            fallback=make_fallback(llm_client) if llm_client is not None else None)
    report = result.report
    payload = report.to_dict()
    missing = {e.event_id: missing_fields(e) for e in report.events}
    for item in payload["events"]:
        item["missing"] = missing.get(item["event_id"], [])
    return {"report": payload, "warnings": list(result.warnings),
            "pending": [e.event_id for e in report.events if e.status == Status.PENDING]}


def _cells(data, size):
    cells = data.get("cells")
    if not isinstance(cells, list) or not 1 <= len(cells) <= MAX_CELLS:
        raise ValueError("현재 ABM 시점의 셀 값을 확인해 주세요.")
    probabilities = np.zeros(size, dtype=float)
    indices = []
    for item in cells:
        if not isinstance(item, list) or len(item) != 2:
            raise ValueError("현재 ABM 시점의 셀 값을 확인해 주세요.")
        index, mass = item
        if (type(index) is not int or not 0 <= index < size or isinstance(mass, bool) or
                not isinstance(mass, (int, float)) or not math.isfinite(mass) or not 0 < mass <= 1 or
                probabilities[index] != 0):
            raise ValueError("현재 ABM 시점의 셀 값을 확인해 주세요.")
        probabilities[index] = mass
        indices.append(index)
    if not math.isclose(float(probabilities.sum()), 1, abs_tol=1e-8):
        raise ValueError("현재 ABM 시점의 셀 값을 확인해 주세요.")
    return probabilities, indices


def _review(grid, data):
    event = event_from_dict(data["event"])
    location = event.location
    for value in (location.x, location.y, location.lat, location.lon, location.radius_m):
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or
                                  not math.isfinite(value)):
            raise ValueError("이벤트 위치 값을 확인해 주세요.")
    if location.radius_m is not None and not 0 < location.radius_m <= MAX_RADIUS_M:
        raise ValueError(f"반경은 0보다 크고 {MAX_RADIUS_M:.0f} m 이하여야 합니다.")
    applied_ids = data.get("applied_ids", [])
    if (not isinstance(applied_ids, list) or len(applied_ids) > 1000 or
            any(not isinstance(v, str) or len(v) > 64 for v in applied_ids)):
        raise ValueError("반영된 보고 목록을 확인해 주세요.")
    if event.event_id in applied_ids:
        raise ValueError("이미 반영된 보고입니다.")
    edits = data.get("edits")
    if edits is not None and not isinstance(edits, dict):
        raise ValueError("수정 내용을 확인해 주세요.")

    after, record = review_event(event, data["decision"], data["reviewer"], edits=edits,
                                 reason=_text(data, "reason", limit=1000), at=_text(data, "at", limit=40) or None)
    # 확률을 바꾸는 처리(수색 완료·흔적 발견 승인)만 셀 값이 꼭 필요하다. 진입 불가·위험 요소·거절은 없어도 된다.
    needs_cells = after.status in APPLICABLE_STATUS and after.type in (EventType.SEARCHED, EventType.CLUE)
    if needs_cells or data.get("cells") is not None:
        probabilities, indices = _cells(data, grid.rows * grid.cols)
        base = probabilities.reshape(grid.shape)
    else:
        indices = []
        base = np.full(grid.shape, 1.0 / (grid.rows * grid.cols))  # 확률이 바뀌지 않으므로 모양만 맞춘다
    before = new_state(base)
    # 셀 목록은 확률이 있는 셀 전부이므로, 목록 밖에 확률을 만들지 않는 방식(only_existing)으로 반영한다.
    result = apply_event(before, after, grid, clue=ClueParams(only_existing=bool(indices)))
    if indices:
        outside = float(result.prob.sum()) - float(sum(result.prob.flat[i] for i in indices))
        if abs(outside) > 1e-9:
            raise ValueError("이 보고는 현재 셀 목록 밖의 확률을 바꿉니다.")
    entry = result.log[-1]
    return {
        "event": event_to_dict(after),
        "record": record,
        "applied": bool(entry.get("applied")),
        "reason": entry.get("reason", ""),
        "changed": not np.allclose(before.prob, result.prob, rtol=1e-12, atol=1e-15),
        "cells": [[index, float(result.prob.flat[index])] for index in indices],
        "markers": [dict(m) for m in result.markers],
    }


def radio_preview(grid_manifest, data, *, llm_client=None):
    if not isinstance(data, dict):
        raise ValueError("요청 형식을 확인해 주세요.")
    grid = GridSpec.from_dict(grid_manifest)
    action = data.get("action")
    if action == "extract":
        return _extract(grid, data, llm_client)
    if action == "review":
        return _review(grid, data)
    raise ValueError("action은 'extract' 또는 'review'여야 합니다.")


def run(grid_text, body_text, llm_client=None):
    """표준입력·인자 문자열을 받아 결과 dict를 돌려준다. 오류는 {"error": ...}로 바꾼다."""
    try:
        client = llm_client if llm_client is not None else llm_from_env()  # 키가 없으면 None (AI 보조 꺼짐)
        return radio_preview(json.loads(grid_text), json.loads(body_text), llm_client=client)
    except ValueError as error:  # ReviewError, JSON 오류, 검증 오류를 포함한다
        return {"error": str(error)}
    except (KeyError, TypeError):
        return {"error": "요청 입력 형식을 확인해 주세요."}


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1], sys.stdin.read()), allow_nan=False, ensure_ascii=False))

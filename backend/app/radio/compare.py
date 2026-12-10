"""규칙 단독과 규칙+AI 보조를 같은 시험지로 비교한다 (계획서 P0-08).

evaluate.py의 시험지·점수 계산을 그대로 쓰고, 아래를 더한다.
  - 두 가지 설정을 나란히 잰다: ① 규칙만 ② 규칙 + AI 보조(llm_assist: 규칙이 못 읽은 문장의 '유형'만 AI가 추천)
  - 잘못 확정한 좌표: 시험지에서 `"no_coordinate": true`로 표시한 문항(기준 지점이 불분명한 위치)에서 이벤트에
    좌표가 확정되면 센다. 안전 지표이므로 0이어야 한다.
  - AI가 만든 이벤트 수, 호출 수, 실패·형식 오류 수, 응답 시간(평균·95%·최대)
  - AI 보조가 고친 문항(helped)과 망친 문항(hurt)
  - 재현에 필요한 기록: 시험지·구역명 사전의 SHA-256, 모델 이름, 프롬프트(SYSTEM_PROMPT)의 SHA-256, 측정 시각

실행 (저장소 루트):
    PYTHONPATH=backend python -m app.radio.compare data/samples/radio-test-set-final.json \
        --gazetteer data/samples/radio-gazetteer-example.json
    PYTHONPATH=backend python -m app.radio.compare data/samples/radio-test-set-final.json --no-llm
    PYTHONPATH=backend python -m app.radio.compare data/samples/radio-test-set-final.json --json --out data/evaluation/final-gpt4o-mini.json

AI 보조는 환경변수 OPENAI_API_KEY가 있을 때만 잰다(없으면 규칙만 잰다). 시험지 문장은 합성 문장이지만 외부 서비스(OpenAI)로
전송되므로, 실제 무전 내용을 시험지에 넣지 않는다. AI는 같은 입력에도 답이 달라질 수 있어 한 번의 결과는 참고값이다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .evaluate import load_test_set, score, sha256_file
from .extract import extract_report
from .llm_assist import SYSTEM_PROMPT, make_fallback, parse_type
from .locate import Gazetteer
from .update_map import GridSpec

AI_NOTE_PREFIX = "[AI 해석]"


def _valid_reply(reply: object) -> bool:
    """답이 약속한 형식(유형 4개 중 하나, 또는 {"type": null})인가."""
    if parse_type(reply) is not None:
        return True
    try:
        return json.loads(reply) == {"type": None}  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False


class CountingClient:
    """LLM 클라이언트를 감싸 호출 수, 실패 수, 형식 오류 수, 응답 시간을 센다. 답은 그대로 전달한다."""

    def __init__(self, client):
        self._client = client
        self.calls = 0
        self.errors = 0
        self.invalid = 0
        self.latencies: list[float] = []

    def complete(self, system: str, user: str, schema: dict) -> str:
        self.calls += 1
        start = time.perf_counter()
        try:
            reply = self._client.complete(system, user, schema)
        except Exception:
            self.errors += 1
            raise
        finally:
            self.latencies.append(time.perf_counter() - start)
        if not _valid_reply(reply):
            self.invalid += 1
        return reply

    def stats(self) -> dict:
        ordered = sorted(self.latencies)
        p95 = ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)] if ordered else None
        return {"calls": self.calls, "errors": self.errors, "invalid_replies": self.invalid,
                "latency_avg_s": sum(ordered) / len(ordered) if ordered else None,
                "latency_p95_s": p95, "latency_max_s": ordered[-1] if ordered else None}


class RecordingPredictor:
    """evaluate.score에 넘기는 Predictor. 문장별로 확정된 좌표 수와 AI 이벤트 수를 따로 기록한다."""

    def __init__(self, *, gazetteer: Optional[Gazetteer] = None, reference_xy=None,
                 grid: Optional[GridSpec] = None, client: Optional[CountingClient] = None):
        self.gazetteer, self.reference_xy, self.grid, self.client = gazetteer, reference_xy, grid, client
        self.records: dict[str, dict] = {}

    def __call__(self, text: str) -> list[dict]:
        fallback = make_fallback(self.client) if self.client is not None else None
        try:
            extraction = extract_report(text, report_id="compare", gazetteer=self.gazetteer,
                                        reference_xy=self.reference_xy, grid=self.grid, fallback=fallback)
        except ValueError:
            self.records[text] = {"coordinates": 0, "ai_events": 0}
            return []
        events = extraction.report.events
        self.records[text] = {
            "coordinates": sum(1 for e in events if e.location.resolved),
            "ai_events": sum(1 for e in events if e.note.startswith(AI_NOTE_PREFIX)),
        }
        return [{"type": e.type.value, "location": e.location.value, "confidence": e.confidence.value}
                for e in events]


def load_flags(path) -> tuple[set[str], str]:
    """시험지에서 no_coordinate가 true인 문항 id와, 시험지 종류(set_role)를 읽는다."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    ids = {c["id"] for c in data["cases"] if isinstance(c, dict) and c.get("no_coordinate") is True}
    return ids, str(data.get("set_role", ""))


def run_variant(cases: list[dict], no_coordinate_ids: set[str], predictor: RecordingPredictor) -> dict:
    result = score(cases, predictor)
    records = predictor.records
    result["wrong_coordinates"] = {
        "cases": len(no_coordinate_ids),
        "wrong": sum(records[c["text"]]["coordinates"] for c in cases if c["id"] in no_coordinate_ids)}
    result["ai_events"] = sum(r["ai_events"] for r in records.values())
    if predictor.client is not None:
        result["llm"] = predictor.client.stats()
    return result


def compare(cases: list[dict], no_coordinate_ids: set[str], *, gazetteer=None, reference_xy=None, grid=None,
            client=None) -> dict:
    """{"rules": 점수, "ai": 점수 또는 없음, "helped": [...], "hurt": [...]}"""
    rules = run_variant(cases, no_coordinate_ids,
                        RecordingPredictor(gazetteer=gazetteer, reference_xy=reference_xy, grid=grid))
    out = {"rules": rules}
    if client is None:
        return out
    ai = run_variant(cases, no_coordinate_ids,
                     RecordingPredictor(gazetteer=gazetteer, reference_xy=reference_xy, grid=grid,
                                        client=CountingClient(client)))
    failed_rules = {f["id"] for f in rules["failures"]}
    failed_ai = {f["id"] for f in ai["failures"]}
    out["ai"] = ai
    out["helped"] = sorted(failed_rules - failed_ai)
    out["hurt"] = sorted(failed_ai - failed_rules)
    return out


# ---- 출력 ----------------------------------------------------------------
def _pct(value: Optional[float]) -> str:
    return "   -  " if value is None else f"{value * 100:5.1f}%"


def _frac(part: dict) -> str:
    return f"{part['correct']}/{part['n']}"


def _sec(value: Optional[float]) -> str:
    return "-" if value is None else f"{value:.2f}초"


def _pad_left(text: str, width: int) -> str:
    """한글처럼 폭이 2칸인 글자를 고려해 오른쪽 맞춤으로 채운다."""
    used = sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)
    return " " * max(0, width - used) + text


def _pad_right(text: str, width: int) -> str:
    used = sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)
    return text + " " * max(0, width - used)


def format_comparison(result: dict, meta: dict) -> str:
    rules, ai = result["rules"], result.get("ai")
    lines = [f"규칙 vs AI 보조 비교 · 문항 {rules['n_cases']}개 · 시험지 종류 {meta.get('set_role') or '미지정'}",
             f"시험지 {meta['test_set']['path']}  SHA-256 {meta['test_set']['sha256']}"]
    if meta.get("gazetteer"):
        lines.append(f"구역명 사전 {meta['gazetteer']['path']}  SHA-256 {meta['gazetteer']['sha256']}")
    if ai is not None:
        lines.append(f"AI 모델 {meta['llm']['model']} · 프롬프트 SHA-256 {meta['llm']['prompt_sha256']}")
    lines.append(f"측정 시각 {meta['measured_at']}")
    header = " " * 32 + _pad_left("규칙만", 10) + (_pad_left("규칙+AI", 10) if ai is not None else "")
    lines += ["", header]

    def row(label: str, getter) -> None:
        cells = [getter(rules)] + ([getter(ai)] if ai is not None else [])
        lines.append(_pad_right(label, 32) + "".join(_pad_left(c, 10) for c in cells))

    row("micro F1", lambda r: _pct(r["micro_f1"]).strip())
    row("macro F1", lambda r: _pct(r["macro_f1"]).strip())
    row("유형이 모두 맞은 문항", lambda r: f"{r['type_exact_cases']}/{r['n_cases']}")
    row("유형·위치·강도 모두 맞음", lambda r: f"{r['full_exact_cases']}/{r['n_cases']}")
    row("위치 표현 정확도", lambda r: _frac(r["location"]))
    row("확인 강도 정확도", lambda r: _frac(r["confidence"]))
    row("기록만(이벤트 없음) 정확도", lambda r: _frac(r["log_only"]))
    row("잘못 확정한 좌표(0이어야 함)", lambda r: f"{r['wrong_coordinates']['wrong']}")
    if ai is not None:
        stats = ai["llm"]
        lines += ["", f"[AI 보조] 이벤트 {ai['ai_events']}개 생성 · 호출 {stats['calls']}회 · 실패 {stats['errors']}회 · "
                      f"형식 오류 {stats['invalid_replies']}회",
                  f"  응답 시간 평균 {_sec(stats['latency_avg_s'])} · 95% {_sec(stats['latency_p95_s'])} · "
                  f"최대 {_sec(stats['latency_max_s'])}",
                  f"  AI가 고친 문항 {len(result['helped'])}개: {', '.join(result['helped']) or '-'}",
                  f"  AI가 망친 문항 {len(result['hurt'])}개: {', '.join(result['hurt']) or '-'}"]
    last = ai if ai is not None else rules
    if last["failures"]:
        lines += ["", f"[{'규칙+AI' if ai is not None else '규칙만'}에서 틀린 문항 {len(last['failures'])}개]"]
        for failure in last["failures"]:
            lines.append(f"  {failure['id']}  {failure['text']}")
            lines.append(f"      정답: {_events(failure['expected'])}")
            lines.append(f"      결과: {_events(failure['predicted'])}")
    return "\n".join(lines)


def _events(events: list[dict]) -> str:
    if not events:
        return "(이벤트 없음)"
    return " / ".join(f"{e['type']}·{e['location'] or '위치없음'}·{e['confidence']}" for e in events)


# ---- 명령줄 --------------------------------------------------------------
def main(argv: Optional[list[str]] = None) -> int:
    from .llm_client import from_env  # 키가 필요할 때만 불러온다

    parser = argparse.ArgumentParser(description="규칙 단독과 규칙+AI 보조를 같은 시험지로 비교한다")
    parser.add_argument("test_set", help="시험지 JSON 경로")
    parser.add_argument("--gazetteer", help="구역명 사전 JSON (위치 확정까지 포함해 잰다)")
    parser.add_argument("--grid", help="격자 JSON")
    parser.add_argument("--reference", nargs=2, type=float, metavar=("X", "Y"), help="보고 대원의 투영좌표")
    parser.add_argument("--no-llm", action="store_true", help="AI 보조를 재지 않고 규칙만 잰다")
    parser.add_argument("--json", action="store_true", help="결과를 JSON으로 출력")
    parser.add_argument("--out", help="결과 JSON을 저장할 경로 (이미 있으면 덮어쓰지 않는다)")
    args = parser.parse_args(argv)

    try:
        cases, digest = load_test_set(args.test_set)
        no_coordinate_ids, role = load_flags(args.test_set)
        grid = GridSpec.from_json_file(args.grid) if args.grid else None
        gazetteer = Gazetteer.from_json_file(args.gazetteer, grid) if args.gazetteer else None
    except (ValueError, OSError, KeyError) as error:
        print(f"오류: {error}", file=sys.stderr)
        return 1
    client = None if args.no_llm else from_env()
    if client is None and not args.no_llm:
        print("OPENAI_API_KEY가 없거나 FINDWISE_LLM이 꺼져 있어 AI 보조는 재지 않고 규칙만 잽니다.", file=sys.stderr)
    elif client is not None:
        print(f"시험지 문장이 OpenAI({client.model})로 전송됩니다.", file=sys.stderr)

    result = compare(cases, no_coordinate_ids, gazetteer=gazetteer,
                     reference_xy=tuple(args.reference) if args.reference else None, grid=grid, client=client)
    meta = {"measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "set_role": role,
            "test_set": {"path": args.test_set, "sha256": digest}}
    if args.gazetteer:
        meta["gazetteer"] = {"path": args.gazetteer, "sha256": sha256_file(args.gazetteer)}
    if client is not None:
        meta["llm"] = {"model": client.model, "prompt_sha256": hashlib.sha256(SYSTEM_PROMPT.encode("utf-8")).hexdigest()}
    payload = {"meta": meta, **result}
    if args.out:
        try:
            with open(args.out, "x", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
        except FileExistsError:
            print(f"오류: {args.out}이(가) 이미 있어 덮어쓰지 않습니다. 다른 이름을 쓰세요.", file=sys.stderr)
            return 1
    print(json.dumps(payload, ensure_ascii=False, indent=2) if args.json else format_comparison(result, meta))
    return 0


if __name__ == "__main__":
    sys.exit(main())

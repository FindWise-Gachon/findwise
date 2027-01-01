"""텍스트 무전 보고를 이벤트 후보로 구조화한다 (규칙 기반, 1단계).

프로토타입(index.html의 parseReport) 규칙을 모듈로 옮기고 아래를 보완했다.
  - 부정 표현 처리: "발견하지 못했다"는 흔적 발견이 아니라 수색 완료(미발견), "위험은 없다"는 위험 요소가 아니다
  - 여러 문장이면 문장마다 이벤트 후보를 만든다 (쉼표로는 나누지 않는다)
  - 위치 표현을 문자열로 뽑는다 (예: "동쪽 계곡"). 좌표(x, y)는 구역명 사전이나 보고 대원의 기준 좌표를 넘겼을 때만
    locate가 채운다(지명 하나, 또는 '여기서 북쪽 200m'). 그 밖에는 좌표 없이 표현만 남기고, 좌표가 없으면
    승인해도 지도에 반영되지 않고 기록만 남는다 (지도 클릭으로 지정)
  - 분류하지 못한 보고는 이벤트를 만들지 않고 '기록만'으로 둔다

이 모듈은 AI가 아니며, 결과는 모두 '승인 대기'다. 지휘관이 유형·위치·확인 강도를 확인하고 고친 뒤에만
지도에 반영한다(AGENTS.md: 현장 보고는 검토·승인 후에만 반영).

명령줄(개발용 미리보기에서 호출할 때):
    PYTHONPATH=backend python -m app.radio.extract "동쪽 계곡 수색 완료, 아무것도 없습니다."
    PYTHONPATH=backend python -m app.radio.extract "여기서 북쪽 200m 수색 완료" --reference 270000 4182000
    PYTHONPATH=backend python -m app.radio.extract "두 번째 갈림길 수색 완료" --gazetteer data/samples/radio-gazetteer-example.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Optional

from .locate import Gazetteer, Place, _key, parse_relative, resolve_from_place, resolve_relative
from .schema import Confidence, EventType, FieldEvent, Location, RadioReport, Status
from .update_map import GridSpec

# ---- 위치 표현 ---------------------------------------------------------
_B = r"(?<![가-힣A-Za-z0-9])"  # 단어 시작 (예: '에서'의 '서'를 방향으로 읽지 않기 위해)
_DIR = r"(?:북서|북동|남서|남동|동|서|남|북)"
_FEATURE = r"(?:계곡|능선|사면|등산로|절벽|폭포|정상|봉우리|숲|개울|하천|임도|갈림길|주차장|전망대|바위|암벽)"
_LOC_FULL = re.compile(rf"{_B}{_DIR}(?:쪽|부)?\s*{_FEATURE}")
_LOC_DIR = re.compile(rf"{_B}{_DIR}(?:쪽|부)")
_LOC_ZONE = re.compile(rf"{_B}(?:제\s*)?\d+\s*(?:구역|구간|지구)")  # "3구역" 같은 번호 구역
_LOC_RELATIVE = re.compile(r"여기|현재\s*위치|제\s*위치|우리\s*위치")

# ---- 유형 규칙 (위에서부터 먼저 맞는 것) ----------------------------------
_INCOMPLETE = re.compile(
    r"못\s*갔.*(봤|수색)|미완료|완료\s*아님"
    r"|(?:수색\s*)?(?:완료|종료|마무리)\s*(?:가\s*)?(?:아닙니다|아니에요|아니고|아님)"
    r"|안\s*끝|끝(?:나|내)지\s*(?:않|못)|완료되지\s*않|마치지\s*(?:못|않)"
    r"|못\s*(?:끝|마쳤|마쳐|마치|마무리|완료|종료)|(?:완료|종료|마무리)\S{0,4}\s*못"
)
# 이미 해소된 위험·통제는 새 이벤트가 아니다 (기록만)
_RESOLVED = re.compile(r"(?:위험|낙석|붕괴|통제|통행|진입)\S{0,4}\s*(?:\S{1,5}\s*)?"
                       r"(?:해제|해소|사라|없어졌|풀렸|치웠|치워|치운|제거|복구)")
# "위험은 없다", "위험한 곳은 없었고"처럼 위험 바로 뒤에서 부정하는 표현 (곳·지역 같은 말 한 마디만 사이에 허용:
# 아무 말이나 허용하면 "낙석 위험, 길도 없습니다"의 위험을 놓친다)
_HAZARD_NEGATED = re.compile(r"(위험|낙석|붕괴)\S{0,3}\s*(?:(?:곳|지역|구간|부분|데|것)\S{0,2}\s*)?(없|아니)")
# 앞선 보고를 취소·정정하는 말은 새 이벤트가 아니다. 어느 이벤트를 어떻게 고치는지 규칙이 알 수 없으므로
# 이벤트를 만들지 않고, 지휘관이 이전 이벤트를 거절한 뒤 올바른 내용으로 다시 보고하게 한다
_RETRACTION = re.compile(r"취소|철회|정정|번복|착오|잘못\s*(?:말씀|보고|전달|알려|들었|봤|확인)|없던\s*(?:일|걸로)"
                         r"|무시\s*(?:하세요|해\s*주|바랍|하십시오)")
# "A가 아니라 B", "A는 아니고 B": A는 부정된 내용이다. B만 읽는다. "뿐만 아니라"는 부정이 아니라 추가다
_NOT_BUT = re.compile(r"(?:것|게|건|거|이|가|은|는)?\s*아니(?:라|고)(?![가-힣])")
_ADDITIVE = re.compile(r"뿐(?:만)?\s*아니라")
_HAZARD = re.compile(r"낙석|위험|붕괴")
_BLOCKED = re.compile(
    r"진입\s*불가|접근\s*불가|통행\s*불가|못\s*내려|못\s*갔"
    r"|(?:올라갈|건널|건너갈|지나갈|지날|통과할|들어갈|내려갈|넘을|갈|진입할|접근할|통행할)\s*수(?:가)?\s*없"
    r"|(?:진입|접근|통행|통과)(?:이|가)?\s*안\s*(?:됩|돼|된)|막혀|막혔|막고\s*있|끊겨|끊겼|끊어졌")
_NOT_FOUND = re.compile(
    r"미발견|아무것도\s*없|흔적\s*없|단서\s*없|없어요|없습니다|없음"
    r"|발견\s*(?:하지\s*)?못|발견되지\s*않|찾지\s*못|찾을\s*수\s*없|못\s*(?:찾|발견)")
_NO_PATH = re.compile(r"길(?:도|이|은|는|조차)?\s*없")
_CLUE = re.compile(
    r"발견|습득|찾았"
    r"|(?:발자국|자국|신발|장갑|모자|스틱|물병|로프|배낭|옷|흔적).{0,12}(?:보이|보입|있습|있어|떨어져|봤)")
_SEARCHED = re.compile(
    r"수색.*(?:완료|끝|마쳤|종료|마무리)|꼼꼼(?:히|하게).*봤|대충.*훑|확인.*완료|살펴\s*봤|훑어\s*봤"
    r"|둘러\s*봤|둘러봤|다\s*봤|클리어")

# ---- 확인 강도 ---------------------------------------------------------
_THOROUGH = re.compile(r"꼼꼼|정밀")
_ROUGH = re.compile(r"대충|훑")

# 소수점("1.5 km")은 문장 끝이 아니다: 숫자 사이의 마침표는 나누지 않는다
_SENTENCE_SPLIT = re.compile(r"(?:[!?;\n]|\.(?!\d)|(?<!\d)\.)+")

# 끊긴 말: "수색 완... 완료했습니다"의 말줄임표는 문장 끝이 아니다. 같은 글자를 반복한 더듬기는 한 번으로 줄이고
# "음..." 같은 군말은 뺀다. 원문(raw_text)은 그대로 두고 문장을 나누기 전 복사본에만 쓴다
_ELLIPSIS = r"(?:\.{2,}|…+|·{2,})"
_STUTTER = re.compile(rf"([가-힣]{{1,3}})\s*{_ELLIPSIS}\s*\1")
_FILLER = re.compile(rf"(?:^|(?<=\s))(?:음|어|그|저|에)\s*{_ELLIPSIS}\s*")


def _clean_speech(text: str) -> str:
    for _ in range(2):
        text = _STUTTER.sub(r"\1", text)
    return _FILLER.sub(" ", text)


@dataclass(frozen=True)
class Extraction:
    """구조화 결과. report의 모든 이벤트는 '승인 대기'이며, warnings는 지휘관 확인 화면에 보여 줄 안내다."""
    report: RadioReport
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {"report": self.report.to_dict(), "warnings": list(self.warnings)}


def effective_sentence(sentence: str) -> str:
    """'A가 아니라 B'에서 부정된 A를 제외한다."""
    if _ADDITIVE.search(sentence):
        return sentence

    split = _NOT_BUT.search(sentence)
    if split:
        return sentence[split.end():].strip()

    return sentence

def classify(sentence: str) -> Optional[tuple[EventType, str]]:
    """한 문장의 (이벤트 유형, 일치한 규칙 이름). 판단할 수 없으면 None.

    '위험은 없다'처럼 위험을 부정하는 표현은 위험 요소가 아니며, 같은 표현을 '아무것도 없다(미발견)'로도
    읽지 않도록 그 부분을 뺀 나머지 문장으로 다른 규칙을 판단한다.
    """
    if _RETRACTION.search(sentence):
        return None
    split = _NOT_BUT.search(sentence)
    if split and not _ADDITIVE.search(sentence):
        return classify(sentence[split.end():])  # "A가 아니라 B": 부정된 A는 버리고 B만 읽는다
    if _INCOMPLETE.search(sentence) or _RESOLVED.search(sentence):
        return None
    negated = _HAZARD_NEGATED.search(sentence)
    if _HAZARD.search(sentence) and not negated:
        return EventType.HAZARD, "hazard"
    rest = _HAZARD_NEGATED.sub(" ", sentence) if negated else sentence
    if _BLOCKED.search(rest):
        return EventType.BLOCKED, "blocked"
    if _NOT_FOUND.search(rest) and not _NO_PATH.search(rest):
        return EventType.SEARCHED, "not_found"
    if _CLUE.search(rest):
        return EventType.CLUE, "clue"
    if _SEARCHED.search(rest):
        return EventType.SEARCHED, "searched"
    return None


def split_reports(text: str) -> list[str]:
    reports = []

    # 사건을 서술하는 연결어미 뒤에서만 분리를 시도한다.
    # "위험은 없고" 같은 부정 표현은 여기서 나누지 않는다.
    connected = re.compile(
        r"(?P<first>"
        r"수색\s*(?:을\s*)?(?:완료|종료|마무리)했고"
        r"|발견했고|습득했고"
        r")\s+"
    )

    for sentence in _SENTENCE_SPLIT.split(_clean_speech(text)):
        sentence = sentence.strip()
        if not sentence:
            continue

        # 정정·철회 문장은 임의로 나누지 않는다.
        if _RETRACTION.search(sentence) or _NOT_BUT.search(sentence):
            reports.append(sentence)
            continue

                # "위험이 있고 진입 불가"처럼 위험과 통제가 함께 보고되면 각각 분리한다.
        hazard_blocked = re.search(r"\s*있고\s*", sentence)

        if hazard_blocked:
            left = sentence[:hazard_blocked.start()].strip()
            right = sentence[hazard_blocked.end():].strip()

            left_result = classify(left)

            if (
                left_result is not None
                and left_result[0] == EventType.HAZARD
                and _BLOCKED.search(right)
            ):
                location = find_location(left)

                if location.value:
                    # 뒤쪽 보고에 위치가 생략된 경우 앞쪽 위치를 이어 준다.
                    if not find_location(right).value:
                        right = f"{location.value}에서 {right}"

                    reports.extend([left, right])
                    continue

        parts = [part.strip() for part in sentence.split(",") if part.strip()]

        # 쉼표로 나눈 각 부분이 독립적으로 분류될 때만 분리한다.
        if len(parts) <= 1 or not all(classify(part) is not None for part in parts):
            parts = [sentence]

        for part in parts:
            start = 0

            for match in connected.finditer(part):
                left = part[start:match.end()].strip()
                right = part[match.end():].strip()

                # 양쪽 모두 위치와 이벤트 유형이 있어야 분리한다.
                if (
                    classify(left) is not None
                    and classify(right) is not None
                    and find_location(left).value
                    and find_location(right).value
                ):
                    reports.append(left)
                    start = match.end()

            remainder = part[start:].strip()
            if remainder:
                reports.append(remainder)

    return reports

def is_deliberate_skip(sentence: str) -> bool:
    """규칙이 의도적으로 이벤트 생성을 건너뛰는 문장인지 판단한다."""

    active_sentence = effective_sentence(sentence)

    # "A가 아니라 B"에서 B가 이벤트로 분류되지 않으면
    # 부정·정정 문장으로 보고 AI fallback에도 넘기지 않는다.
    # 반대로 B가 실제 이벤트라면 정상적으로 추출할 수 있도록 한다.
    if (
        _NOT_BUT.search(sentence)
        and not _ADDITIVE.search(sentence)
        and classify(active_sentence) is None
    ):
        return True

    return bool(
        _INCOMPLETE.search(active_sentence)
        or _RESOLVED.search(active_sentence)
        or _HAZARD_NEGATED.search(active_sentence)
        or _RETRACTION.search(sentence)
        or not active_sentence.strip()
    )

def find_location(sentence: str) -> Location:
    """문장에서 위치 표현을 찾는다. 좌표는 정하지 않는다(x, y 없음)."""
    for pattern, kind in ((_LOC_FULL, "지명"), (_LOC_DIR, "지명"), (_LOC_ZONE, "지명"), (_LOC_RELATIVE, "상대위치")):
        found = pattern.search(sentence)
        if found:
            return Location(kind=kind, value=re.sub(r"\s+", " ", found.group(0)).strip())
    return Location(kind="지명", value="")


def locate_sentence(sentence: str, gazetteer: Optional[Gazetteer] = None,
                    reference_xy: Optional[tuple[float, float]] = None,
                    grid: Optional[GridSpec] = None) -> tuple[Location, list[str]]:
    """한 문장의 위치를 (Location, 경고)로 정한다. 좌표를 못 정해도 위치 표현은 남긴다.

    우선순위: 구역명 사전의 지명 > '여기서 북쪽 200m' 같은 상대 위치 > 방향+지형 단어.
    기준을 말하지 않은 상대 위치("동쪽 계곡에서 북쪽 200m")는 어디서부터인지 알 수 없어 계산하지 않는다.
    다만 사전의 지명 뒤에 "에서/부터/기준"이 붙으면("두 번째 갈림길에서 북쪽 200m") 그 지명 좌표에서 계산한다.
    """
    warnings: list[str] = []
    place = None
    if gazetteer is not None:
        place, place_warnings = gazetteer.resolve(sentence)
        warnings += place_warnings
    relative = parse_relative(sentence)
    if relative is None:
        return (place if place is not None else find_location(sentence)), warnings

    start, end = relative.span
    landmark = place if place is not None else find_location(sentence[:start] + " " + sentence[end:])
    if relative.has_reference or not landmark.value:
        # 기준을 말했거나, 기준이 될 만한 다른 위치가 없으면 보고 대원 위치에서 계산한다
        location, relative_warnings = resolve_relative(sentence, reference_xy, grid=grid)
        warnings += relative_warnings
        return (location if location is not None else Location(kind="상대위치", value=relative.text)), warnings
    # 사전의 지명 바로 뒤에 "에서/부터/기준"이 붙은 상대 위치("두 번째 갈림길에서 북쪽 200m")는 그 지명 좌표에서 계산한다
    anchor = _anchor_place(sentence[:start], gazetteer, sentence)
    if anchor is not None:
        location, anchor_warnings = resolve_from_place(sentence, anchor, grid=grid)
        warnings += anchor_warnings
        if location is not None:
            return location, warnings
        return Location(kind="상대위치", value=f"{anchor.name}에서 {relative.text}"), warnings
    warnings.append(f"'{relative.text}'는 기준 지점이 불분명해 계산하지 않았습니다. 지도에서 위치를 지정해 주세요")
    # 지명 중심 좌표를 그대로 돌려주면 '근처 북쪽 200m'가 지명 중심의 확정 위치로 지도에 반영된다. 표현만 남기고 좌표는 비운다
    return Location(kind=landmark.kind, value=landmark.value), warnings


_ANCHOR_SUFFIXES = ("에서부터", "으로부터", "에서", "서부터", "부터", "기준으로", "기준에서", "기준")


def _anchor_place(prefix: str, gazetteer: Optional[Gazetteer], sentence: str) -> Optional[Place]:
    """prefix(상대 위치 표현 앞부분)가 사전 지명 + 기준 조사로 끝나면 그 지명을 돌려준다.
    문장에 사전 지명이 정확히 하나일 때만 인정한다(여럿이면 어느 것이 기준인지 알 수 없다)."""
    if gazetteer is None:
        return None
    found = gazetteer.find(sentence)
    if len(found) != 1:
        return None
    place, _ = found[0]
    compact = _key(prefix)  # 사전 비교와 같은 규칙(공백·대소문자·우리말 서수 통일)
    for name in (place.name, *place.aliases):
        key = _key(name)
        if any(compact.endswith(key + suffix) for suffix in _ANCHOR_SUFFIXES):
            return place
    return None


def find_confidence(sentence: str) -> Confidence:
    if _THOROUGH.search(sentence):
        return Confidence.THOROUGH
    if _ROUGH.search(sentence):
        return Confidence.ROUGH
    return Confidence.NORMAL


def extract_report(text: str, report_id: str, reporter: str = "",
                   time: Optional[str] = None, *, gazetteer: Optional[Gazetteer] = None,
                   reference_xy: Optional[tuple[float, float]] = None,
                   grid: Optional[GridSpec] = None,
                   fallback: Optional[Callable[[str], Optional[EventType]]] = None) -> Extraction:
    """무전 텍스트를 RadioReport(이벤트 후보)로 구조화한다.

    gazetteer, reference_xy(보고 대원의 투영좌표), grid를 주면 위치 좌표도 가능한 만큼 채운다(locate_sentence).
    fallback을 주면 규칙이 유형을 판단하지 못한 문장(일부러 건너뛴 문장 제외)에 대해 유형만 추천받는다(llm_assist).
    추천은 유형 하나일 뿐이다. 위치는 항상 규칙(locate_sentence)이 문장에서 찾고, 이벤트는 '승인 대기'로만 만든다.
    """
    raw = (text or "").strip()
    if not raw:
        raise ValueError("보고 내용이 비어 있습니다")

    warnings: list[str] = []
    events: list[FieldEvent] = []
    sentences = split_reports(raw)
    last_event_sentence = -1  # 마지막으로 이벤트를 만든(또는 합친) 문장의 번호
    carry_not_found = False  # 위치 없이 먼저 나온 "발견하지 못했습니다"를 뒤의 수색 완료 이벤트 메모로 넘긴다
    for index, sentence in enumerate(sentences):
        result = classify(sentence)
        if result is None and fallback is not None and not is_deliberate_skip(sentence):
            guess = fallback(sentence)
            if isinstance(guess, EventType):
                result = (guess, "llm")
                warnings.append(f"규칙으로 읽지 못해 AI가 '{guess.value}'로 해석한 문장: '{sentence}' (승인 전에 꼭 확인해 주세요)")
        if result is None:
            if _RETRACTION.search(sentence):
                warnings.append(f"앞선 보고를 취소·정정하는 문장이라 이벤트를 만들지 않았습니다: '{sentence}' "
                                "(이전 이벤트를 거절하고 올바른 내용으로 다시 보고해 주세요)")
            elif _NOT_BUT.search(sentence) and not _ADDITIVE.search(sentence):
                warnings.append(f"'아니라/아니고'로 부정한 내용이라 이벤트를 만들지 않았습니다: '{sentence}'")
            else:
                warnings.append(f"유형을 판단하지 못한 문장: '{sentence}'")
            continue
        kind, rule = result
        active_sentence = effective_sentence(sentence)

        location, location_warnings = locate_sentence(
            active_sentence, gazetteer, reference_xy, grid
        )

        # 정정된 문장 자체에 위치 정보가 있는지 기록한다.
        # 이후 원문에서 위치를 복구하더라도 이 정보는 유지한다.
        location_in_active_sentence = bool(location.value)

        # 부정 표현 앞에 위치가 있었으면 원문에서 위치를 복구한다.
        # 단, 뒤의 긍정 문장에 위치가 있으면 해당 위치를 우선한다.
        if not location.value and active_sentence != sentence:
            location, location_warnings = locate_sentence(
                sentence, gazetteer, reference_xy, grid
            )
        # 위치 없이 바로 이어진 진입 불가·위험 문장("길이 끊겼습니다")은 앞 이벤트의 설명이다. 이벤트를 늘리지 않는다
        if (kind in (EventType.BLOCKED, EventType.HAZARD) and rule != "llm" and not location.value and events
                and events[-1].type == kind and last_event_sentence == index - 1):
            events[-1].note = f"{events[-1].note}. {sentence}" if events[-1].note else sentence
            last_event_sentence = index
            continue
        warnings += location_warnings
        if (rule == "not_found" and not location.value and not events
                and any((r := classify(s)) is not None and r[0] == EventType.SEARCHED for s in sentences[index + 1:])):
            carry_not_found = True  # 뒤에 수색 완료가 나온다. 따로 이벤트를 만들지 않고 그 이벤트의 메모로 붙인다
            continue
        # 위치 없이 '아무것도 없다'만 말한 문장은 바로 앞 수색 완료 이벤트의 설명으로 붙인다
        if (rule == "not_found" and not location.value and events
                and events[-1].type == EventType.SEARCHED):
            events[-1].note = events[-1].note or "흔적 없음"
            continue
        if rule == "llm":
            note = f"[AI 해석] {active_sentence}"
        elif kind == EventType.SEARCHED:
            note = "흔적 없음" if (rule == "not_found" or carry_not_found) else ""
            carry_not_found = False
        else:
            # 정정된 문장에 위치가 있으면 정정된 내용만 저장한다.
            # 위치가 원문에만 있으면 위치 맥락을 보존하기 위해 원문을 저장한다.
            if active_sentence != sentence and not location_in_active_sentence:
                note = sentence
            else:
                note = active_sentence
        if not location.value:
            warnings.append(f"위치 표현을 찾지 못했습니다: '{sentence}' (지도에서 위치를 지정해야 반영됩니다)")
        events.append(FieldEvent(
            event_id=f"{report_id}-{len(events)}", type=kind, location=location,
            confidence=find_confidence(active_sentence), note=note, status=Status.PENDING))
        last_event_sentence = index

    if not events:
        warnings.append("이벤트를 만들지 못했습니다. 기록만 남기고 지도는 바꾸지 않습니다")
    stamp = time or datetime.now(timezone.utc).isoformat(timespec="seconds")
    report = RadioReport(report_id=report_id, time=stamp, reporter=reporter, raw_text=raw, events=events,
                         status=Status.PENDING if events else Status.LOG_ONLY)
    return Extraction(report=report, warnings=tuple(warnings))


def main(argv: Optional[list[str]] = None) -> None:
    parser = argparse.ArgumentParser(description="무전 텍스트를 이벤트 후보로 구조화한다")
    parser.add_argument("text", nargs="*", help="무전 문장 (없으면 표준입력)")
    parser.add_argument("--gazetteer", help="구역명 사전 JSON")
    parser.add_argument("--grid", help="격자 JSON (사전 좌표 검사, lon/lat 변환, 상대 위치의 격자 밖 검사)")
    parser.add_argument("--reference", nargs=2, type=float, metavar=("X", "Y"), help="보고 대원의 투영좌표")
    args = parser.parse_args(argv)
    text = " ".join(args.text) if args.text else sys.stdin.read()
    try:
        grid = GridSpec.from_json_file(args.grid) if args.grid else None
        gazetteer = Gazetteer.from_json_file(args.gazetteer, grid) if args.gazetteer else None
        output = extract_report(text, report_id="preview", gazetteer=gazetteer, grid=grid,
                                reference_xy=tuple(args.reference) if args.reference else None).to_dict()
    except (ValueError, OSError) as error:
        output = {"error": str(error)}
    print(json.dumps(output, ensure_ascii=False))


if __name__ == "__main__":
    main()

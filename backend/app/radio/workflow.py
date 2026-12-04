"""②~⑥ 연결: 접수 → 승인 처리 → 지도 반영 → 이력 기록을 한 번에 묶는다.

화면·API와 독립된 연결 로직이다. 저장소는 transaction/append_many/entries를 지원해야 한다.
"""
from __future__ import annotations

from typing import Optional

from .history import HistoryError, decision_entries, event_to_dict
from .review import ReviewError, now_iso, review_event
from .schema import FieldEvent, RadioReport
from .update_map import GridSpec, MapState, apply_event


def receive_report(store, report: RadioReport, at: Optional[str] = None) -> dict:
    """보고 접수를 이력에 남긴다. 같은 report_id를 두 번 접수할 수 없다."""
    with store.transaction():
        for e in store.entries():
            if e["kind"] == "report" and e["payload"]["report"]["report_id"] == report.report_id:
                raise HistoryError(f"이미 접수된 보고: {report.report_id}")
        return store.append("report", {"report": report.to_dict()}, at or now_iso())


def decide(state: MapState, store, grid: GridSpec, event: FieldEvent, action: str, reviewer: str, *,
           edits: Optional[dict] = None, reason: str = "", at: Optional[str] = None,
           **apply_kwargs) -> tuple[MapState, FieldEvent]:
    """이벤트를 승인·수정·거절하고, 반영 대상이면 지도에 반영한 뒤 모두 이력에 남긴다.

    중복·현재 지도 버전을 잠금 안에서 확인하고, 승인과 지도 이력을 원자적으로 저장한다.
    저장 실패 시 입력 지도와 이벤트는 유지되며 같은 요청을 재시도할 수 있다.
    같은 event_id를 두 번 처리하려 하면 ReviewError.
    """
    with store.transaction():
        decisions = decision_entries(store.entries())
        if event.event_id in store.reviewed_ids():
            raise ReviewError(f"이미 처리된 이벤트: {event.event_id}")
        expected_version = decisions[-1][1]["version"] if decisions else 1
        applied_ids = {review["event"]["event_id"] for review, result in decisions if result["applied"]}
        if (state.version != expected_version or state.applied_ids != applied_ids or
                len(state.log) != len(decisions)):
            raise HistoryError("다른 보고가 먼저 처리됐습니다. 이력으로 지도를 복원한 뒤 다시 승인해 주세요.")
        at = at or now_iso()
        after, record = review_event(event, action, reviewer, edits=edits, reason=reason, at=at)
        new_state = apply_event(state, after, grid, **apply_kwargs)
        last = new_state.log[-1]
        store.append_many([
            ("review", {"record": record, "event": event_to_dict(after)}, at),
            ("map", {"event_id": after.event_id, "applied": bool(last["applied"]),
                     "reason": last.get("reason", ""), "version": new_state.version}, at),
        ])
        return new_state, after

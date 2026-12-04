"""⑥ 이력 저장: 추가만 가능한 이력 + 이력으로 지도 상태 재생.

항목은 순번(seq), 시각, 종류(kind), 내용(payload), 직전 항목의 해시(prev), 자기 해시(hash)를 가진다.
해시 체인이라 중간 항목을 고치거나 빼면 verify()가 찾아낸다 (SHA-256).

종류
  report   : 무전 보고 접수 (RadioReport dict)
  review   : 승인/수정/거절 처리 (기록 dict + 처리 후 이벤트 스냅샷)
  map      : 지도 반영 결과 (applied, reason, version)

저장소는 MemoryHistory와 JsonlHistory다. transaction 안에서 append_many로 승인과 지도 기록을 함께 저장한다.
파일 저장은 같은 디렉터리의 임시 파일을 fsync한 뒤 교체하며, 별도 잠금 파일로 요청을 직렬화한다.
공유 네트워크 파일 시스템·다중 서버 운영은 별도 DB 저장소가 필요하다.
"""
from __future__ import annotations

import hashlib
import json
import os
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock
from typing import Iterable, Optional

from .schema import Confidence, EventType, FieldEvent, Location, Status
from .update_map import GridSpec, MapState, apply_event, new_state

GENESIS = "0" * 64


class HistoryError(ValueError):
    """이력이 손상됐거나 잘못된 항목을 넣으려 했을 때."""


def event_to_dict(e: FieldEvent) -> dict:
    return {"event_id": e.event_id, "type": e.type.value,
            "location": {k: v for k, v in vars(e.location).items() if v is not None},
            "confidence": e.confidence.value, "note": e.note, "status": e.status.value}


def event_from_dict(d: dict) -> FieldEvent:
    return FieldEvent(event_id=d["event_id"], type=EventType(d["type"]), location=Location(**d.get("location", {})),
                      confidence=Confidence(d.get("confidence", Confidence.NORMAL.value)),
                      note=d.get("note", ""), status=Status(d.get("status", Status.PENDING.value)))


def _digest(seq: int, at: str, kind: str, payload: dict, prev: str) -> str:
    body = json.dumps({"seq": seq, "at": at, "kind": kind, "payload": payload, "prev": prev},
                      sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def verify_entries(entries: Iterable[dict]) -> list[str]:
    """해시 체인과 순번을 검사해 문제 목록을 돌려준다 (비어 있으면 정상)."""
    problems, prev, expected_seq = [], GENESIS, 1
    for entry in entries:
        if not isinstance(entry, dict):
            problems.append("이력 항목은 객체여야 합니다")
            continue
        seq = entry.get("seq")
        if seq != expected_seq:
            problems.append(f"순번 {expected_seq}이어야 하는데 {seq}")
        if entry.get("prev") != prev:
            problems.append(f"#{seq}: 직전 해시가 맞지 않음")
        try:
            ok = _digest(entry["seq"], entry["at"], entry["kind"], entry["payload"], entry["prev"]) == entry.get("hash")
        except (KeyError, TypeError, ValueError):
            ok = False
        if not ok:
            problems.append(f"#{seq}: 내용이 해시와 맞지 않음")
        prev, expected_seq = entry.get("hash", ""), expected_seq + 1
    return problems


class MemoryHistory:
    def __init__(self, entries: Optional[list[dict]] = None):
        self._lock = RLock()
        self._entries: list[dict] = deepcopy(list(entries or []))
        problems = verify_entries(self._entries)
        if problems:
            raise HistoryError("; ".join(problems))

    @contextmanager
    def transaction(self):
        with self._lock:
            yield

    def _persist(self, entries: list[dict]) -> None:
        pass

    def append(self, kind: str, payload: dict, at: str) -> dict:
        return self.append_many([(kind, payload, at)])[0]

    def append_many(self, items: Iterable[tuple[str, dict, str]]) -> list[dict]:
        """Publish every entry together; leave memory and the saved file intact on failure."""
        with self.transaction():
            pending = []
            prev = self._entries[-1]["hash"] if self._entries else GENESIS
            for kind, payload, at in items:
                if not isinstance(kind, str) or not kind or not isinstance(payload, dict):
                    raise HistoryError("kind와 dict payload가 필요합니다")
                payload = json.loads(json.dumps(payload, ensure_ascii=False, allow_nan=False))
                seq = len(self._entries) + len(pending) + 1
                entry = {"seq": seq, "at": at, "kind": kind, "payload": payload, "prev": prev,
                         "hash": _digest(seq, at, kind, payload, prev)}
                pending.append(entry)
                prev = entry["hash"]
            if pending:
                snapshot = self._entries + pending
                self._persist(snapshot)
                self._entries = snapshot
            return deepcopy(pending)

    def entries(self) -> list[dict]:
        with self.transaction():
            return deepcopy(self._entries)

    def verify(self) -> list[str]:
        return verify_entries(self.entries())

    def reviewed_ids(self) -> set[str]:
        return {e["payload"]["record"]["event_id"] for e in self.entries() if e["kind"] == "review"}


class JsonlHistory(MemoryHistory):
    """Preserve JSONL format while publishing complete transactions by atomic replacement."""

    def __init__(self, path):
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._depth = 0
        super().__init__()
        with self.transaction():
            pass

    def _read(self):
        entries = []
        if self.path.exists():
            for n, line in enumerate(self.path.read_text(encoding="utf-8").splitlines(), 1):
                if not line.strip():
                    continue
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise HistoryError(f"{self.path} {n}행을 읽을 수 없습니다: {exc.msg}") from None
        problems = verify_entries(entries)
        if problems:
            raise HistoryError("; ".join(problems))
        return entries

    @contextmanager
    def transaction(self):
        with self._lock:
            if self._depth:
                yield
                return
            # Keep the lock on a stable sidecar: the JSONL inode changes at commit.
            with self.path.with_name(self.path.name + ".lock").open("a+b") as lock:
                try:
                    if os.name == "nt":
                        import msvcrt
                        lock.seek(0)
                        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError as exc:
                    raise HistoryError("다른 요청이 이력을 처리 중입니다. 기록을 다시 읽고 재시도해 주세요.") from exc
                # Closing the handle releases the OS lock, including on exceptions.
                self._entries = self._read()
                self._depth = 1
                try:
                    yield
                finally:
                    self._depth = 0

    def _persist(self, entries: list[dict]) -> None:
        temporary = None
        try:
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent,
                                    prefix=f".{self.path.name}.", suffix=".tmp", delete=False) as f:
                temporary = Path(f.name)
                for entry in entries:
                    f.write(json.dumps(entry, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n")
                f.flush()
                os.fsync(f.fileno())
            os.replace(temporary, self.path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)


def decision_entries(entries: list[dict]) -> list[tuple[dict, dict]]:
    """Refuse incomplete/duplicate legacy decisions instead of replaying an orphan approval."""
    decisions, seen = [], set()
    for index, entry in enumerate(entries):
        if entry["kind"] == "review":
            try:
                review = entry["payload"]
                result = entries[index + 1]
                event_id = review["event"]["event_id"]
                if (review["record"]["event_id"] != event_id or event_id in seen or
                        result["kind"] != "map" or result["payload"]["event_id"] != event_id or
                        type(result["payload"]["version"]) is not int or
                        type(result["payload"]["applied"]) is not bool):
                    raise ValueError
            except (IndexError, KeyError, TypeError, ValueError):
                raise HistoryError("승인과 지도 반영 이력이 일치하지 않습니다. 기록 확인이 필요합니다.") from None
            decisions.append((review, result["payload"]))
            seen.add(event_id)
        elif entry["kind"] == "map" and (index == 0 or entries[index - 1]["kind"] != "review"):
            raise HistoryError("승인 없는 지도 반영 이력이 있습니다.")
    return decisions


def replay(prior, grid: GridSpec, entries: Iterable[dict], **apply_kwargs) -> MapState:
    """이력의 review 항목을 순서대로 다시 적용해 지도 상태를 복원한다.
    prior는 처음 확률 격자(합 1)다. 같은 격자·같은 사전 확률이어야 같은 결과가 나온다."""
    entries = list(entries)
    problems = verify_entries(entries)
    if problems:
        raise HistoryError("이력 검증 실패: " + "; ".join(problems))
    state = new_state(prior)
    for review, result in decision_entries(entries):
        state = apply_event(state, event_from_dict(review["event"]), grid, **apply_kwargs)
        if state.version != result["version"] or bool(state.log[-1]["applied"]) != result["applied"]:
            raise HistoryError("복원된 지도와 저장된 반영 결과가 다릅니다. 격자와 계산 조건을 확인해 주세요.")
    return state

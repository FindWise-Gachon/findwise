from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch

import numpy as np

from app.radio.history import HistoryError, JsonlHistory, MemoryHistory, replay
from app.radio.review import APPROVE, REJECT, ReviewError
from app.radio.schema import Confidence, EventType, FieldEvent, Location, Status
from app.radio.update_map import GridSpec, new_state
from app.radio.workflow import decide

GRID = GridSpec(x0=0, y0=300, cell_m=10, rows=30, cols=30, crs="EPSG:32611", grid_id="atomic")
PRIOR = np.full(GRID.shape, 1 / 900)
TIME = "2026-12-04T00:00:00+00:00"


def event(event_id="e1"):
    return FieldEvent(event_id, EventType.SEARCHED, Location(x=150, y=150, radius_m=50), Confidence.NORMAL)


class AtomicHistoryTests(unittest.TestCase):
    def test_memory_failure_keeps_input_and_history_and_allows_retry(self):
        store, state, pending = MemoryHistory(), new_state(PRIOR), event()
        with patch.object(store, "_persist", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                decide(state, store, GRID, pending, APPROVE, "reviewer", at=TIME)
        self.assertEqual(store.entries(), [])
        self.assertEqual(pending.status, Status.PENDING)
        np.testing.assert_array_equal(state.prob, PRIOR)
        self.assertEqual(state.version, 1)
        live, _ = decide(state, store, GRID, pending, APPROVE, "reviewer", at=TIME)
        self.assertEqual(live.version, 2)
        self.assertEqual([entry["kind"] for entry in store.entries()], ["review", "map"])
        np.testing.assert_array_equal(replay(PRIOR, GRID, store.entries()).prob, live.prob)

    def test_fsync_and_replace_failure_leave_saved_file_byte_identical(self):
        for operation in ("os.fsync", "os.replace"):
            with self.subTest(operation=operation), TemporaryDirectory() as directory:
                path = Path(directory) / "history.jsonl"
                store, state = JsonlHistory(path), new_state(PRIOR)
                store.append("report", {"raw": "existing"}, TIME)
                before = path.read_bytes()
                with patch("app.radio.history." + operation, side_effect=OSError("save failed")):
                    with self.assertRaises(OSError):
                        decide(state, store, GRID, event(), APPROVE, "reviewer", at=TIME)
                self.assertEqual(path.read_bytes(), before)
                self.assertEqual([e["kind"] for e in store.entries()], ["report"])
                self.assertEqual(list(path.parent.glob(".history.jsonl.*.tmp")), [])
                reopened = JsonlHistory(path)
                live, _ = decide(state, reopened, GRID, event(), APPROVE, "reviewer", at=TIME)
                rebuilt = replay(PRIOR, GRID, JsonlHistory(path).entries())
                np.testing.assert_array_equal(rebuilt.prob, live.prob)
                self.assertEqual(rebuilt.log, live.log)
                self.assertEqual(rebuilt.applied_ids, live.applied_ids)
                with self.assertRaises(ReviewError):
                    decide(live, JsonlHistory(path), GRID, event(), APPROVE, "reviewer", at=TIME)

    def test_error_in_second_batch_payload_publishes_neither_entry(self):
        with TemporaryDirectory() as directory:
            store = JsonlHistory(Path(directory) / "h.jsonl")
            with self.assertRaises(TypeError):
                store.append_many([("review", {"value": 1}, TIME), ("map", {"value": object()}, TIME)])
            self.assertEqual(store.entries(), [])
            self.assertFalse(store.path.exists())

    def test_history_reads_and_append_results_cannot_mutate_stored_hash_chain(self):
        store = MemoryHistory()
        appended = store.append("report", {"nested": [1]}, TIME)
        appended["payload"]["nested"].append(2)
        snapshot = store.entries()
        snapshot[0]["payload"]["nested"].append(3)
        self.assertEqual(store.entries()[0]["payload"], {"nested": [1]})
        self.assertEqual(store.verify(), [])

    def test_independently_opened_file_stores_reload_before_append(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "h.jsonl"
            first, second = JsonlHistory(path), JsonlHistory(path)
            first.append("report", {"value": 1}, TIME)
            second.append("report", {"value": 2}, TIME)
            self.assertEqual([e["payload"]["value"] for e in first.entries()], [1, 2])
            self.assertEqual(JsonlHistory(path).verify(), [])

    def test_file_lock_rejects_another_process_and_releases_after_exit(self):
        script = """
import sys
from app.radio.history import JsonlHistory, HistoryError
try:
    JsonlHistory(sys.argv[1]).append("report", {"source": "other"}, "2026-12-04")
    print("saved")
except HistoryError:
    print("busy")
"""
        with TemporaryDirectory() as directory:
            store = JsonlHistory(Path(directory) / "h.jsonl")
            def other_process():
                return subprocess.run([sys.executable, "-B", "-c", script, str(store.path)],
                                      capture_output=True, text=True, check=True, timeout=10).stdout.strip()
            with store.transaction():
                self.assertEqual(other_process(), "busy")
            self.assertEqual(other_process(), "saved")
            self.assertEqual(len(store.entries()), 1)

    def test_simultaneous_decisions_on_one_event_commit_once(self):
        store, initial, barrier = MemoryHistory(), new_state(PRIOR), Barrier(2)
        def approve(_):
            barrier.wait(timeout=5)
            try:
                decide(initial, store, GRID, event(), APPROVE, "reviewer", at=TIME)
                return "saved"
            except ReviewError:
                return "duplicate"
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(approve, [1, 2]))
        self.assertCountEqual(results, ["saved", "duplicate"])
        self.assertEqual(len(store.entries()), 2)
        self.assertEqual(replay(PRIOR, GRID, store.entries()).applied_ids, {"e1"})

    def test_stale_map_is_rejected_even_after_a_rejected_event(self):
        for action in (APPROVE, REJECT):
            with self.subTest(action=action):
                store, initial = MemoryHistory(), new_state(PRIOR)
                decide(initial, store, GRID, event("first"), action, "reviewer", at=TIME)
                with self.assertRaisesRegex(HistoryError, "복원"):
                    decide(initial, store, GRID, event("second"), APPROVE, "reviewer", at=TIME)
                self.assertEqual(len(store.entries()), 2)
                current = replay(PRIOR, GRID, store.entries())
                live, _ = decide(current, store, GRID, event("second"), APPROVE, "reviewer", at=TIME)
                np.testing.assert_array_equal(replay(PRIOR, GRID, store.entries()).prob, live.prob)

    def test_legacy_pair_replays_but_orphan_review_and_wrong_map_version_are_refused(self):
        store, initial = MemoryHistory(), new_state(PRIOR)
        live, _ = decide(initial, store, GRID, event(), APPROVE, "reviewer", at=TIME)
        snapshot = json.loads(json.dumps(store.entries()))
        np.testing.assert_array_equal(replay(PRIOR, GRID, snapshot).prob, live.prob)
        orphan = MemoryHistory(snapshot[:1])
        with self.assertRaises(HistoryError):
            replay(PRIOR, GRID, orphan.entries())
        with self.assertRaises(HistoryError):
            decide(initial, orphan, GRID, event("second"), APPROVE, "reviewer", at=TIME)
        wrong = MemoryHistory()
        wrong.append("review", snapshot[0]["payload"], TIME)
        wrong.append("map", {**snapshot[1]["payload"], "version": 99}, TIME)
        with self.assertRaisesRegex(HistoryError, "복원"):
            replay(PRIOR, GRID, wrong.entries())

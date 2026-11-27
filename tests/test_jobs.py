# -*- coding: utf-8 -*-
from __future__ import annotations

import os
import tempfile
import threading
import time
import unittest

from core.jobs import Job, JobManager, _normalize_item
from core.pipeline import ItemOutcome
from tests.support import TemporaryWorkspace, wait_until


class FakeProcessor:
    def __init__(self, delay=0.05, fail_titles=("FAIL",), honor_cancel=True):
        self.delay = delay
        self.fail_titles = set(fail_titles)
        self.honor_cancel = honor_cancel
        self.started = []
        self.finished = []

    def process(self, item, ctx):
        self.started.append(item["title"])
        end = time.monotonic() + self.delay
        while time.monotonic() < end:
            if self.honor_cancel and ctx.cancelled():
                return ItemOutcome("cancelled", error={"code": "CANCELLED", "message": "cancelado"})
            time.sleep(0.005)
        if item["title"] in self.fail_titles:
            return ItemOutcome("failed", error={"code": "SIM", "message": "fallo simulado"})
        path = os.path.join(ctx.config["output"]["directory"], f"{item['item_id']}.txt")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("ok")
        output = {"kind": "audio", "path": path, "size": 2, "validated": True}
        ctx.output(output)
        self.finished.append(item["title"])
        return ItemOutcome("completed", outputs=[output])


class TestJobs(TemporaryWorkspace):
    def setUp(self):
        super().setUp()
        self.processor = FakeProcessor()
        self.manager = JobManager(processor_factory=lambda: self.processor)
        self.addCleanup(self.manager.shutdown)
        self.config = {
            "mode": "audio",
            "audio": {"format": "mp3", "quality": "320k"},
            "video": {},
            "output": {"directory": self.tmp},
            "duplicates": {"policy": "skip"},
        }

    def _items(self, titles):
        return [
            {
                "id": f"abcdefghij{index}", "video_id": f"abcdefghij{index}",
                "title": title, "url": f"https://www.youtube.com/watch?v=abcdefghij{index}",
                "available": True, "duration": 10,
            }
            for index, title in enumerate(titles)
        ]

    def _wait(self, job_id):
        snapshot = wait_until(
            lambda: (self.manager.snapshot(job_id) or {}).get("status") in
                    ("completed", "completed_with_errors", "cancelled", "failed"),
            timeout=15,
        )
        self.assertTrue(snapshot, "el trabajo no terminó")
        return self.manager.snapshot(job_id)

    def test_completion_and_errors_and_logs(self):
        job = self.manager.create_job(self._items(["OK1", "FAIL", "OK2"]), self.config)
        snapshot = self._wait(job.id)
        self.assertEqual(snapshot["status"], "completed_with_errors")
        self.assertEqual(snapshot["counts"]["completed"], 2)
        self.assertEqual(snapshot["counts"]["failed"], 1)
        self.assertEqual(snapshot["counts"]["processed"], 3)
        self.assertEqual(snapshot["progress"]["percent"], 100.0)
        self.assertEqual([item["status"] for item in snapshot["items"]], ["completed", "failed", "completed"])
        self.assertTrue(snapshot["logs"]["entries"])
        cursor = snapshot["logs"]["next_cursor"]
        later = self.manager.snapshot(job.id, cursor=cursor)
        self.assertEqual(later["logs"]["entries"], [])

    def test_serial_execution(self):
        job = self.manager.create_job(self._items(["A", "B", "C"]), self.config)
        self._wait(job.id)
        self.assertEqual(self.processor.started, ["A", "B", "C"])

    def test_cancel_running(self):
        slow = FakeProcessor(delay=3)
        manager = JobManager(processor_factory=lambda: slow)
        self.addCleanup(manager.shutdown)
        job = manager.create_job(self._items(["A", "B"]), self.config)
        self.assertTrue(wait_until(lambda: slow.started, timeout=5))
        self.assertTrue(manager.cancel(job.id))
        snapshot = wait_until(
            lambda: (manager.snapshot(job.id) or {}).get("status") == "cancelled",
            timeout=10,
        )
        self.assertTrue(snapshot)
        final = manager.snapshot(job.id)
        self.assertEqual({item["status"] for item in final["items"]}, {"cancelled"})
        self.assertEqual(final["counts"]["cancelled"], 2)

    def test_cancel_queued(self):
        slow = FakeProcessor(delay=1)
        manager = JobManager(processor_factory=lambda: slow)
        self.addCleanup(manager.shutdown)
        first = manager.create_job(self._items(["A"]), self.config)
        second = manager.create_job(self._items(["B"]), self.config)
        manager.cancel(second.id)
        final = wait_until(
            lambda: (manager.snapshot(second.id) or {}).get("status") == "cancelled",
            timeout=5,
        )
        self.assertTrue(final)
        self.assertEqual(manager.snapshot(second.id)["items"][0]["status"], "cancelled")
        first_done = wait_until(
            lambda: (manager.snapshot(first.id) or {}).get("status")
                    in ("completed", "completed_with_errors"),
            timeout=10,
        )
        self.assertTrue(first_done)

    def test_retry_only_failed(self):
        job = self.manager.create_job(self._items(["FAIL", "OK"]), self.config)
        snapshot = self._wait(job.id)
        self.assertEqual(snapshot["counts"]["failed"], 1)
        retry = self.manager.retry(job.id)
        self.assertEqual(retry.retry_of, job.id)
        retry_snapshot = self._wait(retry.id)
        self.assertEqual(retry_snapshot["counts"]["total"], 1)
        self.assertEqual(retry_snapshot["items"][0]["title"], "FAIL")

    def test_retry_not_available_when_not_failed(self):
        job = self.manager.create_job(self._items(["OK"]), self.config)
        self._wait(job.id)
        with self.assertRaises(ValueError):
            self.manager.retry(job.id)

    def test_empty_job_rejected(self):
        with self.assertRaises(ValueError):
            self.manager.create_job([], self.config)

    def test_progress_is_monotonic_and_clears_stale_speed(self):
        item = _normalize_item({
            "id": "abcdefghijk", "title": "A",
            "url": "https://www.youtube.com/watch?v=abcdefghijk",
        })
        job = Job(id="job", config=self.config, items=[item])
        item_id = item["item_id"]
        job.update_progress(item_id, stage="download", percent=30.0, speed=1200.0)
        job.update_progress(item_id, stage="convert", percent=50.0)
        progress = job.item(item_id)["progress"]
        self.assertIsNone(progress["speed"])
        job.update_progress(item_id, stage="convert", percent=20.0)
        self.assertEqual(job.item(item_id)["progress"]["percent"], 50.0)
        job.update_progress(item_id, stage="validate", percent=92.0)
        self.assertEqual(job.item(item_id)["progress"]["percent"], 92.0)

    def test_list_and_active(self):
        job = self.manager.create_job(self._items(["A"]), self.config)
        listing = self.manager.list_jobs(limit=5)
        self.assertEqual(listing[0]["job_id"], job.id)
        self._wait(job.id)
        self.assertFalse(any(item["job_id"] == job.id for item in [self.manager.active_job()] if item))

    def test_client_key_survives_snapshot_and_retry(self):
        items = self._items(["FAIL", "OK"])
        items[0]["client_key"] = "abcdefghij0:7"
        job = self.manager.create_job(items, self.config)
        final = self._wait(job.id)
        self.assertEqual(final["items"][0]["client_key"], "abcdefghij0:7")
        retry = self.manager.retry(job.id)
        retry_final = self._wait(retry.id)
        self.assertEqual(retry_final["items"][0]["client_key"], "abcdefghij0:7")

    def test_stage_timings_are_aggregated_and_not_exposed_as_private_fields(self):
        item = _normalize_item({
            "id": "abcdefghijk", "title": "A",
            "url": "https://www.youtube.com/watch?v=abcdefghijk",
        })
        job = Job(id="job", config=self.config, items=[item])
        item_id = item["item_id"]
        job.update_item(item_id, status="downloading")
        time.sleep(0.02)
        job.update_item(item_id, status="converting")
        time.sleep(0.01)
        job.update_item(item_id, status="completed")
        snapshot = job.snapshot(include_logs=False)
        timings = snapshot["summary"]["timings"]
        self.assertGreater(timings.get("downloading", 0), 0)
        self.assertGreater(timings.get("converting", 0), 0)
        self.assertNotIn("_status_since", snapshot["items"][0])
        self.assertGreater(snapshot["items"][0]["timings"]["downloading"], 0)


if __name__ == "__main__":
    unittest.main()

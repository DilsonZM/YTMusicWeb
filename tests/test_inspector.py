# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import threading
import time
import unittest

from core.inspector import (
    InspectionCancelled,
    InspectionError,
    InspectionManager,
    Inspector,
    UrlInfo,
    parse_payload,
    validate_youtube_url,
)
from core.process_runner import ProcessOutcome


class TestURLValidation(unittest.TestCase):
    def test_video_playlist_and_channel(self):
        video = validate_youtube_url("https://www.youtube.com/watch?v=aqz-KE-bpKQ")
        self.assertEqual(video.kind, "video")
        self.assertEqual(video.video_id, "aqz-KE-bpKQ")
        playlist = validate_youtube_url("https://music.youtube.com/playlist?list=PL123456789")
        self.assertEqual(playlist.kind, "playlist")
        channel = validate_youtube_url("https://www.youtube.com/@Blender")
        self.assertEqual(channel.kind, "channel")
        channel2 = validate_youtube_url("https://www.youtube.com/channel/UC1234567890/featured")
        self.assertEqual(channel2.kind, "channel")
        short = validate_youtube_url("https://youtu.be/aqz-KE-bpKQ")
        self.assertEqual(short.kind, "video")
        watch_list = validate_youtube_url(
            "https://www.youtube.com/watch?v=aqz-KE-bpKQ&list=PL123456789"
        )
        self.assertEqual(watch_list.kind, "playlist")

    def test_rejections(self):
        bad = [
            "https://vimeo.com/123", "javascript:alert(1)", "file:///etc/passwd",
            "https://www.youtube.com.evil.com/watch?v=abcdef",
            "https://user:pass@youtube.com/watch?v=abcdef",
            "https://www.youtube.com:8443/watch?v=abcdefghijk",
            "https://www.youtube.com/watch?v=bad id",
            "https://www.youtube.com/redirect?q=https://evil.com",
            "",
        ]
        for url in bad:
            with self.assertRaises(InspectionError, msg=url):
                validate_youtube_url(url)

    def test_canonicalization(self):
        info = validate_youtube_url("https://m.youtube.com/watch?v=aqz-KE-bpKQ&feature=share")
        self.assertEqual(info.canonical_url, "https://www.youtube.com/watch?v=aqz-KE-bpKQ")


class TestPayloadParsing(unittest.TestCase):
    def test_single_video(self):
        payload = {
            "id": "aqz-KE-bpKQ",
            "title": "Big Buck Bunny",
            "uploader": "Blender",
            "duration": 635,
            "thumbnails": [{"url": "https://i.ytimg.com/vi/a/b.jpg", "width": 320}],
        }
        result = parse_payload(payload, source_url="https://youtu.be/aqz-KE-bpKQ", max_entries=10)
        self.assertEqual(len(result["entries"]), 1)
        self.assertEqual(result["playlist"]["title"], "Big Buck Bunny")
        self.assertEqual(result["entries"][0]["duration"], 635.0)
        self.assertEqual(result["entries"][0]["artist"], "Blender")

    def test_playlist_with_unavailable_and_unknown_duration(self):
        payload = {
            "id": "PL123",
            "title": "Lista",
            "playlist_count": 4,
            "entries": [
                {"id": "abcdefghijk", "title": "A", "duration": 10, "uploader": "U1"},
                {"id": "abcdefghijz", "title": "[Private video]", "id": None},
                {"title": "[Deleted video]"},
                {"id": "abcdefghijy", "title": "B", "duration": None},
            ],
        }
        result = parse_payload(payload, source_url="https://www.youtube.com/playlist?list=PL123", max_entries=10)
        self.assertEqual(result["playlist"]["count"], 4)
        self.assertEqual(result["entries"][1]["available"], False)
        self.assertEqual(result["entries"][2]["available"], False)
        self.assertIsNone(result["entries"][3]["duration"])
        self.assertEqual(result["playlist"]["known_duration"], 10.0)
        self.assertIn("2 entrada(s)", result["warnings"][0])

    def test_truncation(self):
        payload = {"title": "L", "entries": [{"id": f"abcdefghij{i}", "title": str(i)} for i in range(5)]}
        result = parse_payload(payload, source_url="x", max_entries=2)
        self.assertEqual(len(result["entries"]), 2)
        self.assertTrue(result["playlist"]["truncated"])

    def test_empty(self):
        result = parse_payload({"title": "Vacía", "entries": []}, source_url="x", max_entries=10)
        self.assertEqual(result["entries"], [])
        self.assertTrue(result["warnings"])


class FakeRunner:
    def __init__(self, stdout="", returncode=0, cancelled=False, timed_out=False):
        self.stdout = stdout
        self.returncode = returncode
        self.cancelled = cancelled
        self.timed_out = timed_out

    def __call__(self, cmd, **kwargs):
        return ProcessOutcome(
            args=list(cmd), returncode=self.returncode, cancelled=self.cancelled,
            timed_out=self.timed_out, stdout=self.stdout, captured_truncated=False,
            stderr_tail=[] if self.returncode == 0 else ["ERROR: Video unavailable"],
        )


class TestInspector(unittest.TestCase):
    def test_success_command_and_parse(self):
        payload = {"id": "aqz-KE-bpKQ", "title": "Video", "duration": 1}
        seen = {}

        def runner(cmd, **kwargs):
            seen["cmd"] = cmd
            return ProcessOutcome(args=cmd, returncode=0, stdout=json.dumps(payload), stderr_tail=[])

        inspector = Inspector(executable="/usr/bin/yt-dlp", runner=runner)
        result = inspector.analyze("https://youtu.be/aqz-KE-bpKQ")
        self.assertEqual(result["entries"][0]["id"], "aqz-KE-bpKQ")
        self.assertIn("--ignore-config", seen["cmd"])
        self.assertIn("--flat-playlist", seen["cmd"])
        self.assertIn("--playlist-end", seen["cmd"])

    def test_cancelled(self):
        inspector = Inspector(executable="yt-dlp", runner=FakeRunner(cancelled=True))
        with self.assertRaises(InspectionCancelled):
            inspector.analyze("https://youtu.be/aqz-KE-bpKQ")

    def test_timeout(self):
        inspector = Inspector(executable="yt-dlp", runner=FakeRunner(timed_out=True))
        with self.assertRaises(InspectionError) as ctx:
            inspector.analyze("https://youtu.be/aqz-KE-bpKQ")
        self.assertEqual(ctx.exception.code, "INSPECTION_TIMEOUT")

    def test_failure_message(self):
        inspector = Inspector(executable="yt-dlp", runner=FakeRunner(returncode=1))
        with self.assertRaises(InspectionError) as ctx:
            inspector.analyze("https://youtu.be/aqz-KE-bpKQ")
        self.assertEqual(ctx.exception.code, "INSPECTION_FAILED")


class FakeInspector:
    def __init__(self, delay=0.0):
        self.delay = delay
        self.cancelled = False

    def analyze(self, url, *, max_entries=500, timeout=120, cancel_event=None):
        end = time.monotonic() + self.delay
        while time.monotonic() < end:
            if cancel_event and cancel_event.is_set():
                raise InspectionCancelled()
            time.sleep(0.01)
        return {
            "source_url": url,
            "playlist": {"title": "Fake", "count": 1},
            "entries": [{"id": "abcdefghijk", "title": "A", "available": True}],
            "warnings": [],
        }


class TestInspectionManager(unittest.TestCase):
    def test_async_and_wait(self):
        manager = InspectionManager(FakeInspector(0.05))
        self.addCleanup(manager.shutdown)
        start = manager.start("https://youtu.be/aqz-KE-bpKQ")
        self.assertEqual(start["status"], "running")
        done = manager.wait(start["inspection_id"], timeout=5)
        self.assertEqual(done["status"], "completed")
        self.assertEqual(done["result"]["entries"][0]["title"], "A")

    def test_cancel(self):
        manager = InspectionManager(FakeInspector(3))
        self.addCleanup(manager.shutdown)
        start = manager.start("https://youtu.be/aqz-KE-bpKQ")
        time.sleep(0.05)
        manager.cancel(start["inspection_id"])
        done = manager.wait(start["inspection_id"], timeout=5)
        self.assertEqual(done["status"], "cancelled")

    def test_invalid_url_fails_fast(self):
        manager = InspectionManager(FakeInspector())
        self.addCleanup(manager.shutdown)
        with self.assertRaises(InspectionError):
            manager.start("https://example.com/x")

    def test_unknown_id(self):
        manager = InspectionManager(FakeInspector())
        self.addCleanup(manager.shutdown)
        self.assertIsNone(manager.get("nope"))
        self.assertIsNone(manager.cancel("nope"))


if __name__ == "__main__":
    unittest.main()

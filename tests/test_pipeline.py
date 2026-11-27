# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import os
import shutil
import threading
import time
import unittest

from core.archive import ArchiveStore
from core.downloader import DownloadCancelled, DownloadError, DownloadResult
from core.pipeline import MediaProcessor, PipelineContext
from tests.support import MediaFixture, TemporaryWorkspace, have_ffmpeg, wait_until


class FakeDownloader:
    def __init__(self, fixture, fail=False, cancel=False):
        self.fixture = fixture
        self.fail = fail
        self.cancel = cancel
        self.calls = 0

    def download(self, url, workdir, **kwargs):
        self.calls += 1
        if self.cancel:
            raise DownloadCancelled()
        if self.fail:
            raise DownloadError("fallo simulado", code="SIMULATED", detail="detalle")
        source = os.path.join(workdir, "source.mp4")
        shutil.copyfile(self.fixture.source, source)
        thumbnail = os.path.join(workdir, "source.jpg")
        shutil.copyfile(self.fixture.cover, thumbnail)
        info = self.fixture.info_json()
        info_path = os.path.join(workdir, "source.info.json")
        with open(info_path, "w", encoding="utf-8") as handle:
            json.dump(info, handle)
        return DownloadResult(source, info_path, info, thumbnail, 2.0)


@unittest.skipUnless(have_ffmpeg(), "FFmpeg no disponible")
class TestPipeline(TemporaryWorkspace):
    def setUp(self):
        super().setUp()
        self.fixture = MediaFixture(self.tmp, duration=2)
        self.media_dir = os.path.join(self.tmp, "media")
        os.makedirs(self.media_dir)
        self.archive = ArchiveStore(os.path.join(self.tmp, "archive.json"))
        self.logs = []

    def _context(self, config, cancel_event=None):
        return PipelineContext(
            job_id="job-test", item_id="item-test", config=config,
            cancel_event=cancel_event or threading.Event(),
            on_status=lambda status, extra: self.logs.append(("status", status)),
            on_progress=lambda progress: self.logs.append(("progress", progress)),
            on_output=lambda output: self.logs.append(("output", output)),
            on_log=lambda level, message: self.logs.append((level, message)),
        )

    def _config(self, **overrides):
        config = {
            "mode": "audio",
            "audio": {"format": "mp3", "quality": "320k", "sample_rate": 44100,
                      "channels": 2, "cover": True, "enrich": False},
            "video": {"container": "avi", "max_height": 720, "max_fps": 30, "quality": 4,
                      "audio_bitrate": "192k", "keep_original": False, "also_mp3": False,
                      "allow_transcode": False},
            "output": {"directory": self.media_dir, "organization": "flat", "ascii_names": False},
            "duplicates": {"policy": "skip"},
            "playlist_title": "Mi lista",
            "confirm_replace": False,
        }
        for key, value in overrides.items():
            if isinstance(value, dict) and isinstance(config.get(key), dict):
                config[key].update(value)
            else:
                config[key] = value
        return config

    def _item(self):
        return {
            "id": "abcdefghijk", "video_id": "abcdefghijk", "title": "Artist - Song",
            "artist": "Artist", "channel": "Artist",
            "url": "https://www.youtube.com/watch?v=abcdefghijk",
            "duration": 2, "thumbnail": None, "available": True,
        }

    def test_audio_completed_and_duplicate_skip(self):
        downloader = FakeDownloader(self.fixture)
        processor = MediaProcessor(downloader=downloader, archive=self.archive)
        outcome = processor.process(self._item(), self._context(self._config()))
        self.assertEqual(outcome.status, "completed", outcome.error)
        self.assertEqual(len(outcome.outputs), 1)
        self.assertTrue(os.path.isfile(outcome.outputs[0]["path"]))
        self.assertTrue(outcome.outputs[0]["validated"])
        self.assertIn("cover_embedded", outcome.outputs[0])
        # Segunda ejecución: el historial la omite sin descargar.
        outcome2 = processor.process(self._item(), self._context(self._config()))
        self.assertEqual(outcome2.status, "skipped")
        self.assertEqual(downloader.calls, 1)

    def test_video_avi_mp3_and_original(self):
        config = self._config(
            mode="video",
            video={"container": "avi", "also_mp3": True, "keep_original": True},
        )
        outcome = MediaProcessor(downloader=FakeDownloader(self.fixture),
                                 archive=self.archive).process(self._item(), self._context(config))
        self.assertEqual(outcome.status, "completed", outcome.error)
        kinds = {output["kind"] for output in outcome.outputs}
        self.assertIn("avi", kinds)
        self.assertIn("mp3", kinds)
        # El original solo se publica si la fuente es H.264/AAC; en caso
        # contrario se informa y se omite, sin inventar una salida.
        self.assertTrue(kinds.issubset({"avi", "mp3", "original"}))
        percents = [
            float(progress["percent"])
            for kind, progress in self.logs
            if kind == "progress" and progress.get("percent") is not None
        ]
        self.assertEqual(percents, sorted(percents), "el progreso de varias salidas no debe retroceder")

    def test_naming_organization(self):
        config = self._config(output={"organization": "artist"})
        processor = MediaProcessor(downloader=FakeDownloader(self.fixture), archive=self.archive)
        outcome = processor.process(self._item(), self._context(config))
        self.assertEqual(outcome.status, "completed", outcome.error)
        self.assertEqual(os.path.basename(os.path.dirname(outcome.outputs[0]["path"])), "Artist")

    def test_cancel(self):
        downloader = FakeDownloader(self.fixture, cancel=True)
        processor = MediaProcessor(downloader=downloader, archive=self.archive)
        outcome = processor.process(self._item(), self._context(self._config()))
        self.assertEqual(outcome.status, "cancelled")
        if outcome.workdir:
            self.assertFalse(os.path.exists(outcome.workdir))

    def test_failure_retains_workspace(self):
        downloader = FakeDownloader(self.fixture, fail=True)
        processor = MediaProcessor(downloader=downloader, archive=self.archive)
        outcome = processor.process(self._item(), self._context(self._config()))
        self.assertEqual(outcome.status, "failed")
        self.assertEqual(outcome.error["code"], "SIMULATED")
        self.assertTrue(outcome.workdir)

    def test_replace_requires_confirmation(self):
        config = self._config(duplicates={"policy": "replace"}, confirm_replace=False)
        processor = MediaProcessor(downloader=FakeDownloader(self.fixture), archive=self.archive)
        outcome = processor.process(self._item(), self._context(config))
        self.assertEqual(outcome.status, "failed")
        self.assertEqual(outcome.error["code"], "REPLACE_NOT_CONFIRMED")


if __name__ == "__main__":
    unittest.main()

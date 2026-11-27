# -*- coding: utf-8 -*-
"""Prueba real opcional contra YouTube.

Se ejecuta solo con:
    YTMWEB_REAL_TESTS=1 python3 -m unittest -v tests.test_real_network

Usa Big Buck Bunny (Blender Foundation, CC BY 3.0), un contenido autorizado
para pruebas técnicas. Descarga audio de unos 25 MB y no forma parte de la
suite normal para no depender de la red ni descargar contenido sin intención.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import threading
import unittest

from core.archive import ArchiveStore
from core.inspector import Inspector
from core.pipeline import MediaProcessor, PipelineContext

REAL = os.environ.get("YTMWEB_REAL_TESTS") == "1"
URL = "https://www.youtube.com/watch?v=aqz-KE-bpKQ"


@unittest.skipUnless(REAL, "define YTMWEB_REAL_TESTS=1 para pruebas reales de red")
class TestRealNetwork(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ytmw-real-test-")
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def test_inspect_real_video(self):
        inspector = Inspector()
        result = inspector.analyze(URL, max_entries=5, timeout=120)
        self.assertEqual(result["entries"][0]["video_id"], "aqz-KE-bpKQ")
        self.assertGreater(result["entries"][0]["duration"], 0)

    def test_real_audio_pipeline(self):
        output_dir = os.path.join(self.tmp, "media")
        os.makedirs(output_dir)
        archive = ArchiveStore(os.path.join(self.tmp, "archive.json"))
        processor = MediaProcessor(archive=archive)
        statuses = []
        outputs = []
        errors = []
        logs = []
        context = PipelineContext(
            job_id="real-test",
            item_id="real-item",
            config={
                "mode": "audio",
                "profile": "car_audio",
                "audio": {
                    "format": "mp3", "quality": "320k", "sample_rate": 44100,
                    "channels": 2, "cover": True, "enrich": False,
                },
                "video": {
                    "container": "avi", "max_height": 720, "max_fps": 30, "quality": 4,
                    "audio_bitrate": "192k", "keep_original": False, "also_mp3": False,
                    "allow_transcode": False,
                },
                "output": {"directory": output_dir, "organization": "flat", "ascii_names": False},
                "duplicates": {"policy": "skip"},
                "playlist_title": "Prueba real",
                "confirm_replace": False,
            },
            cancel_event=threading.Event(),
            on_status=lambda status, extra: statuses.append(status),
            on_progress=lambda progress: None,
            on_output=outputs.append,
            on_log=lambda level, message: logs.append((level, message)),
        )
        item = {
            "id": "aqz-KE-bpKQ", "video_id": "aqz-KE-bpKQ",
            "title": "Big Buck Bunny 60fps 4K - Official Blender Foundation Short Film",
            "artist": "Blender", "channel": "Blender", "url": URL, "duration": 635,
            "thumbnail": None, "available": True,
        }
        outcome = processor.process(item, context)
        if outcome.status == "failed":
            errors.append(outcome.error)
        self.assertEqual(outcome.status, "completed", errors)
        self.assertEqual(len(outcome.outputs), 1)
        path = outcome.outputs[0]["path"]
        self.assertTrue(path.endswith(".mp3"))
        self.assertGreater(os.path.getsize(path), 1_000_000)
        self.assertEqual(outcome.outputs[0]["validation"]["ok"], True)
        self.assertTrue(outcome.outputs[0]["validation"]["details"]["id3"]["id3v1"])


if __name__ == "__main__":
    unittest.main()

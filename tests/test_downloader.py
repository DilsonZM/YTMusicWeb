# -*- coding: utf-8 -*-
from __future__ import annotations

import os
import tempfile
import threading
import unittest

from core.downloader import (
    DownloadCancelled,
    DownloadError,
    Downloader,
    build_command,
    format_selector,
    parse_progress_line,
)


class TestDownloaderCommands(unittest.TestCase):
    def test_format_selector_audio_and_video(self):
        self.assertEqual(format_selector("audio", {}), "bestaudio/best")
        avi = format_selector("video", {"container": "avi", "max_height": 720, "max_fps": 30})
        self.assertIn("height<=720", avi)
        self.assertIn("fps<=30", avi)
        mp4 = format_selector("video", {"container": "mp4", "max_height": 480, "max_fps": "auto"})
        self.assertIn("avc1", mp4)
        self.assertIn("height<=480", mp4)

    def test_build_command_is_safe_and_structured(self):
        cmd = build_command(
            "https://www.youtube.com/watch?v=abcdefghijk",
            "/tmp/work",
            mode="audio",
            video={},
            want_thumbnail=True,
        )
        self.assertIsInstance(cmd, list)
        self.assertIn("--ignore-config", cmd)
        self.assertIn("--no-playlist", cmd)
        self.assertIn("--progress-template", cmd)
        self.assertIn("--print", cmd)
        self.assertIn("--write-thumbnail", cmd)
        self.assertNotIn("shell", " ".join(cmd).lower())
        self.assertEqual(cmd[-1], "https://www.youtube.com/watch?v=abcdefghijk")

    def test_progress_parser(self):
        progress = parse_progress_line(
            "__YTMWEB_PROGRESS__\tdownloading\t500\t1000\tNA\t250000\t2"
        )
        self.assertIsNotNone(progress)
        self.assertEqual(progress.percent, 50.0)
        self.assertEqual(progress.speed, 250000)
        self.assertEqual(progress.eta, 2)
        self.assertIsNone(parse_progress_line("texto normal"))
        self.assertIsNone(parse_progress_line("__YTMWEB_PROGRESS__\tbad"))

    def test_progress_estimate_and_finished(self):
        progress = parse_progress_line(
            "__YTMWEB_PROGRESS__\tdownloading\t200\tNA\t400\tNA\tNA"
        )
        self.assertEqual(progress.percent, 50.0)
        finished = parse_progress_line("__YTMWEB_PROGRESS__\tfinished\tNA\tNA\tNA\tNA\tNA")
        self.assertEqual(finished.percent, 100.0)


class TestDownloaderProcess(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.work = os.path.join(self.tmp.name, "work")
        os.makedirs(self.work)
        self.script = os.path.join(self.tmp.name, "fake-ytdlp.py")
        with open(self.script, "w", encoding="utf-8") as handle:
            handle.write(
                "#!/usr/bin/env python3\n"
                "import os, sys, json\n"
                "args=sys.argv\n"
                "out=args[args.index('-o')+1]\n"
                "path=out.replace('%(ext)s','mp3')\n"
                "with open(path,'wb') as f: f.write(b'x'*4096)\n"
                "base=path[:-4]\n"
                "with open(base+'.info.json','w') as f: json.dump({'id':'abcdefghijk','title':'T','duration':12},f)\n"
                "print('__YTMWEB_PROGRESS__\\tdownloading\\t100\\t100\\tNA\\t1000\\t0')\n"
                "print('__YTMWEB_FILE__\\t'+path)\n"
            )
        os.chmod(self.script, 0o755)

    def test_fake_download_success(self):
        downloader = Downloader(self.script)
        progress = []
        result = downloader.download(
            "https://www.youtube.com/watch?v=abcdefghijk",
            self.work,
            mode="audio",
            video={},
            want_thumbnail=False,
            on_progress=progress.append,
        )
        self.assertTrue(os.path.isfile(result.source_path))
        self.assertEqual(result.info["title"], "T")
        self.assertEqual(result.duration, 12.0)
        self.assertTrue(progress)

    def test_fake_download_failure(self):
        script = os.path.join(self.tmp.name, "fail.py")
        with open(script, "w", encoding="utf-8") as handle:
            handle.write("#!/usr/bin/env python3\nimport sys\nsys.stderr.write('ERROR: Video unavailable\\n')\nsys.exit(1)\n")
        os.chmod(script, 0o755)
        downloader = Downloader(script)
        with self.assertRaises(DownloadError) as ctx:
            downloader.download(
                "https://www.youtube.com/watch?v=abcdefghijk", self.work,
                mode="audio", video={}, want_thumbnail=False,
            )
        self.assertEqual(ctx.exception.code, "UNAVAILABLE")
        self.assertFalse(ctx.exception.retriable)

    def test_cancel_before_start(self):
        event = threading.Event()
        event.set()
        with self.assertRaises(DownloadCancelled):
            Downloader(self.script).download(
                "https://www.youtube.com/watch?v=abcdefghijk", self.work,
                mode="audio", video={}, want_thumbnail=False, cancel_event=event,
            )


if __name__ == "__main__":
    unittest.main()

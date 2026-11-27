# -*- coding: utf-8 -*-
"""Soporte compartido para las pruebas (sin dependencias externas)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")


def have_ffmpeg() -> bool:
    return bool(FFMPEG and FFPROBE)


def wait_until(predicate, timeout: float = 12.0, interval: float = 0.05):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    return predicate()


class MediaFixture:
    """Genera un MP4 H.264/AAC y una carátula JPEG temporales."""

    def __init__(self, root: str, duration: int = 2):
        self.root = root
        if not have_ffmpeg():
            raise unittest.SkipTest("FFmpeg/FFprobe no están disponibles")
        self.source = os.path.join(root, "source.mp4")
        self.cover = os.path.join(root, "cover.jpg")
        vcodec = "libopenh264" if _encoder_available("libopenh264") else "mpeg4"
        video_args = ["-c:v", vcodec]
        if vcodec == "libopenh264":
            video_args += ["-b:v", "500k"]
        proc = subprocess.run(
            [
                FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}",
                "-f", "lavfi", "-i", f"color=c=0x3355aa:s=640x360:d={duration}:r=25",
                "-vf", "format=yuv420p", *video_args, "-c:a", "aac", "-shortest", self.source,
            ],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise unittest.SkipTest(f"No se pudo generar el MP4 de prueba: {proc.stderr[-500:]}")
        proc = subprocess.run(
            [
                FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", "color=c=0xff8844:s=300x200:d=1",
                "-frames:v", "1", self.cover,
            ],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise unittest.SkipTest("No se pudo generar la carátula de prueba")

    def info_json(self) -> dict:
        return {
            "id": "abcdefghijk",
            "title": "Artist - Song (Official Video)",
            "uploader": "Artist - Topic",
            "duration": 2,
            "webpage_url": "https://www.youtube.com/watch?v=abcdefghijk",
        }


_encoder_cache = None


def _encoder_available(name: str) -> bool:
    global _encoder_cache
    if _encoder_cache is None:
        _encoder_cache = set()
        proc = subprocess.run(
            [FFMPEG, "-hide_banner", "-encoders"], capture_output=True, text=True
        )
        for line in proc.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0].startswith("V"):
                _encoder_cache.add(parts[1])
    return name in _encoder_cache


class TemporaryWorkspace(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="ytmw-test-")
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def write(self, name: str, content: str = "x") -> str:
        path = os.path.join(self.tmp, name)
        os.makedirs(os.path.dirname(path), exist_ok=True) if os.path.dirname(path) != self.tmp else None
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(content)
        return path

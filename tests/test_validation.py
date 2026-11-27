# -*- coding: utf-8 -*-
from __future__ import annotations

import os
import unittest

from core.converter import convert_avi, encode_audio, probe_media
from core.metadata import prepare_cover, tag_audio
from core.validation import (
    _has_id3v23,
    _tags,
    validate_audio,
    validate_avi,
    validate_mp4,
    validate_output,
)
from tests.support import MediaFixture, TemporaryWorkspace, have_ffmpeg


class TestValidationHelpers(unittest.TestCase):
    def test_missing_and_invalid_file(self):
        result = validate_output("/does/not/exist.mp3", "audio", {"format": "mp3"})
        self.assertFalse(result.ok)
        self.assertTrue(result.errors)
        result = validate_output("/does/not/exist.avi", "avi", {})
        self.assertFalse(result.ok)

    def test_tags_from_stream(self):
        info = {
            "format": {"tags": {"title": "T"}},
            "streams": [{"tags": {"artist": "A", "title": "Other"}}],
        }
        tags = _tags(info)
        self.assertEqual(tags["title"], "T")
        self.assertEqual(tags["artist"], "A")

    def test_unknown_kind(self):
        result = validate_output("/tmp/x", "weird", {})
        self.assertFalse(result.ok)


@unittest.skipUnless(have_ffmpeg(), "FFmpeg no disponible")
class TestRealValidation(TemporaryWorkspace):
    def setUp(self):
        super().setUp()
        self.fixture = MediaFixture(self.tmp, duration=2)
        self.info = probe_media(self.fixture.source)

    def test_mp3_with_id3_and_cover(self):
        encoded = os.path.join(self.tmp, "e.mp3")
        encode_audio(self.fixture.source, encoded, {
            "format": "mp3", "quality": "320k", "sample_rate": 44100, "channels": 2,
        }, source_info=self.info)
        cover = prepare_cover(self.fixture.cover, os.path.join(self.tmp, "c.jpg")).path
        final = os.path.join(self.tmp, "f.mp3")
        tag_audio(encoded, final, {"title": "T", "artist": "A"}, cover=cover)
        result = validate_audio(final, {
            "format": "mp3", "quality": "320k", "sample_rate": 44100, "channels": 2,
            "require_cover": True, "require_id3": True,
        })
        self.assertTrue(result.ok, result.errors)
        self.assertTrue(result.cover_embedded)
        self.assertEqual(_has_id3v23(final), (True, True))

    def test_mp3_wrong_expectations_fail(self):
        encoded = os.path.join(self.tmp, "e2.mp3")
        encode_audio(self.fixture.source, encoded, {
            "format": "mp3", "quality": "320k", "sample_rate": 44100, "channels": 2,
        }, source_info=self.info)
        final = os.path.join(self.tmp, "f2.mp3")
        tag_audio(encoded, final, {"title": "T", "artist": "A"})
        result = validate_audio(final, {
            "format": "mp3", "quality": "192k", "sample_rate": 48000, "channels": 1,
            "require_cover": False, "require_id3": True,
        })
        self.assertFalse(result.ok)
        self.assertTrue(any("Bitrate" in error for error in result.errors))
        self.assertTrue(any("Frecuencia" in error for error in result.errors))
        self.assertTrue(any("Canales" in error for error in result.errors))

    def test_avi_validation(self):
        dest = os.path.join(self.tmp, "v.avi")
        convert_avi(self.fixture.source, dest, {
            "max_height": 720, "max_fps": 30, "quality": 4, "audio_bitrate": "192k",
        }, {"title": "T", "artist": "A"}, source_info=self.info)
        result = validate_avi(dest, {"max_height": 720, "max_fps": 30, "audio_bitrate": "192k"})
        self.assertTrue(result.ok, result.errors)
        result_bad = validate_avi(dest, {"max_height": 240, "max_fps": 24, "audio_bitrate": "128k"})
        self.assertFalse(result_bad.ok)
        self.assertTrue(any("Resolución" in error for error in result_bad.errors))

    def test_mp4_validation_if_h264(self):
        dest = os.path.join(self.tmp, "v.mp4")
        from core.converter import convert_mp4, first_stream

        video = first_stream(self.info, "video")
        audio = first_stream(self.info, "audio")
        if not video or not audio or video.get("codec_name") != "h264" or audio.get("codec_name") != "aac":
            self.skipTest("La fuente sintética no es H.264/AAC en este entorno")
        convert_mp4(self.fixture.source, dest, {
            "max_height": 720, "max_fps": "auto", "allow_transcode": False,
        }, {"title": "T", "artist": "A"}, source_info=self.info)
        result = validate_mp4(dest, {"max_height": 720})
        self.assertTrue(result.ok, result.errors)


if __name__ == "__main__":
    unittest.main()

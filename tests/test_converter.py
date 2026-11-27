# -*- coding: utf-8 -*-
from __future__ import annotations

import os
import tempfile
import unittest

from core.converter import (
    MediaError,
    avi_filters,
    build_audio_command,
    build_avi_command,
    build_mp4_command,
    compute_scale,
    convert_avi,
    convert_mp4,
    encode_audio,
    first_stream,
    media_duration,
    mp4_compatible,
    probe_media,
)
from core.validation import validate_audio, validate_avi, validate_mp4
from tests.support import MediaFixture, TemporaryWorkspace, have_ffmpeg


class TestScaleAndFilters(unittest.TestCase):
    def test_compute_scale(self):
        self.assertIsNone(compute_scale(640, 360, 720))
        self.assertEqual(compute_scale(1920, 1080, 720), (1280, 720))
        self.assertEqual(compute_scale(1080, 1920, 720), (404, 720))
        self.assertEqual(compute_scale(641, 361, 720), (640, 360))
        self.assertIsNone(compute_scale(320, 240, 720))
        width, height = compute_scale(1366, 768, 480)
        self.assertEqual(width % 2, 0)
        self.assertEqual(height % 2, 0)
        self.assertLessEqual(height, 480)

    def test_avi_filters_limit_fps_and_do_not_upscale(self):
        info = {"streams": [{"codec_type": "video", "width": 1920, "height": 1080,
                             "avg_frame_rate": "60/1"}]}
        filters, warnings = avi_filters(info, 720, 30)
        self.assertTrue(any("scale=1280:720" in item for item in filters))
        self.assertIn("fps=30", filters)
        self.assertTrue(warnings)
        info_small = {"streams": [{"codec_type": "video", "width": 320, "height": 240,
                                   "avg_frame_rate": "25/1"}]}
        filters2, warnings2 = avi_filters(info_small, 720, 30)
        self.assertEqual(filters2, [])
        self.assertEqual(warnings2, [])

    def test_audio_command_qualities(self):
        cbr = build_audio_command("/in", "/out.mp3", {
            "format": "mp3", "quality": "320k", "sample_rate": 44100, "channels": 2,
        })
        self.assertIn("libmp3lame", cbr)
        self.assertIn("-b:a", cbr)
        self.assertIn("320k", cbr)
        self.assertIn("44100", cbr)
        vbr = build_audio_command("/in", "/out.mp3", {"format": "mp3", "quality": "vbr-2"})
        self.assertIn("-q:a", vbr)
        flac = build_audio_command("/in", "/out.flac", {"format": "flac"})
        self.assertIn("flac", flac)
        with self.assertRaises(MediaError):
            build_audio_command("/in", "/out.wav", {"format": "best"})


class TestConverterBuilders(unittest.TestCase):
    INFO = {
        "format": {"duration": "10", "format_name": "mov,mp4"},
        "streams": [
            {"codec_type": "video", "codec_name": "h264", "width": 640, "height": 360,
             "avg_frame_rate": "25/1", "pix_fmt": "yuv420p"},
            {"codec_type": "audio", "codec_name": "aac", "sample_rate": "44100", "channels": 2},
        ],
    }

    def test_build_avi_command(self):
        cmd, warnings = build_avi_command("/in.mp4", "/out.avi", self.INFO, {
            "max_height": 720, "max_fps": 30, "quality": 4, "audio_bitrate": "192k",
        }, {"title": "Song", "artist": "Artist", "date": "2024"})
        self.assertIn("mpeg4", cmd)
        self.assertIn("XVID", cmd)
        self.assertIn("yuv420p", cmd)
        self.assertIn("libmp3lame", cmd)
        self.assertIn("44100", cmd)
        self.assertEqual(warnings, [])
        self.assertEqual(cmd[-1], "/out.avi")

    def test_build_mp4_copy_and_transcode(self):
        cmd, _ = build_mp4_command("/in.mp4", "/out.mp4", self.INFO, {"max_height": 720},
                                   {"title": "T"}, transcode=False)
        self.assertIn("copy", cmd)
        cmd2, _ = build_mp4_command("/in.mp4", "/out.mp4", self.INFO, {"max_height": 720},
                                    {"title": "T"}, transcode=True)
        self.assertTrue(any(codec in cmd2 for codec in ("libx264", "libopenh264")))
        self.assertIn("aac", cmd2)
        self.assertTrue(mp4_compatible(self.INFO))

    def test_mp4_compatible_requires_h264_aac(self):
        info = {"streams": [
            {"codec_type": "video", "codec_name": "vp9"},
            {"codec_type": "audio", "codec_name": "opus"},
        ]}
        self.assertFalse(mp4_compatible(info))


@unittest.skipUnless(have_ffmpeg(), "FFmpeg no disponible")
class TestRealConversions(TemporaryWorkspace):
    def setUp(self):
        super().setUp()
        self.fixture = MediaFixture(self.tmp, duration=2)
        self.info = probe_media(self.fixture.source)
        self.tags = {"title": "Song", "artist": "Artist", "date": "2024"}

    def test_audio_encode_and_validate(self):
        dest = os.path.join(self.tmp, "out.mp3")
        result = encode_audio(
            self.fixture.source, dest,
            {"format": "mp3", "quality": "320k", "sample_rate": 44100, "channels": 2},
            source_info=self.info,
        )
        self.assertEqual(result.method, "encode:mp3")
        validation = validate_audio(dest, {
            "format": "mp3", "quality": "320k", "sample_rate": 44100,
            "channels": 2, "require_cover": False, "require_id3": False,
            "require_tags": False,
        })
        self.assertTrue(validation.ok, validation.errors)
        self.assertEqual(validation.details["bitrate_kbps"], 320.0)

    def test_avi_conversion_validation(self):
        dest = os.path.join(self.tmp, "out.avi")
        result = convert_avi(
            self.fixture.source, dest,
            {"max_height": 720, "max_fps": 30, "quality": 4, "audio_bitrate": "192k"},
            self.tags, source_info=self.info,
        )
        self.assertEqual(result.method, "avi")
        validation = validate_avi(dest, {"max_height": 720, "max_fps": 30, "audio_bitrate": "192k"})
        self.assertTrue(validation.ok, validation.errors)
        self.assertEqual(validation.details["video_tag"], "XVID")

    def test_mp4_copy_validation_if_h264(self):
        video = first_stream(self.info, "video")
        audio = first_stream(self.info, "audio")
        if not video or not audio or video.get("codec_name") != "h264" or audio.get("codec_name") != "aac":
            self.skipTest("La fuente sintética no es H.264/AAC en este entorno")
        dest = os.path.join(self.tmp, "out.mp4")
        result = convert_mp4(
            self.fixture.source, dest,
            {"max_height": 720, "max_fps": "auto", "allow_transcode": False},
            self.tags, source_info=self.info,
        )
        self.assertEqual(result.method, "mp4_copy")
        validation = validate_mp4(dest, {"max_height": 720})
        self.assertTrue(validation.ok, validation.errors)

    def test_duration(self):
        self.assertAlmostEqual(media_duration(self.info), 2.0, places=1)
        self.assertIsNotNone(first_stream(self.info, "audio"))

    def test_avi_fps_limit_real(self):
        import subprocess

        from core.converter import FFMPEG
        from tests.support import _encoder_available

        src = os.path.join(self.tmp, "60fps.mp4")
        vcodec = "libopenh264" if _encoder_available("libopenh264") else "mpeg4"
        proc = subprocess.run(
            [FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
             "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
             "-f", "lavfi", "-i", "color=c=blue:s=640x360:d=1:r=60",
             "-vf", "format=yuv420p", "-c:v", vcodec, "-c:a", "aac", "-shortest", src],
            capture_output=True, text=True,
        )
        if proc.returncode != 0:
            self.skipTest("No se pudo generar la fuente de 60 FPS")
        dest = os.path.join(self.tmp, "fps.avi")
        convert_avi(src, dest, {
            "max_height": 720, "max_fps": 24, "quality": 5, "audio_bitrate": "128k",
        }, {"title": "T", "artist": "A"}, source_info=probe_media(src))
        validation = validate_avi(dest, {"max_height": 720, "max_fps": 24, "audio_bitrate": "128k"})
        self.assertTrue(validation.ok, validation.errors)
        self.assertLessEqual(validation.details["fps"], 24.2)
        self.assertEqual(validation.details["width"], 640)
        self.assertEqual(validation.details["height"], 360)

    def test_mp4_explicit_transcode(self):
        import subprocess

        from core.converter import FFMPEG, encoder_available

        if not (encoder_available("libx264") or encoder_available("libopenh264")):
            self.skipTest("No hay codificador H.264 disponible")
        src = os.path.join(self.tmp, "incompatible.mp4")
        proc = subprocess.run(
            [FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
             "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
             "-f", "lavfi", "-i", "color=c=red:s=320x240:d=1:r=25",
             "-vf", "format=yuv420p", "-c:v", "mpeg4", "-c:a", "aac", "-shortest", src],
            capture_output=True, text=True,
        )
        if proc.returncode != 0:
            self.skipTest("No se pudo generar la fuente incompatible")
        info = probe_media(src)
        with self.assertRaises(MediaError):
            convert_mp4(src, os.path.join(self.tmp, "no.mp4"), {
                "max_height": 720, "max_fps": "auto", "allow_transcode": False,
            }, {"title": "T", "artist": "A"}, source_info=info)
        dest = os.path.join(self.tmp, "transcoded.mp4")
        result = convert_mp4(src, dest, {
            "max_height": 720, "max_fps": "auto", "allow_transcode": True,
        }, {"title": "T", "artist": "A"}, source_info=info)
        self.assertEqual(result.method, "mp4_transcode")
        validation = validate_mp4(dest, {"max_height": 720})
        self.assertTrue(validation.ok, validation.errors)
        self.assertEqual(validation.details["video_codec"], "h264")
        self.assertEqual(validation.details["audio_codec"], "aac")


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
from __future__ import annotations

import os
import tempfile
import unittest

from core.converter import encode_audio, probe_media
from core.metadata import (
    Enricher,
    MusicBrainzCache,
    clean_title,
    copy_without_metadata,
    derive_tags,
    merge_enrichment,
    output_relative_parts,
    prepare_cover,
    tag_audio,
)
from core.validation import validate_audio
from tests.support import MediaFixture, TemporaryWorkspace, have_ffmpeg


class TestTitles(unittest.TestCase):
    def test_clean_title_removes_promotional_noise(self):
        self.assertEqual(clean_title("Artist - Song (Official Video)"), "Artist - Song")
        self.assertEqual(clean_title("[Official Music Video] Song"), "Song")
        self.assertEqual(clean_title("Song (Lyric Video)"), "Song")
        self.assertEqual(clean_title("Song (Video Oficial)"), "Song")
        self.assertEqual(clean_title("Song | Universal Music"), "Song")
        self.assertEqual(clean_title("  Song   "), "Song")

    def test_clean_title_preserves_recording_identity(self):
        for value in ("Song (Live at Wembley)", "Song (Remastered 2011)", "Song (Remix)",
                      "Song (Acoustic Version)", "Song (feat. Guest)"):
            self.assertEqual(clean_title(value), value)

    def test_derive_tags(self):
        tags = derive_tags(
            {
                "title": "Luis Fonsi - Despacito (Official Video)",
                "uploader": "LuisFonsiVEVO",
                "upload_date": "20170112",
            },
            source_url="https://www.youtube.com/watch?v=abcdefghijk",
        )
        self.assertEqual(tags["artist"], "Luis Fonsi")
        self.assertEqual(tags["title"], "Despacito")
        self.assertEqual(tags["date"], "2017")
        self.assertIn("abcdefghijk", tags["comment"])
        self.assertNotIn("album", tags)

    def test_title_with_dash_is_preserved_when_channel_is_unrelated(self):
        tags = derive_tags({
            "title": "Big Buck Bunny 60fps 4K - Official Blender Foundation Short Film",
            "uploader": "Blender",
        })
        self.assertEqual(tags["artist"], "Blender")
        self.assertEqual(tags["title"], "Big Buck Bunny 60fps 4K - Official Blender Foundation Short Film")

    def test_explicit_artist_wins(self):
        tags = derive_tags({"title": "Title", "artist": "Explicit", "uploader": "Canal"})
        self.assertEqual(tags["artist"], "Explicit")
        self.assertEqual(tags["title"], "Title")

    def test_merge_enrichment_does_not_overwrite(self):
        tags = {"album": "Original", "date": "2020"}
        merged = merge_enrichment(tags, {"album": "Other", "genre": "Rock", "date": "1999"})
        self.assertEqual(merged["album"], "Original")
        self.assertEqual(merged["date"], "2020")
        self.assertEqual(merged["genre"], "Rock")


class TestNaming(unittest.TestCase):
    TAGS = {"title": "Song", "artist": "Artist", "album": "Album", "track": "3/12"}

    def test_flat(self):
        parts = output_relative_parts(self.TAGS, kind="audio", extension=".mp3", organization="flat")
        self.assertEqual(parts, ["Artist - Song.mp3"])

    def test_artist_and_album(self):
        parts = output_relative_parts(self.TAGS, kind="audio", extension=".mp3",
                                      organization="artist_album")
        self.assertEqual(parts, ["Artist", "Album", "03 - Song.mp3"])
        parts2 = output_relative_parts(self.TAGS, kind="audio", extension=".mp3",
                                       organization="artist")
        self.assertEqual(parts2, ["Artist", "Song.mp3"])

    def test_playlist_and_ascii(self):
        parts = output_relative_parts({"title": "Canción", "artist": "Artista"},
                                      kind="audio", extension=".mp3", organization="playlist",
                                      playlist_title="Mi Lista", ascii_names=True)
        self.assertEqual(parts, ["Mi Lista", "Artista - Cancion.mp3"])

    def test_length_limit(self):
        parts = output_relative_parts({"title": "x" * 300, "artist": "A" * 100},
                                      kind="audio", extension=".mp3", organization="flat")
        self.assertLessEqual(len(parts[-1]), 120)


@unittest.skipUnless(have_ffmpeg(), "FFmpeg no disponible")
class TestCoverAndTags(TemporaryWorkspace):
    def setUp(self):
        super().setUp()
        self.fixture = MediaFixture(self.tmp)

    def test_prepare_cover_does_not_upscale(self):
        destination = os.path.join(self.tmp, "cover-prepared.jpg")
        result = prepare_cover(self.fixture.cover, destination)
        self.assertIsNotNone(result.path)
        info = probe_media(destination)
        stream = info["streams"][0]
        self.assertLessEqual(stream["width"], 300)
        self.assertLessEqual(stream["height"], 200)
        self.assertEqual(stream["codec_name"], "mjpeg")

    def test_mp3_tags_cover_and_id3(self):
        encoded = os.path.join(self.tmp, "encoded.mp3")
        info = probe_media(self.fixture.source)
        encode_audio(self.fixture.source, encoded, {
            "format": "mp3", "quality": "320k", "sample_rate": 44100, "channels": 2,
        }, source_info=info)
        final = os.path.join(self.tmp, "final.mp3")
        cover = os.path.join(self.tmp, "cover-resized.jpg")
        prep = prepare_cover(self.fixture.cover, cover)
        self.assertIsNotNone(prep.path)
        result = tag_audio(encoded, final, {
            "title": "Song", "artist": "Artist", "album": "Album", "date": "2024",
            "genre": "Rock", "comment": "Origen: https://youtu.be/abcdefghijk",
        }, cover=prep.path)
        self.assertTrue(result.cover_embedded, result.warnings)
        validation = validate_audio(final, {
            "format": "mp3", "quality": "320k", "sample_rate": 44100, "channels": 2,
            "require_cover": True, "require_id3": True,
        })
        self.assertTrue(validation.ok, validation.errors)
        self.assertEqual(validation.details["id3"]["id3v2"], "2.3")
        self.assertTrue(validation.details["id3"]["id3v1"])

    def test_copy_without_metadata(self):
        source = os.path.join(self.tmp, "a.bin")
        destination = os.path.join(self.tmp, "b.bin")
        with open(source, "wb") as handle:
            handle.write(b"data")
        result = copy_without_metadata(source, destination)
        self.assertTrue(os.path.isfile(destination))
        self.assertFalse(result.cover_embedded)

    def test_additional_audio_formats(self):
        info = probe_media(self.fixture.source)
        cover = prepare_cover(self.fixture.cover, os.path.join(self.tmp, "fmt-cover.jpg")).path
        cases = [
            ("m4a", 44100, 2),
            ("flac", 44100, 2),
            ("opus", 48000, 2),
        ]
        for fmt, rate, channels in cases:
            with self.subTest(format=fmt):
                encoded = os.path.join(self.tmp, f"e.{fmt}")
                final = os.path.join(self.tmp, f"f.{fmt}")
                encode_audio(self.fixture.source, encoded, {
                    "format": fmt, "quality": "256k", "sample_rate": rate, "channels": channels,
                }, source_info=info)
                tag_audio(encoded, final, {"title": "T", "artist": "A"}, cover=cover)
                validation = validate_audio(final, {
                    "format": fmt, "quality": "256k", "sample_rate": rate,
                    "channels": channels, "require_cover": fmt != "opus",
                    "require_id3": False, "require_tags": True,
                })
                self.assertTrue(validation.ok, validation.errors)
                self.assertEqual(validation.details["channels"], 2)
                if fmt == "opus":
                    self.assertFalse(validation.cover_embedded)


class FakeEnricher(Enricher):
    def __init__(self, root):
        super().__init__(MusicBrainzCache(root))
        self.calls = 0

    def _lookup(self, artist, title, duration):
        self.calls += 1
        return {"album": "MB Album", "date": "1999", "genre": "Rock"}, b"\xff\xd8\xff\xd9"


class TestEnricher(unittest.TestCase):
    def test_cache_and_offline_behavior(self):
        with tempfile.TemporaryDirectory() as root:
            enricher = FakeEnricher(root)
            tags, cover, warnings = enricher.enrich("Artist", "Song", 200)
            self.assertEqual(tags["album"], "MB Album")
            self.assertIsNotNone(cover)
            self.assertEqual(warnings, [])
            self.assertEqual(enricher.calls, 1)
            tags2, cover2, _ = enricher.enrich("Artist", "Song", 201)
            self.assertEqual(tags2["album"], "MB Album")
            self.assertIsNotNone(cover2)
            self.assertEqual(enricher.calls, 1)

    def test_no_artist_does_nothing(self):
        with tempfile.TemporaryDirectory() as root:
            enricher = FakeEnricher(root)
            tags, cover, warnings = enricher.enrich("", "Song", 10)
            self.assertEqual(tags, {})
            self.assertIsNone(cover)
            self.assertEqual(warnings, [])
            self.assertEqual(enricher.calls, 0)

    def test_musicbrainz_down_does_not_break(self):
        with tempfile.TemporaryDirectory() as root:
            class Broken(Enricher):
                def __init__(self):
                    super().__init__(MusicBrainzCache(root))

                def _lookup(self, artist, title, duration):
                    raise OSError("sin red")

            tags, cover, warnings = Broken().enrich("Artist", "Song", 200)
            self.assertEqual(tags, {})
            self.assertIsNone(cover)
            self.assertTrue(warnings)
            self.assertIn("MusicBrainz", warnings[0])


if __name__ == "__main__":
    unittest.main()

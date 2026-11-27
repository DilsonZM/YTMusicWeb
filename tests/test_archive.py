# -*- coding: utf-8 -*-
from __future__ import annotations

import os
import tempfile
import unittest

from core.archive import ArchiveStore, normalize_expected_kinds, signature_for


class TestArchive(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name
        self.path = os.path.join(self.root, "media.mp3")
        with open(self.path, "wb") as handle:
            handle.write(b"audio" * 100)
        self.archive = ArchiveStore(os.path.join(self.root, "downloads.json"))

    def test_add_and_find(self):
        record = self.archive.add(
            source_id="abcdefghijk", kind="audio", signature="audio:mp3:320k:44100:2:cover",
            destination=self.root, path=self.path, size=500, title="Song",
        )
        self.assertTrue(record["validated"])
        found = self.archive.find(
            "abcdefghijk", "audio:mp3:320k:44100:2:cover", self.root, kind="audio",
        )
        self.assertIsNotNone(found)
        self.assertEqual(found["path"], os.path.abspath(self.path))
        self.assertIsNone(self.archive.find(
            "abcdefghijk", "audio:mp3:256k:44100:2:cover", self.root, kind="audio",
        ))

    def test_missing_file_does_not_block(self):
        self.archive.add(
            source_id="abcdefghijk", kind="audio", signature="sig",
            destination=self.root, path=self.path, size=500,
        )
        os.unlink(self.path)
        self.assertIsNone(self.archive.find("abcdefghijk", "sig", self.root, kind="audio"))

    def test_distinct_destination_and_kind(self):
        self.archive.add(
            source_id="abcdefghijk", kind="avi", signature="avi:sig",
            destination=self.root, path=self.path, size=500,
        )
        self.assertIsNone(self.archive.find("abcdefghijk", "avi:sig", "/tmp", kind="avi"))
        self.assertIsNone(self.archive.find("abcdefghijk", "avi:sig", self.root, kind="mp3"))

    def test_persistence(self):
        self.archive.add(
            source_id="id", kind="audio", signature="s", destination=self.root,
            path=self.path, size=3,
        )
        reopened = ArchiveStore(os.path.join(self.root, "downloads.json"))
        self.assertEqual(reopened.stats()["records"], 1)
        self.assertEqual(reopened.records()[0]["source_id"], "id")

    def test_signatures_and_kinds(self):
        config = {
            "audio": {"format": "mp3", "quality": "320k", "sample_rate": 44100, "channels": 2, "cover": True},
            "video": {"container": "avi", "max_height": 720, "max_fps": 30, "quality": 4,
                      "audio_bitrate": "192k", "also_mp3": True, "keep_original": False},
        }
        self.assertIn("mp3:320k", signature_for("mp3", config))
        self.assertEqual(normalize_expected_kinds("audio", {}), ["audio"])
        self.assertEqual(normalize_expected_kinds("video", config["video"]), ["avi", "mp3"])
        config["video"]["keep_original"] = True
        self.assertIn("original", normalize_expected_kinds("video", config["video"]))


if __name__ == "__main__":
    unittest.main()

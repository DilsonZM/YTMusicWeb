# -*- coding: utf-8 -*-
from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

from core import storage


class TestStorage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="ytmw-storage-")
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name

    def test_sanitize_names(self):
        self.assertEqual(storage.sanitize_filename('a/b\\c:d*e?f"g<h>i|j'), "abcdefghij")
        self.assertEqual(storage.sanitize_filename("CON"), "_CON")
        self.assertEqual(storage.sanitize_filename("  ...  "), "Sin titulo")
        self.assertEqual(storage.sanitize_filename("Canción", ascii_names=True), "Cancion")
        self.assertLessEqual(len(storage.sanitize_filename("x" * 300)), 120)
        self.assertNotIn("/", storage.sanitize_filename("AC/DC - Back in Black"))

    def test_unique_base(self):
        open(os.path.join(self.root, "Song.mp3"), "wb").close()
        open(os.path.join(self.root, "Song.avi"), "wb").close()
        base = storage.unique_base(self.root, "Song", [".mp3", ".avi"])
        self.assertEqual(base, "Song (2)")

    def test_destination_and_capacity(self):
        info = storage.destination_info(self.root)
        self.assertTrue(info["exists"])
        self.assertTrue(info["writable"])
        self.assertGreater(info["free"], 0)
        created = storage.ensure_destination(os.path.join(self.root, "new", "dir"))
        self.assertTrue(os.path.isdir(created["path"]))

    def test_safe_relative(self):
        target = storage.safe_relative(self.root, ["Artist", "Album", "Song.mp3"])
        self.assertTrue(target.startswith(self.root))
        with self.assertRaises(storage.StorageError):
            storage.safe_relative(self.root, ["..", "outside"])

    def test_browse_allowed_and_forbidden(self):
        os.makedirs(os.path.join(self.root, "Sub"))
        data = storage.browse(self.root)
        self.assertEqual(data["path"], os.path.realpath(self.root))
        self.assertEqual([entry["name"] for entry in data["entries"]], ["Sub"])
        with self.assertRaises(storage.StorageError):
            storage.browse("/etc")

    def test_create_folder(self):
        target = storage.create_folder(self.root, "Mi Música")
        self.assertTrue(os.path.isdir(target))
        with self.assertRaises(storage.StorageError):
            storage.create_folder(self.root, "Mi Música")
        with self.assertRaises(storage.StorageError):
            storage.create_folder(self.root, "../escape")

    def test_publish_atomic(self):
        source = os.path.join(self.root, "source.bin")
        target = os.path.join(self.root, "final.bin")
        with open(source, "wb") as handle:
            handle.write(b"abc")
        storage.publish_atomic(source, target)
        self.assertFalse(os.path.exists(source))
        with open(target, "rb") as handle:
            self.assertEqual(handle.read(), b"abc")
        source2 = os.path.join(self.root, "source2.bin")
        with open(source2, "wb") as handle:
            handle.write(b"def")
        with self.assertRaises(storage.StorageError):
            storage.publish_atomic(source2, target)
        storage.publish_atomic(source2, target, overwrite=True)
        with open(target, "rb") as handle:
            self.assertEqual(handle.read(), b"def")

    def test_estimate_and_capacity(self):
        config = {
            "mode": "audio",
            "audio": {"format": "mp3", "quality": "320k"},
            "video": {},
        }
        value = storage.estimate_item_bytes(600, config)
        self.assertGreater(value, 20 * 1024 * 1024)
        self.assertIsNone(storage.estimate_item_bytes(None, config))
        estimate = storage.estimate_job(
            [{"duration": 60}, {"duration": None}], config
        )
        self.assertEqual(estimate["known_duration_items"], 1)
        self.assertEqual(estimate["unknown_duration_items"], 1)

    def test_fat32_and_insufficient_storage_are_reported(self):
        fake = {
            "path": self.root, "exists": True, "writable": True, "free": 10,
            "total": 100, "used": 90, "fstype": "vfat", "fat32": True,
            "mountpoint": self.root, "device": "/dev/sdb1", "percent_used": 90.0,
        }
        config = {
            "mode": "video",
            "audio": {"format": "mp3", "quality": "320k"},
            "video": {"max_height": 720, "also_mp3": True, "keep_original": False},
        }
        with mock.patch.object(storage, "destination_info", return_value=fake):
            with mock.patch.object(storage, "estimate_job", return_value={
                "required_bytes": 1000, "largest_file_estimate": 5 * 1024**3,
            }):
                result = storage.check_capacity("/fake", [{"duration": 600}], config)
        codes = {error["code"] for error in result["errors"]}
        self.assertIn("INSUFFICIENT_STORAGE", codes)
        self.assertIn("FAT32_FILE_TOO_LARGE", codes)

    def test_mount_detection_does_not_claim_mnt_is_removable(self):
        info = storage.mount_info({
            "device": "overlay", "mountpoint": "/mnt/usb", "fstype": "overlay",
            "options": "rw", "readonly": False,
        })
        self.assertFalse(info["removable"])

    def test_read_only_destination_is_rejected(self):
        if os.geteuid() == 0:
            self.skipTest("root puede escribir en directorios sin permiso de usuario")
        target = os.path.join(self.root, "solo-lectura")
        os.makedirs(target)
        os.chmod(target, 0o555)
        try:
            with self.assertRaises(storage.StorageError) as ctx:
                storage.destination_info(target)
            self.assertEqual(ctx.exception.code, "PERMISSION_DENIED")
        finally:
            os.chmod(target, 0o755)


if __name__ == "__main__":
    unittest.main()

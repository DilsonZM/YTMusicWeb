# -*- coding: utf-8 -*-
"""Pruebas del CLI heredado: no debe haber regresiones al evolucionar a web."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest

import ytmusic


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestCLI(unittest.TestCase):
    def test_version_and_help(self):
        for flag in ("--version", "--help"):
            proc = subprocess.run(
                [sys.executable, os.path.join(ROOT, "ytmusic.py"), flag],
                capture_output=True,
                text=True,
                cwd=ROOT,
                timeout=20,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(proc.stdout.strip())

    def test_parser_defaults(self):
        parser = ytmusic.build_parser()
        opts = parser.parse_args(["https://www.youtube.com/watch?v=abcdefghijk"])
        self.assertEqual(opts.format, "mp3")
        self.assertEqual(opts.quality, "320k")
        self.assertTrue(opts.cover)
        self.assertTrue(opts.clean)
        self.assertFalse(opts.enrich)
        self.assertFalse(opts.playlist)
        self.assertEqual(opts.template, "%(artist,uploader)s - %(title)s.%(ext)s")

    def test_build_command_preserves_expected_options(self):
        with tempfile.TemporaryDirectory() as tmp:
            parser = ytmusic.build_parser()
            opts = parser.parse_args([
                "--archive", os.path.join(tmp, "archive.txt"),
                "-o", tmp,
                "https://www.youtube.com/watch?v=abcdefghijk",
            ])
            cmd = ytmusic.build_command(opts)
            self.assertIn("-x", cmd)
            self.assertIn("--audio-format", cmd)
            self.assertIn("mp3", cmd)
            self.assertIn("--no-playlist", cmd)
            self.assertIn("--download-archive", cmd)
            self.assertIn("--embed-metadata", cmd)
            self.assertIn("--windows-filenames", cmd)
            self.assertIn("--newline", cmd)
            self.assertEqual(cmd[-1], "https://www.youtube.com/watch?v=abcdefghijk")
            # El post-proceso se conserva para portada/ID3.
            self.assertIn("--exec", cmd)
            self.assertIn("--_post", " ".join(cmd))

    def test_clean_metadata_args(self):
        clean = ytmusic.metadata_args(True)
        self.assertIn("--parse-metadata", clean)
        self.assertTrue(any("Topic" in arg for arg in clean))
        raw = ytmusic.metadata_args(False)
        self.assertNotIn("--replace-in-metadata", raw)

    def test_helpers(self):
        self.assertEqual(ytmusic.safe_tag("  a\n b  "), "a b")
        self.assertEqual(ytmusic.norm("Canción Éxito"), "cancion exito")
        self.assertTrue(ytmusic.have("python3"))
        self.assertIn("mp3", ytmusic.build_parser().format_help())


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.server import _add_user_runtime_paths


class TestRuntimePaths(unittest.TestCase):
    def test_adds_existing_deno_bin_to_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            deno = home / ".deno" / "bin" / "deno"
            deno.parent.mkdir(parents=True)
            deno.write_text("#!/bin/sh\n", encoding="utf-8")
            deno.chmod(0o755)
            with patch.dict(os.environ, {"PATH": "/usr/bin:/bin"}, clear=False):
                _add_user_runtime_paths(home=home)
                parts = os.environ["PATH"].split(os.pathsep)
            self.assertEqual(parts[0], str(home / ".deno" / "bin"))
            self.assertIn("/usr/bin", parts)

    def test_does_not_duplicate_or_add_missing_deno(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            with patch.dict(os.environ, {"PATH": "/usr/bin:/bin"}, clear=False):
                _add_user_runtime_paths(home=home)
                self.assertEqual(os.environ["PATH"], "/usr/bin:/bin")
            deno = home / ".deno" / "bin" / "deno"
            deno.parent.mkdir(parents=True)
            deno.write_text("#!/bin/sh\n", encoding="utf-8")
            existing = f"{deno.parent}{os.pathsep}/usr/bin"
            with patch.dict(os.environ, {"PATH": existing}, clear=False):
                _add_user_runtime_paths(home=home)
                self.assertEqual(os.environ["PATH"], existing)


if __name__ == "__main__":
    unittest.main()

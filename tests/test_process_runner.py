# -*- coding: utf-8 -*-
from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
import unittest

from core import process_runner


class TestProcessRunner(unittest.TestCase):
    def test_run_captures_output(self):
        lines = []
        outcome = process_runner.run(
            [sys.executable, "-c", "print('hola'); print('adios')"],
            on_stdout=lines.append,
            timeout=10,
            capture_stdout=True,
        )
        self.assertTrue(outcome.ok, outcome.error_text)
        self.assertIn("hola", lines)
        self.assertIn("hola", outcome.stdout)

    def test_nonzero_exit(self):
        outcome = process_runner.run(
            [sys.executable, "-c", "import sys; sys.stderr.write('fallo\\n'); sys.exit(3)"],
            timeout=10,
        )
        self.assertFalse(outcome.ok)
        self.assertEqual(outcome.returncode, 3)
        self.assertIn("fallo", outcome.error_text)

    def test_timeout_kills_process(self):
        outcome = process_runner.run(
            [sys.executable, "-c", "import time; time.sleep(20)"],
            timeout=0.4,
        )
        self.assertTrue(outcome.timed_out)
        self.assertFalse(outcome.ok)
        self.assertLess(outcome.duration, 8)

    def test_cancel_event_kills_process(self):
        cancel = threading.Event()
        threading.Timer(0.3, cancel.set).start()
        outcome = process_runner.run(
            [sys.executable, "-c", "import time; time.sleep(20)"],
            cancel_event=cancel,
            timeout=20,
        )
        self.assertTrue(outcome.cancelled)
        self.assertFalse(outcome.ok)

    def test_command_version(self):
        version = process_runner.command_version(sys.executable)
        self.assertIsNotNone(version)
        self.assertIn("Python", version)

    def test_invalid_arguments(self):
        with self.assertRaises(ValueError):
            process_runner.run([])
        with self.assertRaises(ValueError):
            process_runner.run(["echo", "a\x00b"])

    def test_capture_limit(self):
        outcome = process_runner.run(
            [sys.executable, "-c", "print('x' * 5000)"],
            capture_stdout=True,
            max_capture=100,
        )
        self.assertTrue(outcome.captured_truncated)
        self.assertLessEqual(len(outcome.stdout), 110)


if __name__ == "__main__":
    unittest.main()

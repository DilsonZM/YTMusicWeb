# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import os
import tempfile
import unittest

from core.profiles import get_profile, list_profiles
from core.settings import (
    ConfigError,
    DEFAULT_SETTINGS,
    SettingsStore,
    normalize_audio,
    normalize_settings,
    normalize_video,
)


class TestSettings(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "settings.json")

    def test_defaults(self):
        store = SettingsStore(self.path)
        data = store.get()
        self.assertEqual(data["audio"]["format"], "mp3")
        self.assertEqual(data["audio"]["quality"], "320k")
        self.assertEqual(data["video"]["container"], "avi")
        self.assertEqual(data["duplicates"]["policy"], "skip")
        self.assertEqual(data["version"], 1)

    def test_partial_update_preserves_destination(self):
        store = SettingsStore(self.path)
        store.update({"output": {"directory": self.tmp.name}})
        updated = store.update({"audio": {"format": "m4a"}})
        self.assertEqual(updated["output"]["directory"], self.tmp.name)
        # Cambiar de formato sin calidad válida debe corregir la calidad.
        self.assertIn(updated["audio"]["quality"], ("320k", "256k", "192k", "128k"))
        self.assertEqual(updated["audio"]["format"], "m4a")

    def test_invalid_payloads(self):
        with self.assertRaises(ConfigError):
            normalize_settings({"mode": "karaoke"})
        with self.assertRaises(ConfigError):
            normalize_settings({"audio": {"format": "wav"}})
        with self.assertRaises(ConfigError):
            normalize_settings({"audio": {"quality": "vbr-10"}})
        with self.assertRaises(ConfigError):
            normalize_settings({"video": {"max_height": 9000}})
        with self.assertRaises(ConfigError):
            normalize_settings({"duplicates": {"policy": "invent"}})
        with self.assertRaises(ConfigError):
            normalize_settings({"output": {"directory": ""}})
        with self.assertRaises(ConfigError):
            normalize_settings({"output": {"directory": "/"}})

    def test_root_not_allowed_as_destination(self):
        with self.assertRaises(ConfigError):
            normalize_settings({"output": {"directory": "/"}})

    def test_atomic_persistence_and_reload(self):
        store = SettingsStore(self.path)
        store.update({"theme": "light", "audio": {"format": "flac"}})
        self.assertTrue(os.path.isfile(self.path))
        with open(self.path, encoding="utf-8") as handle:
            raw = json.load(handle)
        self.assertEqual(raw["theme"], "light")
        reloaded = SettingsStore(self.path).get()
        self.assertEqual(reloaded["audio"]["format"], "flac")

    def test_invalid_json_recovers(self):
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write("{esto no es json")
        store = SettingsStore(self.path)
        self.assertEqual(store.get()["audio"]["format"], "mp3")
        # El archivo dañado se conserva como .invalid, no se borra silenciosamente.
        self.assertTrue(os.path.exists(self.path + ".invalid"))

    def test_profiles_are_valid_configs(self):
        profiles = list_profiles()
        self.assertEqual(len(profiles), 6)
        for profile in profiles:
            if profile["config"] is not None:
                self.assertEqual(profile["config"]["profile"], profile["id"])
        self.assertEqual(get_profile("car_audio")["config"]["audio"]["format"], "mp3")
        self.assertEqual(get_profile("car_video")["config"]["video"]["container"], "avi")
        self.assertEqual(get_profile("video_original")["config"]["video"]["container"], "mp4")
        self.assertTrue(get_profile("complete")["config"]["video"]["also_mp3"])
        self.assertIsNone(get_profile("custom")["config"])

    def test_audio_normalization_coherence(self):
        audio = normalize_audio({"format": "m4a", "quality": "vbr-3"})
        self.assertEqual(audio["quality"], "320k")
        self.assertEqual(normalize_audio({"sample_rate": "auto"})["sample_rate"], "auto")
        self.assertEqual(normalize_audio({"channels": 1})["channels"], 1)
        self.assertEqual(normalize_video({"max_fps": "auto"})["max_fps"], "auto")


if __name__ == "__main__":
    unittest.main()

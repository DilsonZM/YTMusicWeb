# -*- coding: utf-8 -*-
"""Preferencias persistentes con validación estricta y escritura atómica."""

from __future__ import annotations

import copy
import logging
import os
import threading
from pathlib import Path
from typing import Any

from . import atomic_write_json, config_dir, load_json

logger = logging.getLogger("ytmusic_web.settings")

DEFAULT_OUTPUT = os.path.expanduser("~/Music")

AUDIO_FORMATS = ("mp3", "m4a", "opus", "flac", "best")
MP3_QUALITIES = ("320k", "256k", "192k", "128k") + tuple(f"vbr-{index}" for index in range(10))
M4A_QUALITIES = ("320k", "256k", "192k", "128k")
SAMPLE_RATES = ("auto", 44100, 48000)
CHANNELS = ("auto", 2, 1)
VIDEO_CONTAINERS = ("avi", "mp4")
VIDEO_HEIGHTS = (240, 360, 480, 720, 1080)
VIDEO_FPS = ("auto", 24, 25, 30, 60)
ORGANIZATIONS = ("flat", "artist", "artist_album", "playlist")
DUPLICATE_POLICIES = ("skip", "rename", "replace")
THEMES = ("system", "dark", "light")

DEFAULT_SETTINGS: dict[str, Any] = {
    "version": 1,
    "theme": "dark",
    "profile": "car_audio",
    "mode": "audio",
    "audio": {
        "format": "mp3",
        "quality": "320k",
        "sample_rate": 44100,
        "channels": 2,
        "cover": True,
        "enrich": False,
    },
    "video": {
        "container": "avi",
        "max_height": 720,
        "max_fps": 30,
        "quality": 4,
        "audio_bitrate": "192k",
        "keep_original": False,
        "also_mp3": False,
        "allow_transcode": False,
    },
    "output": {
        "directory": DEFAULT_OUTPUT,
        "organization": "flat",
        "ascii_names": False,
    },
    "duplicates": {"policy": "skip"},
    "inspection": {"max_entries": 500, "timeout": 120},
}


class ConfigError(ValueError):
    """Error de configuración entendible por el usuario."""

    def __init__(self, message: str, *, field: str | None = None):
        super().__init__(message)
        self.field = field


def _bool(value: object, field: str) -> bool:
    if isinstance(value, bool):
        return value
    raise ConfigError(f"{field} debe ser verdadero o falso.", field=field)


def _choice(value: object, allowed: tuple, field: str) -> Any:
    if value not in allowed:
        allowed_text = ", ".join(str(item) for item in allowed)
        raise ConfigError(f"{field} no es válido. Valores permitidos: {allowed_text}.", field=field)
    return value


def normalize_directory(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError("La carpeta de destino es obligatoria.", field="output.directory")
    if "\x00" in value or "\n" in value or "\r" in value:
        raise ConfigError("La ruta de destino contiene caracteres no válidos.", field="output.directory")
    path = os.path.abspath(os.path.expanduser(value.strip()))
    if len(path) > 4096:
        raise ConfigError("La ruta de destino es demasiado larga.", field="output.directory")
    if path == os.path.sep:
        raise ConfigError("No se permite usar la raíz del sistema como destino.", field="output.directory")
    return path


def normalize_audio(raw: object, base: dict[str, Any] | None = None) -> dict[str, Any]:
    source = copy.deepcopy(base or DEFAULT_SETTINGS["audio"])
    if raw is None:
        return source
    if not isinstance(raw, dict):
        raise ConfigError("La configuración de audio no es válida.", field="audio")
    audio = dict(source)
    if "format" in raw:
        audio["format"] = _choice(str(raw["format"]), AUDIO_FORMATS, "audio.format")
    if "quality" in raw:
        fmt = audio["format"]
        quality = str(raw["quality"])
        if fmt == "m4a" and quality.startswith("vbr-"):
            # VBR es específico de MP3; si el cliente cambió de formato sin
            # actualizar la calidad, se normaliza a CBR 320.
            audio["quality"] = "320k"
        elif fmt in ("mp3", "m4a"):
            allowed = MP3_QUALITIES if fmt == "mp3" else M4A_QUALITIES
            if fmt == "mp3" and quality == "vbr-10":
                raise ConfigError("VBR 10 no existe para libmp3lame; usa VBR 0–9.", field="audio.quality")
            audio["quality"] = _choice(quality, allowed, "audio.quality")
        else:
            audio["quality"] = "320k"
    if "sample_rate" in raw:
        value = raw["sample_rate"]
        if isinstance(value, str) and value == "auto":
            audio["sample_rate"] = "auto"
        else:
            try:
                value = int(value)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                raise ConfigError("La frecuencia de muestreo no es válida.", field="audio.sample_rate")
            audio["sample_rate"] = _choice(value, (44100, 48000), "audio.sample_rate")
    if "channels" in raw:
        value = raw["channels"]
        if isinstance(value, str) and value == "auto":
            audio["channels"] = "auto"
        else:
            try:
                value = int(value)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                raise ConfigError("Los canales no son válidos.", field="audio.channels")
            audio["channels"] = _choice(value, (2, 1), "audio.channels")
    if "cover" in raw:
        audio["cover"] = _bool(raw["cover"], "audio.cover")
    if "enrich" in raw:
        audio["enrich"] = _bool(raw["enrich"], "audio.enrich")
    # Formatos sin calidad configurable conservan valores útiles por defecto.
    if audio["format"] in ("opus", "flac", "best") and "quality" not in raw:
        audio["quality"] = "320k"
    # Coherencia al cambiar de formato sin enviar una calidad válida.
    if audio["format"] == "m4a" and audio.get("quality") not in M4A_QUALITIES:
        audio["quality"] = "320k"
    if audio["format"] == "mp3" and audio.get("quality") not in MP3_QUALITIES:
        audio["quality"] = "320k"
    return audio


def normalize_video(raw: object, base: dict[str, Any] | None = None) -> dict[str, Any]:
    source = copy.deepcopy(base or DEFAULT_SETTINGS["video"])
    if raw is None:
        return source
    if not isinstance(raw, dict):
        raise ConfigError("La configuración de video no es válida.", field="video")
    video = dict(source)
    if "container" in raw:
        video["container"] = _choice(str(raw["container"]), VIDEO_CONTAINERS, "video.container")
    if "max_height" in raw:
        try:
            height = int(raw["max_height"])
        except (TypeError, ValueError):
            raise ConfigError("La resolución máxima no es válida.", field="video.max_height")
        video["max_height"] = _choice(height, VIDEO_HEIGHTS, "video.max_height")
    if "max_fps" in raw:
        value = raw["max_fps"]
        if isinstance(value, str) and value == "auto":
            video["max_fps"] = "auto"
        else:
            try:
                value = int(value)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                raise ConfigError("El límite de FPS no es válido.", field="video.max_fps")
            video["max_fps"] = _choice(value, (24, 25, 30, 60), "video.max_fps")
    if "quality" in raw:
        try:
            quality = int(raw["quality"])
        except (TypeError, ValueError):
            raise ConfigError("La calidad de video no es válida.", field="video.quality")
        if not 1 <= quality <= 10:
            raise ConfigError("La calidad de video debe estar entre 1 y 10.", field="video.quality")
        video["quality"] = quality
    if "audio_bitrate" in raw:
        video["audio_bitrate"] = _choice(str(raw["audio_bitrate"]), ("128k", "192k", "256k"), "video.audio_bitrate")
    for key in ("keep_original", "also_mp3", "allow_transcode"):
        if key in raw:
            video[key] = _bool(raw[key], f"video.{key}")
    return video


def normalize_output(raw: object, base: dict[str, Any] | None = None) -> dict[str, Any]:
    source = copy.deepcopy(base or DEFAULT_SETTINGS["output"])
    if raw is None:
        return source
    if not isinstance(raw, dict):
        raise ConfigError("La configuración de destino no es válida.", field="output")
    output = dict(source)
    if "directory" in raw:
        output["directory"] = normalize_directory(raw["directory"])
    if "organization" in raw:
        output["organization"] = _choice(str(raw["organization"]), ORGANIZATIONS, "output.organization")
    if "ascii_names" in raw:
        output["ascii_names"] = _bool(raw["ascii_names"], "output.ascii_names")
    return output


def normalize_duplicates(raw: object) -> dict[str, str]:
    if raw is None:
        return {"policy": "skip"}
    if not isinstance(raw, dict):
        raise ConfigError("La política de duplicados no es válida.", field="duplicates")
    policy = _choice(str(raw.get("policy", "skip")), DUPLICATE_POLICIES, "duplicates.policy")
    return {"policy": policy}


def normalize_inspection(raw: object) -> dict[str, int]:
    source = copy.deepcopy(DEFAULT_SETTINGS["inspection"])
    if raw is None:
        return source
    if not isinstance(raw, dict):
        raise ConfigError("La configuración de inspección no es válida.", field="inspection")
    if "max_entries" in raw:
        try:
            max_entries = int(raw["max_entries"])
        except (TypeError, ValueError):
            raise ConfigError("El límite de entradas no es válido.", field="inspection.max_entries")
        if not 1 <= max_entries <= 1000:
            raise ConfigError("El límite de entradas debe estar entre 1 y 1000.", field="inspection.max_entries")
        source["max_entries"] = max_entries
    if "timeout" in raw:
        try:
            timeout = int(raw["timeout"])
        except (TypeError, ValueError):
            raise ConfigError("El timeout de análisis no es válido.", field="inspection.timeout")
        if not 10 <= timeout <= 600:
            raise ConfigError("El timeout de análisis debe estar entre 10 y 600 segundos.", field="inspection.timeout")
        source["timeout"] = timeout
    return source


def normalize_settings(raw: object, base: dict[str, Any] | None = None) -> dict[str, Any]:
    """Valida y completa un objeto de preferencias.

    Acepta objetos parciales al fusionar con ``base`` (útil para PUT). Los
    campos desconocidos se ignoran deliberadamente para permitir evolucionar el
    formato sin romper instalaciones antiguas.
    """
    source = copy.deepcopy(base or DEFAULT_SETTINGS)
    if raw is None:
        return source
    if not isinstance(raw, dict):
        raise ConfigError("Las preferencias deben ser un objeto JSON.")
    result = dict(source)
    if "theme" in raw:
        result["theme"] = _choice(str(raw["theme"]), THEMES, "theme")
    if "profile" in raw:
        # La validación del nombre de perfil la hace profiles.get_profile; aquí
        # solo se exige una cadena corta.
        profile = raw["profile"]
        if not isinstance(profile, str) or not profile or len(profile) > 40:
            raise ConfigError("El perfil no es válido.", field="profile")
        result["profile"] = profile
    if "mode" in raw:
        result["mode"] = _choice(str(raw["mode"]), ("audio", "video"), "mode")
    if "audio" in raw:
        result["audio"] = normalize_audio(raw["audio"], result.get("audio"))
    if "video" in raw:
        result["video"] = normalize_video(raw["video"], result.get("video"))
    if "output" in raw:
        result["output"] = normalize_output(raw["output"], result.get("output"))
    if "duplicates" in raw:
        result["duplicates"] = normalize_duplicates(raw["duplicates"])
    if "inspection" in raw:
        result["inspection"] = normalize_inspection(raw["inspection"])
    result["version"] = 1
    return result


class SettingsStore:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else config_dir() / "settings.json"
        self._lock = threading.RLock()
        self._data = self._load()

    def _load(self) -> dict[str, Any]:
        raw = load_json(self.path, None)
        if raw is None:
            if self.path.exists():
                # JSON inválido: se conserva una copia junto al original en
                # lugar de borrar silenciosamente las preferencias.
                try:
                    backup = self.path.with_suffix(self.path.suffix + ".invalid")
                    os.replace(self.path, backup)
                except OSError:
                    pass
            return copy.deepcopy(DEFAULT_SETTINGS)
        try:
            return normalize_settings(raw)
        except ConfigError:
            logger.warning("settings.json inválido; se usan valores por defecto")
            try:
                backup = self.path.with_suffix(self.path.suffix + ".invalid")
                os.replace(self.path, backup)
            except OSError:
                pass
            return copy.deepcopy(DEFAULT_SETTINGS)

    def get(self) -> dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._data)

    def update(self, patch: object) -> dict[str, Any]:
        with self._lock:
            normalized = normalize_settings(patch, self._data)
            atomic_write_json(self.path, normalized)
            self._data = normalized
            return copy.deepcopy(normalized)

    def replace(self, data: object) -> dict[str, Any]:
        with self._lock:
            normalized = normalize_settings(data)
            atomic_write_json(self.path, normalized)
            self._data = normalized
            return copy.deepcopy(normalized)

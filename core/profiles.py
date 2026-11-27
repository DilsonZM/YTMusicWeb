# -*- coding: utf-8 -*-
"""Perfiles rápidos que rellenan la configuración sin ocultar los controles."""

from __future__ import annotations

import copy
from typing import Any

from .settings import DEFAULT_SETTINGS, normalize_settings

_PROFILE_DEFS: list[dict[str, Any]] = [
    {
        "id": "car_audio",
        "name": "Audio para el carro",
        "description": "MP3 CBR 320 kbps, 44,1 kHz, estéreo, ID3v2.3+ID3v1 y carátula JPEG ≤500 px.",
        "badge": "Recomendado",
        "patch": {
            "mode": "audio",
            "audio": {
                "format": "mp3", "quality": "320k", "sample_rate": 44100,
                "channels": 2, "cover": True, "enrich": False,
            },
            "output": {"organization": "flat", "ascii_names": False},
            "duplicates": {"policy": "skip"},
        },
    },
    {
        "id": "car_video",
        "name": "Video para el carro",
        "description": "AVI Xvid + MP3 192 kbps, hasta 720p y 30 FPS, sin ampliar la fuente.",
        "badge": "Compatible",
        "patch": {
            "mode": "video",
            "audio": {"format": "mp3", "quality": "320k", "cover": True, "sample_rate": 44100, "channels": 2},
            "video": {
                "container": "avi", "max_height": 720, "max_fps": 30, "quality": 4,
                "audio_bitrate": "192k", "keep_original": False, "also_mp3": False,
                "allow_transcode": False,
            },
        },
    },
    {
        "id": "max_fidelity",
        "name": "Máxima fidelidad",
        "description": "Conserva el audio original de YouTube siempre que sea posible, sin recodificar.",
        "badge": "Calidad",
        "patch": {
            "mode": "audio",
            "audio": {
                "format": "best", "quality": "320k", "sample_rate": "auto",
                "channels": "auto", "cover": False, "enrich": False,
            },
        },
    },
    {
        "id": "video_original",
        "name": "Video original",
        "description": "MP4 con H.264/AAC, hasta 720p y sin recodificar cuando la fuente lo permite.",
        "badge": "MP4",
        "patch": {
            "mode": "video",
            "audio": {"format": "mp3", "quality": "320k", "cover": True},
            "video": {
                "container": "mp4", "max_height": 720, "max_fps": "auto", "quality": 4,
                "audio_bitrate": "192k", "keep_original": False, "also_mp3": False,
                "allow_transcode": False,
            },
        },
    },
    {
        "id": "complete",
        "name": "Descarga completa",
        "description": "AVI + MP3 320 kbps, metadatos y carátula; conserva también el MP4 original.",
        "badge": "AVI + MP3",
        "patch": {
            "mode": "video",
            "audio": {
                "format": "mp3", "quality": "320k", "sample_rate": 44100,
                "channels": 2, "cover": True, "enrich": False,
            },
            "video": {
                "container": "avi", "max_height": 720, "max_fps": 30, "quality": 4,
                "audio_bitrate": "192k", "keep_original": True, "also_mp3": True,
                "allow_transcode": False,
            },
        },
    },
    {
        "id": "custom",
        "name": "Personalizado",
        "description": "Control individual de formato, calidad, metadatos, organización y destino.",
        "badge": "Manual",
        "patch": {},
    },
]

PROFILE_IDS = tuple(item["id"] for item in _PROFILE_DEFS)


def _deep_merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def list_profiles() -> list[dict[str, Any]]:
    profiles: list[dict[str, Any]] = []
    for definition in _PROFILE_DEFS:
        config: dict[str, Any] | None
        if definition["id"] == "custom":
            config = None
        else:
            merged = _deep_merge(DEFAULT_SETTINGS, definition["patch"])
            merged["profile"] = definition["id"]
            config = normalize_settings(merged)
        profiles.append({
            "id": definition["id"],
            "name": definition["name"],
            "description": definition["description"],
            "badge": definition["badge"],
            "config": config,
        })
    return profiles


def get_profile(profile_id: str) -> dict[str, Any] | None:
    for profile in list_profiles():
        if profile["id"] == profile_id:
            return profile
    return None


def is_known(profile_id: object) -> bool:
    return isinstance(profile_id, str) and profile_id in PROFILE_IDS

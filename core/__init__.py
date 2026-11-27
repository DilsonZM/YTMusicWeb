# -*- coding: utf-8 -*-
"""Núcleo de YTMusic Web.

El paquete agrupa la inspección de YouTube, el gestor de trabajos, la ejecución
segura de subprocesos, el procesamiento multimedia y el almacenamiento local.
Solo utiliza la biblioteca estándar; yt-dlp, FFmpeg y FFprobe son ejecutables
externos opcionales desde el punto de vista del arranque, obligatorios para
descargar.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import tempfile
from pathlib import Path

APP_NAME = "ytmusic-web"
APP_TITLE = "YTMusic Web"
VERSION = "1.0.0"


def _xdg(env_name: str, fallback: str) -> Path:
    value = os.environ.get(env_name)
    base = Path(value).expanduser() if value else Path.home() / fallback
    return base / APP_NAME


def config_dir() -> Path:
    return _xdg("XDG_CONFIG_HOME", ".config")


def data_dir() -> Path:
    return _xdg("XDG_DATA_HOME", ".local/share")


def cache_dir() -> Path:
    return _xdg("XDG_CACHE_HOME", ".cache")


def project_dir() -> Path:
    return Path(__file__).resolve().parent.parent


def web_dir() -> Path:
    return project_dir() / "web"


def ensure_dir(path: os.PathLike[str] | str, mode: int = 0o700) -> Path:
    target = Path(path).expanduser()
    target.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(target, mode)
    except OSError:
        pass
    return target


def utc_now() -> str:
    """Marca temporal ISO-8601 en UTC con sufijo Z."""
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def atomic_write_json(path: os.PathLike[str] | str, payload: object, mode: int = 0o600) -> None:
    """Escribe JSON de forma atómica dentro del mismo filesystem."""
    target = Path(path)
    ensure_dir(target.parent)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, target)
    finally:
        if os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def load_json(path: os.PathLike[str] | str, default: object = None) -> object:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return default


def human_bytes(value: int | float | None) -> str:
    if value is None:
        return "desconocido"
    size = float(value)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(size) < 1024.0 or unit == "TB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{size:.1f} TB"


def clamp_int(value: object, minimum: int, maximum: int, default: int) -> int:
    try:
        number = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, number))


def clamp_float(value: object, minimum: float, maximum: float, default: float) -> float:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, number))

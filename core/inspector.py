# -*- coding: utf-8 -*-
"""Validación de URLs de YouTube e inspección asíncrona de listas."""

from __future__ import annotations

import json
import logging
import math
import re
import shutil
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable
from urllib.parse import parse_qs, urlsplit, urlunsplit

from .process_runner import ProcessOutcome, run

logger = logging.getLogger("ytmusic_web.inspector")

YTDLP = shutil.which("yt-dlp") or "yt-dlp"

ALLOWED_HOSTS = {
    "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
    "youtube-nocookie.com", "www.youtube-nocookie.com", "youtu.be",
}
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,20}$")
LIST_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,150}$")
HANDLE_RE = re.compile(r"^@[A-Za-z0-9._-]{2,100}$")
CHANNEL_ID_RE = re.compile(r"^UC[A-Za-z0-9_-]{10,60}$")
_PLACEHOLDER_TITLES = {"[private video]", "[deleted video]", "[video unavailable]", "private video"}


class InspectionError(ValueError):
    def __init__(self, message: str, *, code: str = "INVALID_URL"):
        super().__init__(message)
        self.code = code


class InspectionCancelled(Exception):
    pass


@dataclass
class UrlInfo:
    kind: str  # video | playlist | channel
    canonical_url: str
    video_id: str | None = None
    list_id: str | None = None


def validate_youtube_url(raw: object) -> UrlInfo:
    """Acepta solo URLs http(s) de hosts oficiales de YouTube.

    Restringe las rutas a vídeo, playlist y canales; evita endpoints de
    redirección que podrían llevar a recursos externos.
    """
    if not isinstance(raw, str):
        raise InspectionError("La URL debe ser texto.")
    text = raw.strip()
    if not text or len(text) > 2048:
        raise InspectionError("La URL está vacía o es demasiado larga.")
    if any(char in text for char in ("\x00", "\n", "\r")):
        raise InspectionError("La URL contiene caracteres no válidos.")
    try:
        parts = urlsplit(text)
    except ValueError:
        raise InspectionError("La URL no tiene un formato válido.")
    if parts.scheme not in ("http", "https"):
        raise InspectionError("Solo se admiten URLs http/https de YouTube.")
    host = (parts.hostname or "").lower()
    if host not in ALLOWED_HOSTS:
        raise InspectionError("El dominio no es de YouTube. Pega una URL de youtube.com, youtu.be o music.youtube.com.")
    if parts.username or parts.password:
        raise InspectionError("La URL no puede incluir credenciales.")
    if parts.port not in (None, 80, 443):
        raise InspectionError("El puerto de la URL no es válido.")
    path = parts.path or "/"
    query = parse_qs(parts.query, keep_blank_values=False)

    def canonical_watch(video_id: str) -> str:
        return f"https://www.youtube.com/watch?v={video_id}"

    def canonical_playlist(list_id: str) -> str:
        return f"https://www.youtube.com/playlist?list={list_id}"

    def clean_channel(path_value: str) -> str:
        return urlunsplit(("https", "www.youtube.com", path_value.rstrip("/"), "", ""))

    # Enlaces cortos.
    if host == "youtu.be":
        video_id = path.lstrip("/").split("/", 1)[0]
        if not VIDEO_ID_RE.match(video_id or ""):
            raise InspectionError("El enlace corto de YouTube no contiene un ID de video válido.")
        if "list" in query and LIST_ID_RE.match((query["list"][0] or "")):
            return UrlInfo("playlist", canonical_playlist(query["list"][0]), list_id=query["list"][0])
        return UrlInfo("video", canonical_watch(video_id), video_id=video_id)

    list_value = (query.get("list") or [None])[0]
    if path in ("/watch", "/watch_popup") or path.startswith("/watch/"):
        video_id = (query.get("v") or [None])[0]
        if not video_id or not VIDEO_ID_RE.match(video_id):
            raise InspectionError("La URL de video no contiene un ID válido.")
        if list_value:
            if not LIST_ID_RE.match(list_value):
                raise InspectionError("El ID de lista de la URL no es válido.")
            return UrlInfo("playlist", canonical_playlist(list_value), video_id=video_id, list_id=list_value)
        return UrlInfo("video", canonical_watch(video_id), video_id=video_id)

    if path in ("/playlist", "/playlist/"):
        if not list_value or not LIST_ID_RE.match(list_value):
            raise InspectionError("La URL de playlist no contiene un ID de lista válido.")
        return UrlInfo("playlist", canonical_playlist(list_value), list_id=list_value)

    for prefix in ("/shorts/", "/live/", "/embed/", "/v/"):
        if path.startswith(prefix):
            video_id = path[len(prefix):].split("/", 1)[0]
            if not VIDEO_ID_RE.match(video_id):
                raise InspectionError("La URL no contiene un ID de video válido.")
            return UrlInfo("video", canonical_watch(video_id), video_id=video_id)

    if path.startswith(("/channel/", "/c/", "/user/", "/@")):
        segments = [segment for segment in path.split("/") if segment]
        if not segments:
            raise InspectionError("La URL de canal no es válida.")
        if segments[0] == "channel":
            if len(segments) < 2 or not CHANNEL_ID_RE.match(segments[1]):
                raise InspectionError("El ID de canal no es válido.")
        elif segments[0] == "user" or segments[0] == "c":
            if len(segments) < 2 or not re.match(r"^[A-Za-z0-9._-]{2,100}$", segments[1]):
                raise InspectionError("El nombre del canal no es válido.")
        elif segments[0].startswith("@") and not HANDLE_RE.match(segments[0]):
            raise InspectionError("El handle del canal no es válido.")
        return UrlInfo("channel", clean_channel(path))

    if path in ("/", ""):
        raise InspectionError("Pega la URL de un video, una playlist o un canal de YouTube.")
    if path.startswith("/browse/"):  # YouTube Music
        return UrlInfo("playlist", urlunsplit(("https", "www.youtube.com", path.rstrip("/"), "", "")))
    raise InspectionError("La URL no corresponde a un video, playlist o canal compatible.")


def canonical_video_url(video_id: str) -> str:
    if not isinstance(video_id, str) or not VIDEO_ID_RE.match(video_id):
        raise InspectionError("El ID de video no es válido.")
    return f"https://www.youtube.com/watch?v={video_id}"


def _best_thumbnail(entry: dict[str, Any]) -> str | None:
    direct = entry.get("thumbnail")
    if isinstance(direct, str) and direct.startswith(("https://", "http://")):
        return direct
    thumbnails = entry.get("thumbnails")
    if not isinstance(thumbnails, list):
        return None
    candidates: list[tuple[int, str]] = []
    for thumb in thumbnails:
        if not isinstance(thumb, dict):
            continue
        url = thumb.get("url")
        if not isinstance(url, str) or not url.startswith(("https://", "http://")):
            continue
        try:
            width = int(thumb.get("width") or 0)
        except (TypeError, ValueError):
            width = 0
        candidates.append((width, url))
    if not candidates:
        return None
    # Prefiere ~320 px para listas ligeras; si no, la mayor disponible.
    below = [item for item in candidates if item[0] <= 480]
    return (max(below, key=lambda item: item[0]) if below else max(candidates, key=lambda item: item[0]))[1]


def _entry_artist(entry: dict[str, Any]) -> str:
    for key in ("artist", "creator", "album_artist"):
        value = entry.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    artists = entry.get("artists")
    if isinstance(artists, list) and artists:
        names = [str(name).strip() for name in artists if str(name).strip()]
        if names:
            return ", ".join(names[:3])
    for key in ("uploader", "channel"):
        value = entry.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _normalize_entry(entry: object, index: int) -> dict[str, Any]:
    if not isinstance(entry, dict):
        return {
            "id": f"unavailable-{index}",
            "title": "Entrada no disponible",
            "artist": "",
            "channel": "",
            "duration": None,
            "url": "",
            "thumbnail": None,
            "available": False,
            "availability": "unavailable",
        }
    video_id = entry.get("id")
    if not isinstance(video_id, str) or not VIDEO_ID_RE.match(video_id):
        video_id = ""
    title = str(entry.get("title") or "").strip() or ("Video no disponible" if not video_id else "Sin título")
    availability = str(entry.get("availability") or "").lower()
    available = True
    if not video_id:
        available = False
    if title.strip().lower() in _PLACEHOLDER_TITLES:
        available = False
    if availability in ("private", "premium_only", "subscriber_only", "needs_auth", "deleted"):
        available = False
    duration = entry.get("duration")
    try:
        duration_value = float(duration) if duration is not None else None
        if duration_value is not None and (duration_value < 0 or math.isnan(duration_value)):
            duration_value = None
    except (TypeError, ValueError):
        duration_value = None
    return {
        "id": video_id or f"unavailable-{index}",
        "video_id": video_id,
        "title": title,
        "artist": _entry_artist(entry),
        "channel": str(entry.get("uploader") or entry.get("channel") or "").strip(),
        "duration": duration_value,
        "url": canonical_video_url(video_id) if video_id else "",
        "thumbnail": _best_thumbnail(entry),
        "available": available,
        "availability": availability or ("public" if available else "unavailable"),
    }


def parse_payload(payload: object, *, source_url: str, max_entries: int) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise InspectionError("yt-dlp no devolvió información válida.", code="INVALID_RESPONSE")
    raw_entries = payload.get("entries")
    playlist_title = ""
    playlist_id = ""
    uploader = ""
    playlist_count = None
    if isinstance(raw_entries, list):
        title = payload.get("title")
        playlist_title = str(title or "").strip() or "Playlist sin título"
        playlist_id = str(payload.get("id") or "")
        uploader = str(payload.get("uploader") or payload.get("channel") or "")
        try:
            playlist_count = int(payload.get("playlist_count")) if payload.get("playlist_count") is not None else None
        except (TypeError, ValueError):
            playlist_count = None
        limited = raw_entries[:max_entries]
        entries = [_normalize_entry(entry, index) for index, entry in enumerate(limited)]
        truncated = len(raw_entries) > max_entries or bool(playlist_count and playlist_count > max_entries)
        duration_sum = sum(item["duration"] for item in entries if item["duration"] is not None)
    else:
        # Video individual (también puede ser un canal con una sola entrada).
        video_id = payload.get("id")
        entry = _normalize_entry(payload, 0)
        if not entry["video_id"] and isinstance(payload.get("url"), str):
            try:
                entry = _normalize_entry({"id": validate_youtube_url(payload["url"]).video_id,
                                          "title": payload.get("title"),
                                          "duration": payload.get("duration")}, 0)
            except InspectionError:
                pass
        playlist_title = str(payload.get("title") or entry["title"]) or "Video"
        playlist_id = str(payload.get("id") or "")
        uploader = str(payload.get("uploader") or payload.get("channel") or "")
        entries = [entry]
        truncated = False
        duration_sum = entry["duration"] or 0
    warnings: list[str] = []
    unavailable = sum(1 for item in entries if not item["available"])
    if unavailable:
        warnings.append(f"{unavailable} entrada(s) no están disponibles y no se podrán seleccionar.")
    if truncated:
        warnings.append(f"La lista se limitó a {max_entries} entradas.")
    if not entries:
        warnings.append("La lista no contiene entradas.")
    return {
        "source_url": source_url,
        "playlist": {
            "id": playlist_id,
            "title": playlist_title,
            "uploader": uploader,
            "count": int(playlist_count or len(entries)),
            "returned_count": len(entries),
            "truncated": truncated,
            "known_duration": duration_sum,
            "unknown_duration_count": sum(1 for item in entries if item["duration"] is None),
        },
        "entries": entries,
        "warnings": warnings,
    }


class Inspector:
    def __init__(self, executable: str | None = None, runner: Callable[..., ProcessOutcome] = run):
        self.executable = executable or YTDLP
        self.runner = runner

    def analyze(
        self,
        url: str,
        *,
        max_entries: int = 500,
        timeout: float = 120,
        cancel_event: threading.Event | None = None,
    ) -> dict[str, Any]:
        info = validate_youtube_url(url)
        cmd = [
            self.executable, "--ignore-config", "--flat-playlist", "-J",
            "--playlist-end", str(max_entries),
            "--socket-timeout", "20",
            "--extractor-retries", "2",
            "--ignore-errors",
            info.canonical_url,
        ]
        outcome = self.runner(
            cmd,
            cancel_event=cancel_event,
            timeout=timeout,
            capture_stdout=True,
            max_capture=64 * 1024 * 1024,
        )
        if outcome.cancelled:
            raise InspectionCancelled()
        if outcome.timed_out:
            raise InspectionError(
                "El análisis superó el tiempo máximo. Prueba con una lista más corta o aumenta el timeout.",
                code="INSPECTION_TIMEOUT",
            )
        if not outcome.ok:
            detail = outcome.error_text
            message = "No se pudo analizar la URL."
            lowered = detail.lower()
            if "private video" in lowered or "sign in" in lowered:
                message = "El contenido es privado o requiere iniciar sesión; no se puede analizar sin cookies."
            elif "video unavailable" in lowered or "does not exist" in lowered:
                message = "El video o la lista no existe o no está disponible."
            elif "unsupported url" in lowered:
                message = "yt-dlp no reconoce esta URL de YouTube."
            elif "no supported javascript runtime" in lowered:
                message = "yt-dlp no pudo extraer los formatos por falta de un runtime JavaScript (deno)."
            raise InspectionError(message, code="INSPECTION_FAILED")
        if outcome.captured_truncated:
            raise InspectionError("La respuesta de YouTube es demasiado grande para analizarla.", code="RESPONSE_TOO_LARGE")
        text = outcome.stdout.strip()
        if not text:
            raise InspectionError("yt-dlp no devolvió datos de la lista.", code="EMPTY_RESPONSE")
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            # yt-dlp puede emitir alguna línea extra antes del JSON; se intenta
            # localizar el objeto principal sin aceptar datos arbitrarios.
            start = text.find("{")
            end = text.rfind("}")
            if start >= 0 and end > start:
                try:
                    payload = json.loads(text[start:end + 1])
                except json.JSONDecodeError:
                    payload = None
            else:
                payload = None
        if not isinstance(payload, dict):
            raise InspectionError("La respuesta de yt-dlp no es un JSON válido.", code="INVALID_RESPONSE")
        result = parse_payload(payload, source_url=info.canonical_url, max_entries=max_entries)
        stderr_text = "\n".join(outcome.stderr_tail)
        if "JavaScript runtime" in stderr_text:
            result["warnings"].append(
                "yt-dlp no encontró deno u otro runtime JavaScript compatible; algunas calidades "
                "pueden no aparecer. La inspección y descarga continúan con lo disponible."
            )
        result["kind"] = info.kind
        return result


@dataclass
class InspectionRecord:
    id: str
    url: str
    status: str = "running"
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    result: dict[str, Any] | None = None
    error: dict[str, str] | None = None
    warnings: list[str] = field(default_factory=list)
    cancel_event: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None

    def snapshot(self) -> dict[str, Any]:
        return {
            "inspection_id": self.id,
            "status": self.status,
            "url": self.url,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "result": self.result,
            "error": self.error,
            "warnings": self.warnings,
        }


class InspectionManager:
    def __init__(self, inspector: Inspector | None = None, *, retention_seconds: int = 3600,
                 max_records: int = 50):
        self.inspector = inspector or Inspector()
        self.retention_seconds = retention_seconds
        self.max_records = max_records
        self._lock = threading.RLock()
        self._records: dict[str, InspectionRecord] = {}

    def _cleanup_locked(self) -> None:
        now = time.time()
        stale = [
            key for key, record in self._records.items()
            if record.status in ("completed", "failed", "cancelled")
            and now - record.updated_at > self.retention_seconds
        ]
        for key in stale:
            self._records.pop(key, None)
        if len(self._records) > self.max_records:
            ordered = sorted(self._records.values(), key=lambda record: record.created_at)
            for record in ordered[: max(0, len(self._records) - self.max_records)]:
                if record.status != "running":
                    self._records.pop(record.id, None)

    def start(self, url: str, *, max_entries: int = 500, timeout: float = 120) -> dict[str, Any]:
        # Valida antes de crear el trabajo, para responder rápido a URLs basura.
        validate_youtube_url(url)
        with self._lock:
            self._cleanup_locked()
            inspection_id = uuid.uuid4().hex
            record = InspectionRecord(id=inspection_id, url=url)
            self._records[inspection_id] = record

            def worker() -> None:
                try:
                    result = self.inspector.analyze(
                        url, max_entries=max_entries, timeout=timeout, cancel_event=record.cancel_event,
                    )
                    with self._lock:
                        record.result = result
                        record.warnings = list(result.get("warnings") or [])
                        record.status = "cancelled" if record.cancel_event.is_set() else "completed"
                        record.updated_at = time.time()
                except InspectionCancelled:
                    with self._lock:
                        record.status = "cancelled"
                        record.updated_at = time.time()
                except InspectionError as exc:
                    with self._lock:
                        record.status = "failed"
                        record.error = {"code": exc.code, "message": str(exc)}
                        record.updated_at = time.time()
                except Exception as exc:  # nunca dejar la interfaz colgada
                    logger.exception("Fallo inesperado en inspección")
                    with self._lock:
                        record.status = "failed"
                        record.error = {"code": "INSPECTION_FAILED", "message": f"Error inesperado: {exc}"}
                        record.updated_at = time.time()

            thread = threading.Thread(target=worker, daemon=True, name=f"ytmw-inspect-{inspection_id[:8]}")
            record.thread = thread
            thread.start()
            return record.snapshot()

    def get(self, inspection_id: str) -> dict[str, Any] | None:
        with self._lock:
            record = self._records.get(inspection_id)
            return record.snapshot() if record else None

    def cancel(self, inspection_id: str) -> dict[str, Any] | None:
        with self._lock:
            record = self._records.get(inspection_id)
            if not record:
                return None
            if record.status == "running":
                record.cancel_event.set()
                record.updated_at = time.time()
            return record.snapshot()

    def wait(self, inspection_id: str, timeout: float | None = None) -> dict[str, Any] | None:
        with self._lock:
            record = self._records.get(inspection_id)
        if not record:
            return None
        if record.thread:
            record.thread.join(timeout=timeout)
        return self.get(inspection_id)

    def shutdown(self) -> None:
        with self._lock:
            records = list(self._records.values())
        for record in records:
            record.cancel_event.set()
        for record in records:
            if record.thread and record.thread.is_alive():
                record.thread.join(timeout=3)

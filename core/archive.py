# -*- coding: utf-8 -*-
"""Historial persistente de salidas validadas y detección de duplicados.

No se usa únicamente el ID de YouTube: el registro distingue formato, firma de
parámetros, destino y ruta final. Solo se registra un archivo después de haberlo
validado y publicado; un registro con el archivo desaparecido no bloquea una
nueva descarga.
"""

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from typing import Any, Iterable

from . import atomic_write_json, data_dir, load_json, utc_now

logger = logging.getLogger("ytmusic_web.archive")

MAX_RECORDS = 5000


class ArchiveStore:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else data_dir() / "downloads.json"
        self._lock = threading.RLock()
        self._records: list[dict[str, Any]] = []
        raw = load_json(self.path, {"version": 1, "records": []})
        if isinstance(raw, dict) and isinstance(raw.get("records"), list):
            self._records = [record for record in raw["records"] if isinstance(record, dict)]
        elif isinstance(raw, list):
            self._records = [record for record in raw if isinstance(record, dict)]
        self._trim()

    def _trim(self) -> None:
        if len(self._records) > MAX_RECORDS:
            self._records = self._records[-MAX_RECORDS:]

    def _save_locked(self) -> None:
        self._trim()
        atomic_write_json(self.path, {"version": 1, "records": self._records})

    def records(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(item) for item in self._records[-max(1, limit):]][::-1]

    def add(
        self,
        *,
        source_id: str,
        kind: str,
        signature: str,
        destination: str,
        path: str,
        size: int,
        title: str = "",
        job_id: str = "",
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        record = {
            "source_id": source_id,
            "kind": kind,
            "signature": signature,
            "destination": os.path.abspath(destination),
            "path": os.path.abspath(path),
            "size": int(size),
            "title": title,
            "job_id": job_id,
            "validated": True,
            "created_at": utc_now(),
            "details": details or {},
        }
        with self._lock:
            # Reemplaza un registro idéntico previo en lugar de acumular ruido.
            self._records = [
                old for old in self._records
                if not (
                    old.get("source_id") == source_id
                    and old.get("kind") == kind
                    and old.get("signature") == signature
                    and old.get("path") == record["path"]
                )
            ]
            self._records.append(record)
            try:
                self._save_locked()
            except OSError:
                logger.exception("No se pudo guardar el historial de descargas")
            return dict(record)

    def find(
        self,
        source_id: str,
        signature: str,
        destination: str,
        kind: str | None = None,
    ) -> dict[str, Any] | None:
        """Devuelve un registro válido cuyo archivo siga existiendo."""
        destination = os.path.abspath(destination)
        with self._lock:
            candidates = list(reversed(self._records))
        for record in candidates:
            if record.get("source_id") != source_id:
                continue
            if record.get("signature") != signature:
                continue
            if os.path.abspath(str(record.get("destination", ""))) != destination:
                continue
            if kind is not None and record.get("kind") != kind:
                continue
            path = str(record.get("path") or "")
            try:
                if path and os.path.isfile(path) and os.path.getsize(path) > 0:
                    return dict(record)
            except OSError:
                continue
        return None

    def find_by_path(self, path: str) -> dict[str, Any] | None:
        target = os.path.abspath(path)
        with self._lock:
            for record in reversed(self._records):
                if os.path.abspath(str(record.get("path", ""))) == target:
                    return dict(record)
        return None

    def remove(self, path: str) -> None:
        target = os.path.abspath(path)
        with self._lock:
            before = len(self._records)
            self._records = [
                record for record in self._records
                if os.path.abspath(str(record.get("path", ""))) != target
            ]
            if len(self._records) != before:
                try:
                    self._save_locked()
                except OSError:
                    logger.exception("No se pudo actualizar el historial de descargas")

    def stats(self) -> dict[str, Any]:
        with self._lock:
            records = list(self._records)
        existing = [record for record in records if _is_file(record.get("path"))]
        return {
            "records": len(records),
            "existing_files": len(existing),
            "total_bytes": sum(int(record.get("size") or 0) for record in existing),
            "path": str(self.path),
        }


def _is_file(value: object) -> bool:
    try:
        return bool(value) and os.path.isfile(str(value))
    except OSError:
        return False


def normalize_expected_kinds(mode: str, video: dict[str, Any]) -> list[str]:
    if mode == "audio":
        return ["audio"]
    if video.get("container") == "avi":
        kinds = ["avi"]
        if video.get("also_mp3"):
            kinds.append("mp3")
        if video.get("keep_original"):
            kinds.append("original")
        return kinds
    if video.get("container") == "mp4":
        kinds = ["mp4"]
        if video.get("also_mp3"):
            kinds.append("mp3")
        return kinds
    return []


def signature_for(kind: str, config: dict[str, Any]) -> str:
    audio = config.get("audio") or {}
    video = config.get("video") or {}
    if kind in ("audio", "mp3"):
        if kind == "mp3":
            fmt = "mp3"
        else:
            fmt = str(audio.get("format", "mp3"))
        return ":".join([
            "audio",
            fmt,
            str(audio.get("quality", "320k")),
            str(audio.get("sample_rate", "auto")),
            str(audio.get("channels", "auto")),
            "cover" if audio.get("cover") else "nocover",
        ])
    if kind == "avi":
        return ":".join([
            "avi", str(video.get("max_height", 720)), str(video.get("max_fps", "auto")),
            str(video.get("quality", 4)), str(video.get("audio_bitrate", "192k")),
        ])
    if kind == "mp4":
        return ":".join([
            "mp4", str(video.get("max_height", 720)), str(video.get("max_fps", "auto")),
            "copy" if not video.get("allow_transcode") else "auto",
        ])
    if kind == "original":
        return "video:original:mp4"
    return kind


def filter_existing(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return [record for record in records if _is_file(record.get("path"))]

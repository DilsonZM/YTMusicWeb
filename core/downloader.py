# -*- coding: utf-8 -*-
"""Descarga de fuentes con yt-dlp, con progreso estructurado y cancelación."""

from __future__ import annotations

import json
import logging
import os
import shutil
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from .process_runner import ProcessOutcome, run

logger = logging.getLogger("ytmusic_web.downloader")

YTDLP = shutil.which("yt-dlp") or "yt-dlp"

PROGRESS_PREFIX = "__YTMWEB_PROGRESS__"
FILE_PREFIX = "__YTMWEB_FILE__"
_PROGRESS_TEMPLATE = (
    "download:" + PROGRESS_PREFIX + "\t"
    "%(progress.status)s\t%(progress.downloaded_bytes)s\t%(progress.total_bytes)s\t"
    "%(progress.total_bytes_estimate)s\t%(progress.speed)s\t%(progress.eta)s"
)


class DownloadError(RuntimeError):
    def __init__(self, message: str, *, code: str = "DOWNLOAD_FAILED", detail: str = "",
                 retriable: bool = False):
        super().__init__(message)
        self.code = code
        self.detail = detail
        self.retriable = retriable


class DownloadCancelled(Exception):
    pass


@dataclass
class DownloadProgress:
    status: str = ""
    downloaded_bytes: int | None = None
    total_bytes: int | None = None
    speed: float | None = None
    eta: float | None = None
    percent: float | None = None


@dataclass
class DownloadResult:
    source_path: str
    info_path: str | None
    info: dict[str, Any]
    thumbnail: str | None
    duration: float | None
    warnings: list[str] = field(default_factory=list)
    format_id: str = ""


ProgressHandler = Callable[[DownloadProgress], None]
LogHandler = Callable[[str], None]


def _number(value: object) -> float | None:
    try:
        number = float(str(value))
        if number != number or number < 0:  # NaN o negativo
            return None
        return number
    except (TypeError, ValueError):
        return None


def parse_progress_line(line: str) -> DownloadProgress | None:
    if not line.startswith(PROGRESS_PREFIX):
        return None
    parts = line.split("\t")
    if len(parts) < 7:
        return None
    status = parts[1].strip()
    downloaded = _number(parts[2])
    total = _number(parts[3]) or _number(parts[4])
    speed = _number(parts[5])
    eta = _number(parts[6])
    percent = None
    if total and downloaded is not None and total > 0:
        percent = max(0.0, min(100.0, downloaded / total * 100.0))
    if status == "finished" and percent is None:
        percent = 100.0
    return DownloadProgress(
        status=status,
        downloaded_bytes=int(downloaded) if downloaded is not None else None,
        total_bytes=int(total) if total is not None else None,
        speed=speed,
        eta=eta,
        percent=percent,
    )


def format_selector(mode: str, video: dict[str, Any]) -> str:
    height = int(video.get("max_height", 720))
    max_fps = video.get("max_fps", "auto")
    try:
        fps = int(max_fps) if max_fps not in (None, "auto") else 0
    except (TypeError, ValueError):
        fps = 0
    fps_filter = f"[fps<={fps}]" if fps else ""
    base_v = f"bv*[height<={height}]{fps_filter}"
    base_v_any = f"bv*[height<={height}]"
    if mode == "audio":
        return "bestaudio/best"
    container = video.get("container", "avi")
    prefer_original = bool(video.get("keep_original")) or container == "mp4"
    if prefer_original:
        return "/".join([
            f"{base_v}[ext=mp4][vcodec^=avc1]+ba[ext=m4a]",
            f"{base_v_any}[ext=mp4][vcodec^=avc1]+ba[ext=m4a]",
            f"{base_v}[ext=mp4]+ba[ext=m4a]",
            f"{base_v_any}[ext=mp4]+ba[ext=m4a]",
            f"{base_v}+ba",
            f"{base_v_any}+ba",
            f"b[height<={height}]",
            "b",
        ])
    return "/".join([
        f"{base_v}+ba",
        f"{base_v_any}+ba",
        f"b[height<={height}]{fps_filter}",
        f"b[height<={height}]",
        "b",
    ])


def build_command(
    url: str,
    workdir: str,
    *,
    mode: str,
    video: dict[str, Any],
    want_thumbnail: bool,
    extra_attempt: bool = False,
) -> list[str]:
    template = os.path.join(workdir.replace("%", "%%"), "source.%(ext)s")
    cmd = [
        YTDLP,
        "--ignore-config",
        "--no-playlist",
        "--newline",
        "--no-mtime",
        "--no-overwrites",
        "--continue",
        "--write-info-json",
        "--no-write-playlist-metafiles",
        "-f", format_selector(mode, video),
        "-o", template,
        "--print", "after_move:" + FILE_PREFIX + "\t%(filepath)s",
        "--progress-template", _PROGRESS_TEMPLATE,
        "--retries", "4" if extra_attempt else "3",
        "--fragment-retries", "4" if extra_attempt else "3",
        "--socket-timeout", "25",
        "--no-cache-dir",
    ]
    if want_thumbnail:
        cmd += ["--write-thumbnail", "--convert-thumbnails", "jpg"]
    cmd.append(url)
    return cmd


def _classify_failure(text: str) -> tuple[str, str, bool]:
    lowered = text.lower()
    if "private video" in lowered or "sign in to confirm your age" in lowered or "age-restricted" in lowered:
        return "PRIVATE_OR_AGE", "El video es privado o tiene restricción de edad.", False
    if "video unavailable" in lowered or "this video is unavailable" in lowered or "removed" in lowered:
        return "UNAVAILABLE", "El video no está disponible (privado, eliminado o restringido).", False
    if "requested format is not available" in lowered:
        return "FORMAT_UNAVAILABLE", "No hay un formato compatible para la calidad solicitada.", False
    if "unsupported url" in lowered or "is not a valid url" in lowered:
        return "INVALID_URL", "La URL no es válida para yt-dlp.", False
    if "permission denied" in lowered:
        return "PERMISSION_DENIED", "No hay permisos para escribir en el destino.", False
    if "no space left" in lowered:
        return "INSUFFICIENT_STORAGE", "No queda espacio suficiente en el destino.", False
    if any(token in lowered for token in (
        "timed out", "timeout", "temporary failure", "connection reset", "connection refused",
        "network is unreachable", "incompleteread", "http error 5", "http error 429",
        "fragment", "unable to download", "remote end closed",
    )):
        return "NETWORK", "Error de red o del servidor de YouTube al descargar.", True
    if "http error 403" in lowered or "sign in to confirm you" in lowered:
        return "BOT_CHECK", "YouTube pidió verificación adicional; se recomienda actualizar yt-dlp o usar el CLI con cookies.", False
    return "DOWNLOAD_FAILED", "yt-dlp no pudo descargar el video.", False


def _find_result_files(workdir: str, marker_paths: list[str]) -> tuple[str | None, str | None, str | None]:
    source_path = None
    for candidate in reversed(marker_paths):
        if os.path.isfile(candidate) and not candidate.endswith(".info.json"):
            source_path = candidate
            break
    files = []
    try:
        for entry in os.scandir(workdir):
            if not entry.is_file():
                continue
            if entry.name.endswith((".info.json", ".part", ".ytdl")):
                continue
            if entry.name.endswith((".jpg", ".jpeg", ".png", ".webp")):
                continue
            files.append(entry.path)
    except OSError:
        files = []
    if source_path is None and files:
        files.sort(key=lambda item: os.path.getmtime(item), reverse=True)
        source_path = files[0]
    info_path = None
    thumb = None
    for entry in os.scandir(workdir):
        if not entry.is_file():
            continue
        if entry.name.endswith(".info.json"):
            info_path = entry.path
        if entry.name.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
            thumb = entry.path
    return source_path, info_path, thumb


class Downloader:
    def __init__(self, executable: str | None = None):
        self.executable = executable or YTDLP

    def download(
        self,
        url: str,
        workdir: str,
        *,
        mode: str,
        video: dict[str, Any],
        want_thumbnail: bool,
        cancel_event: threading.Event | None = None,
        on_progress: ProgressHandler | None = None,
        on_log: LogHandler | None = None,
        attempts: int = 2,
    ) -> DownloadResult:
        last_error: DownloadError | None = None
        for attempt in range(1, max(1, attempts) + 1):
            if cancel_event is not None and cancel_event.is_set():
                raise DownloadCancelled()
            if attempt > 1 and on_log:
                on_log(f"Reintentando descarga ({attempt}/{attempts}) tras un error transitorio…")
            try:
                return self._download_once(
                    url, workdir, mode=mode, video=video, want_thumbnail=want_thumbnail,
                    cancel_event=cancel_event, on_progress=on_progress, on_log=on_log,
                    extra_attempt=attempt > 1,
                )
            except DownloadCancelled:
                raise
            except DownloadError as exc:
                last_error = exc
                if not exc.retriable or attempt >= attempts:
                    raise
                # Espera cancelable antes del siguiente intento.
                end = time.monotonic() + 1.5
                while time.monotonic() < end:
                    if cancel_event is not None and cancel_event.is_set():
                        raise DownloadCancelled()
                    time.sleep(0.1)
        assert last_error is not None
        raise last_error

    def _download_once(
        self,
        url: str,
        workdir: str,
        *,
        mode: str,
        video: dict[str, Any],
        want_thumbnail: bool,
        cancel_event,
        on_progress: ProgressHandler | None,
        on_log: LogHandler | None,
        extra_attempt: bool,
    ) -> DownloadResult:
        os.makedirs(workdir, exist_ok=True)
        cmd = build_command(
            url, workdir, mode=mode, video=video, want_thumbnail=want_thumbnail,
            extra_attempt=extra_attempt,
        )
        cmd[0] = self.executable
        marker_paths: list[str] = []
        warning_lines: list[str] = []
        stderr_lines: list[str] = []

        def stdout_callback(line: str) -> None:
            if line.startswith(FILE_PREFIX):
                path = line[len(FILE_PREFIX):].lstrip("\t ").strip()
                if path:
                    marker_paths.append(path)
                return
            progress = parse_progress_line(line)
            if progress is not None:
                if on_progress is not None:
                    on_progress(progress)
                return
            if line.strip() and "Deleting original file" not in line:
                if on_log is not None:
                    on_log(line[:2000])

        def stderr_callback(line: str) -> None:
            text = line.strip()
            if not text:
                return
            stderr_lines.append(text)
            if text.upper().startswith("WARNING"):
                warning_lines.append(text[:500])
            if on_log is not None:
                on_log(text[:2000])

        outcome: ProcessOutcome = run(
            cmd,
            on_stdout=stdout_callback,
            on_stderr=stderr_callback,
            cancel_event=cancel_event,
            timeout=None,
        )
        if outcome.cancelled:
            raise DownloadCancelled()
        if not outcome.ok:
            detail = "\n".join(stderr_lines[-25:]) or outcome.error_text
            code, message, retriable = _classify_failure(detail)
            raise DownloadError(message, code=code, detail=detail[:8000], retriable=retriable)

        source_path, info_path, thumbnail = _find_result_files(workdir, marker_paths)
        if not source_path or not os.path.isfile(source_path) or os.path.getsize(source_path) <= 0:
            raise DownloadError(
                "yt-dlp terminó sin un archivo de origen utilizable.",
                code="NO_FILE",
                detail="\n".join(stderr_lines[-20:]),
                retriable=True,
            )
        info: dict[str, Any] = {}
        if info_path and os.path.isfile(info_path):
            try:
                with open(info_path, "r", encoding="utf-8") as handle:
                    info = json.load(handle)
            except (OSError, json.JSONDecodeError):
                info = {}
        duration = None
        try:
            duration = float(info.get("duration")) if info.get("duration") is not None else None
        except (TypeError, ValueError):
            duration = None
        if duration is None:
            # yt-dlp no siempre incluye duración en info; se obtiene del archivo.
            try:
                from .converter import media_duration, probe_media

                duration = media_duration(probe_media(source_path))
            except Exception:
                duration = None
        warnings = []
        for line in warning_lines:
            if "JavaScript runtime" in line:
                warnings.append(
                    "yt-dlp no encontró un runtime JavaScript compatible (deno); algunas calidades "
                    "pueden faltar. La descarga continúa con los formatos disponibles."
                )
            elif "n challenge" in line or "challenge" in line.lower():
                warnings.append("YouTube no pudo resolver un reto de formatos; se usaron los formatos disponibles.")
            else:
                warnings.append(line)
        # Conserva un máximo razonable y elimina duplicados.
        warnings = list(dict.fromkeys(warnings))[:8]
        return DownloadResult(
            source_path=source_path,
            info_path=info_path,
            info=info,
            thumbnail=thumbnail,
            duration=duration,
            warnings=warnings,
            format_id=str(info.get("format_id") or ""),
        )


def ytdlp_version() -> str | None:
    try:
        outcome = run([YTDLP, "--version"], timeout=8, capture_stdout=True, max_capture=65536)
        return outcome.stdout.strip().splitlines()[0] if outcome.ok and outcome.stdout.strip() else None
    except (OSError, ValueError):
        return None

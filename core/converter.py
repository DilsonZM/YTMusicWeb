# -*- coding: utf-8 -*-
"""Inspección técnica y conversión multimedia con FFmpeg/FFprobe.

Todas las órdenes se construyen como listas de argumentos, sin shell. Las
conversiones informan progreso real mediante ``-progress pipe:1``.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
from dataclasses import dataclass, field
from typing import Any, Callable

from .process_runner import ProcessOutcome, run

logger = logging.getLogger("ytmusic_web.converter")

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"

ProgressCallback = Callable[["FfmpegProgress"], None]
LogCallback = Callable[[str], None]

_VIDEO_MAX_WIDTH = {240: 426, 360: 640, 480: 854, 720: 1280, 1080: 1920}
_OPUS_BITRATE = {"320k": "192k", "256k": "160k", "192k": "128k", "128k": "96k"}


class MediaError(RuntimeError):
    def __init__(self, message: str, *, code: str = "MEDIA_ERROR", detail: str = "", retriable: bool = False):
        super().__init__(message)
        self.code = code
        self.detail = detail
        self.retriable = retriable


class ConversionCancelled(Exception):
    pass


@dataclass
class FfmpegProgress:
    fraction: float | None = None
    processed_seconds: float | None = None
    speed: float | None = None
    eta_seconds: float | None = None
    done: bool = False


@dataclass
class ConversionResult:
    path: str
    info: dict[str, Any]
    duration: float | None = None
    warnings: list[str] = field(default_factory=list)
    method: str = ""


def binary_available(path: str) -> bool:
    return bool(shutil.which(path)) if os.path.sep not in path else os.access(path, os.X_OK)


def probe_media(path: str, *, timeout: float = 30.0) -> dict[str, Any]:
    if not os.path.isfile(path):
        raise MediaError("El archivo multimedia no existe.", code="FILE_MISSING")
    outcome: ProcessOutcome = run(
        [FFPROBE, "-v", "error", "-show_format", "-show_streams", "-of", "json", path],
        timeout=timeout,
        capture_stdout=True,
        max_capture=8 * 1024 * 1024,
    )
    if not outcome.ok:
        raise MediaError(
            "FFprobe no pudo leer el archivo.",
            code="PROBE_FAILED",
            detail=outcome.error_text,
        )
    try:
        data = json.loads(outcome.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise MediaError("FFprobe devolvió JSON inválido.", code="PROBE_FAILED", detail=str(exc))
    if not isinstance(data, dict):
        raise MediaError("FFprobe devolvió un formato inesperado.", code="PROBE_FAILED")
    return data


def first_stream(info: dict[str, Any], codec_type: str) -> dict[str, Any] | None:
    for stream in info.get("streams") or []:
        if stream.get("codec_type") == codec_type and not (stream.get("disposition") or {}).get("attached_pic"):
            return stream
    return None


def media_duration(info: dict[str, Any]) -> float | None:
    for source in (info.get("format") or {}, first_stream(info, "video") or {}, first_stream(info, "audio") or {}):
        value = source.get("duration")
        try:
            number = float(value)
            if number > 0:
                return number
        except (TypeError, ValueError):
            continue
    return None


def parse_fps(value: object) -> float | None:
    if value is None:
        return None
    text = str(value)
    try:
        if "/" in text:
            numerator, denominator = text.split("/", 1)
            den = float(denominator)
            return float(numerator) / den if den else None
        number = float(text)
        return number if number > 0 else None
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def source_fps(info: dict[str, Any]) -> float | None:
    video = first_stream(info, "video")
    if not video:
        return None
    return parse_fps(video.get("avg_frame_rate")) or parse_fps(video.get("r_frame_rate"))


def _even_down(value: float) -> int:
    number = max(2, int(value))
    return max(2, (number // 2) * 2)


def compute_scale(width: int, height: int, max_height: int) -> tuple[int, int] | None:
    """Calcula un escalado sin ampliar y con dimensiones pares.

    Devuelve ``None`` si no hace falta filtro (dimensiones ya válidas).
    """
    if width <= 0 or height <= 0:
        return None
    max_w = _VIDEO_MAX_WIDTH.get(int(max_height), 1280)
    max_h = int(max_height)
    if width <= max_w and height <= max_h and width % 2 == 0 and height % 2 == 0:
        return None
    factor = min(1.0, max_w / float(width), max_h / float(height))
    new_w = _even_down(width * factor)
    new_h = _even_down(height * factor)
    if new_w == width and new_h == height:
        return None
    return new_w, new_h


def avi_filters(info: dict[str, Any], max_height: int, max_fps: object) -> tuple[list[str], list[str]]:
    warnings: list[str] = []
    filters: list[str] = []
    video = first_stream(info, "video")
    if not video:
        raise MediaError("La fuente no contiene pista de video.", code="NO_VIDEO")
    width = int(video.get("width") or 0)
    height = int(video.get("height") or 0)
    scaled = compute_scale(width, height, max_height)
    if scaled:
        filters.append(f"scale={scaled[0]}:{scaled[1]}:flags=lanczos")
        if width > scaled[0] or height > scaled[1]:
            warnings.append(f"Video reescalado de {width}×{height} a {scaled[0]}×{scaled[1]}.")
    fps = source_fps(info)
    if max_fps not in (None, "auto", 0):
        try:
            limit = float(max_fps)
        except (TypeError, ValueError):
            limit = 0
        if limit > 0 and fps and fps > limit + 0.01:
            filters.append(f"fps={int(limit)}")
            warnings.append(f"FPS limitados de {fps:.2f} a {int(limit)}.")
    return filters, warnings


def build_audio_command(source: str, destination: str, audio: dict[str, Any]) -> list[str]:
    fmt = audio.get("format", "mp3")
    if fmt == "best":
        raise MediaError("El formato original no requiere conversión de audio.", code="INVALID_FORMAT")
    cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", source,
           "-map", "0:a:0", "-vn", "-sn", "-dn", "-map_metadata", "-1", "-map_chapters", "-1"]
    quality = str(audio.get("quality") or "320k")
    if fmt == "mp3":
        cmd += ["-c:a", "libmp3lame"]
        if quality.startswith("vbr-"):
            try:
                level = max(0, min(9, int(quality.split("-", 1)[1])))
            except (IndexError, ValueError):
                level = 2
            cmd += ["-q:a", str(level)]
        else:
            cmd += ["-b:a", quality]
    elif fmt == "m4a":
        cmd += ["-c:a", "aac", "-b:a", quality if quality.endswith("k") else "256k",
                "-movflags", "+faststart"]
    elif fmt == "opus":
        bitrate = _OPUS_BITRATE.get(quality, "160k")
        cmd += ["-c:a", "libopus", "-b:a", bitrate, "-ar", "48000"]
    elif fmt == "flac":
        cmd += ["-c:a", "flac", "-compression_level", "5"]
    else:
        raise MediaError(f"Formato de audio no soportado: {fmt}", code="INVALID_FORMAT")
    sample_rate = audio.get("sample_rate", "auto")
    channels = audio.get("channels", "auto")
    if fmt != "opus":
        if sample_rate not in (None, "auto"):
            cmd += ["-ar", str(int(sample_rate))]
        if channels not in (None, "auto"):
            cmd += ["-ac", str(int(channels))]
    else:
        if channels not in (None, "auto"):
            cmd += ["-ac", str(int(channels))]
    cmd += [destination]
    return cmd


def build_avi_command(source: str, destination: str, info: dict[str, Any], video: dict[str, Any],
                      meta: dict[str, str]) -> tuple[list[str], list[str]]:
    video_stream = first_stream(info, "video")
    audio_stream = first_stream(info, "audio")
    if not video_stream:
        raise MediaError("La fuente no contiene video.", code="NO_VIDEO")
    if not audio_stream:
        raise MediaError("La fuente no contiene audio; no se puede crear el AVI para el estéreo.", code="NO_AUDIO")
    filters, warnings = avi_filters(info, int(video.get("max_height", 720)), video.get("max_fps", 30))
    quality = int(video.get("quality", 4))
    quality = max(1, min(10, quality))
    audio_bitrate = str(video.get("audio_bitrate", "192k"))
    cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", source,
           "-map", "0:v:0", "-map", "0:a:0", "-sn", "-dn"]
    if filters:
        cmd += ["-vf", ",".join(filters), "-fps_mode", "cfr"]
    cmd += [
        "-c:v", "mpeg4", "-vtag", "XVID", "-pix_fmt", "yuv420p",
        "-q:v", str(quality),
        "-c:a", "libmp3lame", "-b:a", audio_bitrate, "-ar", "44100", "-ac", "2",
        "-metadata", "encoder=YTMusic Web",
    ]
    for key, value in meta.items():
        if value:
            cmd += ["-metadata", f"{key}={value}"]
    cmd += [destination]
    return cmd, warnings


def mp4_compatible(info: dict[str, Any]) -> bool:
    video = first_stream(info, "video")
    audio = first_stream(info, "audio")
    if not video or not audio:
        return False
    vcodec = str(video.get("codec_name") or "")
    acodec = str(audio.get("codec_name") or "")
    return vcodec == "h264" and acodec == "aac"


_encoder_cache: dict[str, bool] | None = None


def encoder_available(name: str) -> bool:
    global _encoder_cache
    if _encoder_cache is None:
        _encoder_cache = {}
        try:
            outcome = run([FFMPEG, "-hide_banner", "-encoders"], timeout=10, capture_stdout=True,
                          max_capture=4 * 1024 * 1024)
            for line in outcome.stdout.splitlines():
                match = re.match(r"^\s*V[\.\w]*\s+(\S+)\s", line)
                if match:
                    _encoder_cache[match.group(1)] = True
        except (OSError, ValueError):
            pass
    return name in _encoder_cache


def build_mp4_command(source: str, destination: str, info: dict[str, Any], video: dict[str, Any],
                      meta: dict[str, str], *, transcode: bool) -> tuple[list[str], list[str]]:
    video_stream = first_stream(info, "video")
    audio_stream = first_stream(info, "audio")
    if not video_stream or not audio_stream:
        raise MediaError("La fuente no contiene video y audio completos.", code="NO_STREAMS")
    warnings: list[str] = []
    cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", source,
           "-map", "0:v:0", "-map", "0:a:0", "-sn", "-dn"]
    if transcode:
        filters, filter_warnings = avi_filters(info, int(video.get("max_height", 720)),
                                               video.get("max_fps", "auto"))
        warnings.extend(filter_warnings)
        if filters:
            cmd += ["-vf", ",".join(filters), "-fps_mode", "cfr"]
        cmd += ["-pix_fmt", "yuv420p"]
        if encoder_available("libx264"):
            cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "20"]
        elif encoder_available("libopenh264"):
            bitrate = {240: "500k", 360: "900k", 480: "1500k", 720: "2600k", 1080: "4500k"}.get(
                int(video.get("max_height", 720)), "2600k")
            cmd += ["-c:v", "libopenh264", "-b:v", bitrate]
            warnings.append("Se usa libopenh264 (libx264 no está disponible).")
        else:
            raise MediaError(
                "No hay codificador H.264 disponible para recodificar a MP4.",
                code="ENCODER_MISSING",
            )
        cmd += ["-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2"]
        method = "transcode"
    else:
        cmd += ["-c:v", "copy", "-c:a", "copy"]
        method = "copy"
    cmd += ["-movflags", "+faststart", "-metadata", "encoder=YTMusic Web"]
    for key, value in meta.items():
        if value:
            cmd += ["-metadata", f"{key}={value}"]
    cmd += [destination]
    return cmd, warnings


def _parse_ffmpeg_progress(line: str, duration: float | None, state: dict[str, Any]) -> FfmpegProgress | None:
    if "=" not in line:
        return None
    key, value = line.split("=", 1)
    key = key.strip()
    value = value.strip()
    if key in ("out_time_us", "out_time_ms"):
        try:
            processed = int(value) / 1_000_000.0
            state["processed"] = processed
        except ValueError:
            pass
    elif key == "speed":
        match = re.match(r"([0-9.]+)x", value)
        if match:
            try:
                state["speed"] = float(match.group(1))
            except ValueError:
                pass
    elif key == "progress":
        done = value == "end"
        processed = state.get("processed")
        speed = state.get("speed")
        fraction = None
        eta = None
        if duration and isinstance(processed, (int, float)) and duration > 0:
            fraction = max(0.0, min(1.0, float(processed) / duration))
            if isinstance(speed, (int, float)) and speed > 0 and not done:
                eta = max(0.0, (duration - float(processed)) / float(speed))
            if done:
                fraction = 1.0
                eta = 0.0
        return FfmpegProgress(
            fraction=fraction,
            processed_seconds=float(processed) if isinstance(processed, (int, float)) else None,
            speed=float(speed) if isinstance(speed, (int, float)) else None,
            eta_seconds=eta,
            done=done,
        )
    return None


def run_ffmpeg(
    cmd: list[str],
    *,
    duration: float | None,
    cancel_event,
    on_progress: ProgressCallback | None,
    on_log: LogCallback | None,
) -> None:
    state: dict[str, Any] = {}
    last_fraction = [-1.0]

    def stdout_callback(line: str) -> None:
        progress = _parse_ffmpeg_progress(line, duration, state)
        if progress is not None and on_progress is not None:
            if progress.fraction is not None:
                if progress.fraction + 0.001 < last_fraction[0] and not progress.done:
                    return
                last_fraction[0] = progress.fraction
            on_progress(progress)

    def stderr_callback(line: str) -> None:
        text = line.strip()
        if text and on_log is not None:
            on_log(text[:2000])

    cmd = list(cmd)
    if "-progress" not in cmd:
        # Debe ir antes del nombre de salida para que no se interprete como
        # una opción del siguiente archivo (no hay ninguno).
        if cmd:
            cmd = cmd[:-1] + ["-progress", "pipe:1", "-nostats", cmd[-1]]
        else:
            cmd += ["-progress", "pipe:1", "-nostats"]
    outcome = run(
        cmd,
        on_stdout=stdout_callback,
        on_stderr=stderr_callback,
        cancel_event=cancel_event,
        timeout=None,
    )
    if outcome.cancelled:
        raise ConversionCancelled()
    if outcome.timed_out:
        raise MediaError("FFmpeg superó el tiempo máximo.", code="CONVERSION_TIMEOUT", retriable=True)
    if not outcome.ok:
        raise MediaError(
            "FFmpeg no pudo completar la conversión.",
            code="CONVERSION_FAILED",
            detail=outcome.error_text,
        )


def encode_audio(
    source: str,
    destination: str,
    audio: dict[str, Any],
    *,
    source_info: dict[str, Any] | None = None,
    cancel_event=None,
    on_progress: ProgressCallback | None = None,
    on_log: LogCallback | None = None,
) -> ConversionResult:
    info = source_info or probe_media(source)
    duration = media_duration(info)
    cmd = build_audio_command(source, destination, audio)
    run_ffmpeg(cmd, duration=duration, cancel_event=cancel_event, on_progress=on_progress, on_log=on_log)
    if not os.path.isfile(destination) or os.path.getsize(destination) <= 0:
        raise MediaError("FFmpeg no generó el archivo de audio.", code="EMPTY_OUTPUT")
    destination_info = probe_media(destination)
    return ConversionResult(
        path=destination,
        info=destination_info,
        duration=media_duration(destination_info),
        method=f"encode:{audio.get('format', 'mp3')}",
    )


def convert_avi(
    source: str,
    destination: str,
    video: dict[str, Any],
    meta: dict[str, str],
    *,
    source_info: dict[str, Any] | None = None,
    cancel_event=None,
    on_progress: ProgressCallback | None = None,
    on_log: LogCallback | None = None,
) -> ConversionResult:
    info = source_info or probe_media(source)
    cmd, warnings = build_avi_command(source, destination, info, video, meta)
    duration = media_duration(info)
    run_ffmpeg(cmd, duration=duration, cancel_event=cancel_event, on_progress=on_progress, on_log=on_log)
    if not os.path.isfile(destination) or os.path.getsize(destination) <= 0:
        raise MediaError("FFmpeg no generó el AVI.", code="EMPTY_OUTPUT")
    destination_info = probe_media(destination)
    return ConversionResult(
        path=destination,
        info=destination_info,
        duration=media_duration(destination_info),
        warnings=warnings,
        method="avi",
    )


def convert_mp4(
    source: str,
    destination: str,
    video: dict[str, Any],
    meta: dict[str, str],
    *,
    source_info: dict[str, Any] | None = None,
    cancel_event=None,
    on_progress: ProgressCallback | None = None,
    on_log: LogCallback | None = None,
) -> ConversionResult:
    info = source_info or probe_media(source)
    compatible = mp4_compatible(info)
    if not compatible and not video.get("allow_transcode"):
        raise MediaError(
            "La fuente no es H.264/AAC y no se autorizó recodificar a MP4. "
            "Elige AVI para recodificar o activa la conversión explícita a MP4.",
            code="MP4_INCOMPATIBLE",
        )
    cmd, warnings = build_mp4_command(
        source, destination, info, video, meta, transcode=not compatible,
    )
    duration = media_duration(info)
    run_ffmpeg(cmd, duration=duration, cancel_event=cancel_event, on_progress=on_progress, on_log=on_log)
    if not os.path.isfile(destination) or os.path.getsize(destination) <= 0:
        raise MediaError("FFmpeg no generó el MP4.", code="EMPTY_OUTPUT")
    destination_info = probe_media(destination)
    return ConversionResult(
        path=destination,
        info=destination_info,
        duration=media_duration(destination_info),
        warnings=warnings + (["MP4 recodificado explícitamente a H.264/AAC."] if not compatible else []),
        method="mp4_copy" if compatible else "mp4_transcode",
    )

# -*- coding: utf-8 -*-
"""Validación técnica de las salidas antes de publicarlas como exitosas."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

from .converter import first_stream, media_duration, probe_media, source_fps


@dataclass
class ValidationResult:
    ok: bool
    kind: str
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)
    cover_embedded: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "kind": self.kind,
            "errors": self.errors,
            "warnings": self.warnings,
            "details": self.details,
            "cover_embedded": self.cover_embedded,
        }


def _number(value: object) -> float | None:
    try:
        number = float(value)
        return number if number >= 0 else None
    except (TypeError, ValueError):
        return None


def _bitrate_kbps(value: object) -> float | None:
    number = _number(value)
    return number / 1000.0 if number is not None else None


def _expected_kbps(quality: str) -> float | None:
    if quality.startswith("vbr-"):
        return None
    if quality.endswith("k") and quality[:-1].isdigit():
        return float(quality[:-1])
    return None


def _tags(info: dict[str, Any]) -> dict[str, str]:
    tags: dict[str, str] = {}
    # Distintos contenedores colocan los comentarios en format o en el stream
    # (Ogg/Opus suele usar los tags del stream).
    for source in [info.get("format") or {}, *(info.get("streams") or [])]:
        raw = source.get("tags") or {}
        if not isinstance(raw, dict):
            continue
        for key, value in raw.items():
            if value is not None and str(key).lower() not in tags:
                tags[str(key).lower()] = str(value)
    return tags


def _cover_streams(info: dict[str, Any]) -> list[dict[str, Any]]:
    result = []
    for stream in info.get("streams") or []:
        disposition = stream.get("disposition") or {}
        if disposition.get("attached_pic") == 1:
            result.append(stream)
    return result


def _has_id3v23(path: str) -> tuple[bool, bool]:
    """Devuelve (ID3v2.3 presente, ID3v1 presente) leyendo cabeceras binarias."""
    id3v23 = False
    id3v1 = False
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as handle:
            header = handle.read(10)
            if len(header) >= 4 and header[:3] == b"ID3":
                id3v23 = header[3] == 3
            if size >= 128:
                handle.seek(-128, os.SEEK_END)
                id3v1 = handle.read(3) == b"TAG"
    except OSError:
        return False, False
    return id3v23, id3v1


def validate_audio(path: str, expected: dict[str, Any]) -> ValidationResult:
    fmt = str(expected.get("format") or "mp3")
    errors: list[str] = []
    warnings: list[str] = []
    try:
        info = probe_media(path)
    except Exception as exc:
        return ValidationResult(False, "audio", [f"No se pudo validar con FFprobe: {exc}"])
    audio = first_stream(info, "audio")
    duration = media_duration(info)
    size = os.path.getsize(path) if os.path.isfile(path) else 0
    if size <= 1024:
        errors.append("El archivo de audio está vacío o es demasiado pequeño.")
    if not audio:
        errors.append("No se encontró una pista de audio.")
        return ValidationResult(False, "audio", errors, warnings, _details(info))
    codec = str(audio.get("codec_name") or "")
    format_name = str((info.get("format") or {}).get("format_name") or "")
    expected_codec = {"mp3": "mp3", "m4a": "aac", "opus": "opus", "flac": "flac"}.get(fmt)
    if expected_codec and codec != expected_codec:
        errors.append(f"Códec inesperado: {codec or 'desconocido'}; se esperaba {expected_codec}.")
    if fmt == "mp3" and "mp3" not in format_name:
        errors.append("El contenedor no es MP3.")
    if fmt == "m4a" and not any(part in format_name for part in ("mp4", "m4a", "mov")):
        errors.append("El contenedor no es M4A/MP4.")
    if fmt == "opus" and "ogg" not in format_name:
        errors.append("El contenedor no es Ogg/Opus.")
    if fmt == "flac" and "flac" not in format_name:
        errors.append("El contenedor no es FLAC.")
    if fmt == "best" and codec not in ("opus", "vorbis", "aac", "mp3", "flac", "alac"):
        warnings.append(f"Códec original no habitual: {codec or 'desconocido'}.")

    duration = duration or 0.0
    if duration < 0.2:
        errors.append("La duración del audio no es válida.")
    expected_duration = expected.get("source_duration")
    if expected_duration and duration and abs(duration - expected_duration) > max(3.0, expected_duration * 0.08):
        warnings.append("La duración final difiere de la fuente; revisa el resultado.")

    bitrate = _bitrate_kbps(audio.get("bit_rate")) or _bitrate_kbps((info.get("format") or {}).get("bit_rate"))
    quality = str(expected.get("quality") or "")
    expected_kbps = _expected_kbps(quality)
    if fmt == "mp3" and expected_kbps and bitrate:
        if abs(bitrate - expected_kbps) > max(6.0, expected_kbps * 0.08):
            errors.append(f"Bitrate CBR inesperado: {bitrate:.0f} kbps; se esperaban {expected_kbps:.0f} kbps.")
    if fmt == "m4a" and expected_kbps and bitrate:
        if bitrate + 6 < expected_kbps * 0.85:
            warnings.append(f"Bitrate AAC inferior al solicitado ({bitrate:.0f} kbps).")

    sample_rate = _number(audio.get("sample_rate"))
    expected_rate = expected.get("sample_rate")
    if expected_rate not in (None, "auto") and sample_rate:
        if int(sample_rate) != int(expected_rate):
            errors.append(f"Frecuencia inesperada: {int(sample_rate)} Hz; se esperaban {int(expected_rate)} Hz.")
    channels = audio.get("channels")
    expected_channels = expected.get("channels")
    if expected_channels not in (None, "auto") and channels:
        if int(channels) != int(expected_channels):
            errors.append(f"Canales inesperados: {channels}; se esperaban {expected_channels}.")

    tags = _tags(info)
    if expected.get("require_tags", True):
        if not tags.get("title"):
            errors.append("Falta la etiqueta de título.")
        if not (tags.get("artist") or tags.get("album_artist")):
            errors.append("Falta la etiqueta de artista.")
    if expected.get("comment_url") and not tags.get("comment"):
        warnings.append("No se pudo escribir el comentario con la URL de origen.")

    covers = _cover_streams(info)
    cover_embedded = bool(covers)
    if expected.get("require_cover"):
        if cover_embedded:
            cover = covers[0]
            width = int(cover.get("width") or 0)
            height = int(cover.get("height") or 0)
            if width > 500 or height > 500:
                errors.append(f"La carátula excede 500×500 ({width}×{height}).")
            if str(cover.get("codec_name") or "").lower() not in ("mjpeg", "jpeg"):
                warnings.append(f"La carátula no es JPEG ({cover.get('codec_name')}).")
        else:
            warnings.append(
                "La carátula no quedó incrustada. El formato o la fuente no lo permitieron; "
                "el archivo de audio es válido y se informa la limitación."
            )

    if fmt == "mp3":
        id3v23, id3v1 = _has_id3v23(path)
        details_id3 = {"id3v2": "2.3" if id3v23 else "ausente/otra versión", "id3v1": id3v1}
        if expected.get("require_id3", True):
            if not id3v23:
                errors.append("No se encontró ID3v2.3 en la cabecera del MP3.")
            if not id3v1:
                errors.append("No se encontró ID3v1 al final del MP3.")
    else:
        details_id3 = {}

    details = _details(info)
    details.update({
        "duration": duration,
        "bitrate_kbps": round(bitrate, 1) if bitrate else None,
        "sample_rate": int(sample_rate) if sample_rate else None,
        "channels": channels,
        "cover": cover_embedded,
        "tags": {key: tags[key] for key in ("title", "artist", "album", "date", "track", "genre") if key in tags},
    })
    if details_id3:
        details["id3"] = details_id3
    return ValidationResult(not errors, "audio", errors, warnings, details, cover_embedded)


def validate_avi(path: str, expected: dict[str, Any]) -> ValidationResult:
    errors: list[str] = []
    warnings: list[str] = []
    try:
        info = probe_media(path)
    except Exception as exc:
        return ValidationResult(False, "avi", [f"No se pudo validar con FFprobe: {exc}"])
    format_name = str((info.get("format") or {}).get("format_name") or "")
    size = os.path.getsize(path) if os.path.isfile(path) else 0
    if "avi" not in format_name:
        errors.append(f"El contenedor no es AVI ({format_name or 'desconocido'}).")
    if size <= 2048:
        errors.append("El AVI está vacío o es demasiado pequeño.")
    video = first_stream(info, "video")
    audio = first_stream(info, "audio")
    if not video:
        errors.append("El AVI no contiene pista de video.")
    if not audio:
        errors.append("El AVI no contiene pista de audio.")
    if video:
        if str(video.get("codec_name")) != "mpeg4":
            errors.append(f"El video no es MPEG-4 Parte 2 ({video.get('codec_name')}).")
        tag = str(video.get("codec_tag_string") or "").upper()
        if tag != "XVID":
            errors.append(f"La etiqueta del códec no es XVID ({tag or 'sin etiqueta'}).")
        if str(video.get("pix_fmt")) != "yuv420p":
            errors.append(f"Pixel format inesperado: {video.get('pix_fmt')}.")
        width = int(video.get("width") or 0)
        height = int(video.get("height") or 0)
        max_height = int(expected.get("max_height") or 720)
        max_width = {240: 426, 360: 640, 480: 854, 720: 1280, 1080: 1920}.get(max_height, 1280)
        if width <= 0 or height <= 0:
            errors.append("Dimensiones de video no válidas.")
        else:
            if width % 2 or height % 2:
                errors.append(f"Dimensiones impares no compatibles: {width}×{height}.")
            if height > max_height or width > max_width:
                errors.append(f"Resolución {width}×{height} supera el máximo {max_width}×{max_height}.")
        fps = source_fps(info)
        max_fps = expected.get("max_fps")
        if max_fps not in (None, "auto") and fps:
            try:
                limit = float(max_fps)
            except (TypeError, ValueError):
                limit = 0
            if limit and fps > limit + 0.2:
                errors.append(f"FPS {fps:.2f} supera el máximo {limit:.0f}.")
    if audio:
        if str(audio.get("codec_name")) != "mp3":
            errors.append(f"El audio del AVI no es MP3 ({audio.get('codec_name')}).")
        if int(_number(audio.get("sample_rate")) or 0) != 44100:
            errors.append(f"Frecuencia de audio inesperada: {audio.get('sample_rate')} Hz; se esperaban 44100 Hz.")
        if int(audio.get("channels") or 0) != 2:
            errors.append(f"El audio debe ser estéreo (2 canales); tiene {audio.get('channels')}.")
        bitrate = _bitrate_kbps(audio.get("bit_rate"))
        expected_bitrate = _expected_kbps(str(expected.get("audio_bitrate") or "192k"))
        if expected_bitrate and bitrate and abs(bitrate - expected_bitrate) > expected_bitrate * 0.15:
            errors.append(f"Bitrate de audio inesperado: {bitrate:.0f} kbps; se esperaban {expected_bitrate:.0f} kbps.")
    duration = media_duration(info)
    if not duration or duration < 0.2:
        errors.append("La duración del AVI no es válida.")
    tags = _tags(info)
    if not tags.get("title"):
        errors.append("Falta el metadato de título en el AVI.")
    if not tags.get("artist"):
        errors.append("Falta el metadato de artista en el AVI.")
    details = _details(info)
    details.update({
        "duration": duration,
        "video_tag": (video or {}).get("codec_tag_string"),
        "video_codec": (video or {}).get("codec_name"),
        "audio_codec": (audio or {}).get("codec_name"),
        "width": (video or {}).get("width"),
        "height": (video or {}).get("height"),
        "fps": source_fps(info),
        "sample_rate": int(_number((audio or {}).get("sample_rate")) or 0) or None,
        "channels": (audio or {}).get("channels"),
        "audio_bitrate_kbps": round(_bitrate_kbps((audio or {}).get("bit_rate")) or 0, 1) or None,
        "tags": {key: tags[key] for key in ("title", "artist", "date") if key in tags},
    })
    return ValidationResult(not errors, "avi", errors, warnings, details)


def validate_mp4(path: str, expected: dict[str, Any]) -> ValidationResult:
    errors: list[str] = []
    warnings: list[str] = []
    try:
        info = probe_media(path)
    except Exception as exc:
        return ValidationResult(False, "mp4", [f"No se pudo validar con FFprobe: {exc}"])
    format_name = str((info.get("format") or {}).get("format_name") or "")
    size = os.path.getsize(path) if os.path.isfile(path) else 0
    if not any(part in format_name for part in ("mp4", "mov")):
        errors.append(f"El contenedor no es MP4 ({format_name or 'desconocido'}).")
    if size <= 2048:
        errors.append("El MP4 está vacío o es demasiado pequeño.")
    video = first_stream(info, "video")
    audio = first_stream(info, "audio")
    if not video:
        errors.append("El MP4 no contiene pista de video.")
    if not audio:
        errors.append("El MP4 no contiene pista de audio.")
    if video:
        codec = str(video.get("codec_name") or "")
        if codec != "h264":
            errors.append(f"El video MP4 no es H.264 ({codec or 'desconocido'}).")
        width = int(video.get("width") or 0)
        height = int(video.get("height") or 0)
        max_height = int(expected.get("max_height") or 720)
        max_width = {240: 426, 360: 640, 480: 854, 720: 1280, 1080: 1920}.get(max_height, 1280)
        if height > max_height or width > max_width:
            errors.append(f"Resolución {width}×{height} supera el máximo {max_width}×{max_height}.")
    if audio:
        codec = str(audio.get("codec_name") or "")
        if codec != "aac":
            errors.append(f"El audio MP4 no es AAC ({codec or 'desconocido'}).")
    duration = media_duration(info)
    if not duration or duration < 0.2:
        errors.append("La duración del MP4 no es válida.")
    tags = _tags(info)
    if not tags.get("title"):
        warnings.append("El MP4 no tiene metadato de título.")
    details = _details(info)
    details.update({
        "duration": duration,
        "video_codec": (video or {}).get("codec_name"),
        "audio_codec": (audio or {}).get("codec_name"),
        "width": (video or {}).get("width"),
        "height": (video or {}).get("height"),
        "fps": source_fps(info),
        "sample_rate": int(_number((audio or {}).get("sample_rate")) or 0) or None,
        "channels": (audio or {}).get("channels"),
    })
    return ValidationResult(not errors, "mp4", errors, warnings, details)


def _details(info: dict[str, Any]) -> dict[str, Any]:
    format_section = info.get("format") or {}
    return {
        "format": format_section.get("format_name"),
        "format_long": format_section.get("format_long_name"),
        "size": int(_number(format_section.get("size")) or 0),
        "bitrate": int(_number(format_section.get("bit_rate")) or 0),
    }


def validate_output(path: str, kind: str, expected: dict[str, Any]) -> ValidationResult:
    if kind in ("audio", "mp3"):
        return validate_audio(path, expected)
    if kind == "avi":
        return validate_avi(path, expected)
    if kind in ("mp4", "original"):
        return validate_mp4(path, expected)
    return ValidationResult(False, kind, [f"Tipo de salida desconocido: {kind}"])

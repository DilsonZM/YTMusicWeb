# -*- coding: utf-8 -*-
"""Limpieza de títulos, etiquetas, carátulas y enriquecimiento opcional.

La limpieza web es más conservadora que la del CLI: elimina reclamos de
publicación (Official Video, Lyrics, HD...) pero preserva Live, Remastered,
Remix, versiones acústicas y colaboraciones, porque identifican la grabación.
"""

from __future__ import annotations

import hashlib
import importlib
import logging
import os
import re
import shutil
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from . import atomic_write_json, cache_dir, load_json
from .converter import FFMPEG, MediaError, first_stream, probe_media
from .process_runner import run
from .storage import sanitize_component, sanitize_filename

logger = logging.getLogger("ytmusic_web.metadata")

JUNK_BRACKETS = re.compile(
    r"""(?ix)
    [\(\[]\s*
    (?:
        official(?:\s+(?:music\s+)?video| video| audio| lyric\s+video| visuali[sz]er)? |
        oficial(?:\s+video)? |
        video\s*oficial |
        videoclip | video\s*clip |
        visuali[sz]er |
        lyric\s+video | letra |
        audio(?:\s+only)? |
        full\s*hd | hd | hq | 4k | 8k |
        m/v | mv |
        music\s+video
    )
    [^\)\]]*
    [\)\]]
    """
)

TRAILING_JUNK = re.compile(
    r"(?ix)\s*[|｜]\s*(?:official|oficial|vevo|topic|music|records?|label|channel|canal)\b.*$"
)
CHANNEL_SUFFIX = re.compile(r"(?i)\s*(?:-\s*topic|vevo)\s*$")
FEAT_FOR_SEARCH = re.compile(
    r"(?i)\s*[\(\[\{]?\s*(?:feat\.?|ft\.?|featuring)\s+[^\)\]\}]+[\)\]\}]?"
)
ARTIST_TITLE = re.compile(r"(?s)^(?P<artist>.+?)\s+[-–—]\s+(?P<title>.+)$")


def clean_space(value: object) -> str:
    if value is None:
        return ""
    text = str(value).replace("\x00", " ").replace("\r", " ").replace("\n", " ")
    return re.sub(r"\s{2,}", " ", text).strip()


def clean_title(value: object) -> str:
    text = clean_space(value)
    if not text:
        return ""
    changed = True
    while changed:
        new = JUNK_BRACKETS.sub("", text)
        new = re.sub(r"\s{2,}", " ", new).strip()
        changed = new != text
        text = new
    text = _strip_label_suffix(text)
    text = re.sub(r"\s{2,}", " ", text).strip()
    return text


_LABEL_WORDS = re.compile(
    r"(?i)\b(?:official|oficial|vevo|topic|music|records?|label|channel|canal|entertainment|productions?)\b"
)


def _strip_label_suffix(text: str) -> str:
    """Quita 'Canción | Sello' solo si el sufijo parece un sello/canal.

    Se conserva el texto tras '|' cuando identifica una versión (Live, Remix,
    Remastered, etc.), para no destruir información de la grabación.
    """
    parts = re.split(r"\s*[|｜]\s*", text)
    if len(parts) < 2:
        return text
    kept = list(parts)
    while len(kept) > 1 and _LABEL_WORDS.search(kept[-1]):
        kept.pop()
    return " | ".join(kept).strip(" -–—|｜")


def clean_channel(value: object) -> str:
    text = clean_space(value)
    text = CHANNEL_SUFFIX.sub("", text)
    return text.strip(" -–—")


def normalize_key(value: str) -> str:
    text = unicodedata.normalize("NFKD", value or "")
    text = "".join(char for char in text if not unicodedata.combining(char))
    return re.sub(r"[^0-9a-zA-Z]+", " ", text).strip().lower()


def derive_tags(
    info: dict[str, Any],
    *,
    fallback_title: str = "",
    fallback_artist: str = "",
    source_url: str = "",
) -> dict[str, str]:
    raw_title = clean_space(info.get("track") or info.get("title") or fallback_title)
    raw_uploader = clean_space(info.get("uploader") or info.get("channel") or fallback_artist)
    artist = clean_space(
        info.get("artist") or info.get("creator") or info.get("album_artist") or ""
    )
    uploader = clean_channel(raw_uploader)

    title = raw_title
    parsed = ARTIST_TITLE.match(raw_title) if raw_title else None
    if parsed and not artist:
        parsed_artist = clean_space(parsed.group("artist"))
        parsed_title = clean_space(parsed.group("title"))
        # La separación "Artista - Canción" es una heurística: no se aplica si
        # el canal no guarda relación con el prefijo (p. ej. un corto titulado
        # "Big Buck Bunny - Official..."). Así no se destruyen títulos.
        uploader_key = normalize_key(raw_uploader)
        artist_key = normalize_key(parsed_artist)
        related = bool(
            not uploader_key
            or (artist_key and (artist_key in uploader_key or uploader_key in artist_key))
            or re.search(r"(?i)(?:-\s*topic|vevo)\s*$", raw_uploader)
            or uploader_key in ("youtube", "youtube music", "various artists", "various")
        )
        if parsed_title and related:
            artist = parsed_artist
            title = parsed_title

    title = clean_title(title)
    artist = clean_channel(artist) if artist else ""
    if not artist:
        artist = uploader
    if not title:
        title = clean_title(fallback_title) or "Sin título"

    tags: dict[str, str] = {
        "title": title,
        "artist": artist or "Artista desconocido",
    }
    if uploader and uploader != artist:
        tags["album_artist"] = artist or uploader
    album = clean_space(info.get("album") or "")
    if album:
        tags["album"] = album
    year = clean_space(info.get("release_year") or "")
    if not year:
        for key in ("release_date", "upload_date", "modified_date"):
            value = clean_space(info.get(key))
            if re.match(r"^\d{4}", value):
                year = value[:4]
                break
    if year:
        tags["date"] = year[:4]
    track = info.get("track_number") or info.get("track")
    if track:
        tags["track"] = clean_space(track)
    elif info.get("playlist_index"):
        # playlist_index no es número de pista de un álbum: no se inventa.
        pass
    disc = info.get("disc_number") or info.get("disc")
    if disc:
        tags["disc"] = clean_space(disc)
    genre = info.get("genre")
    if isinstance(genre, (list, tuple)) and genre:
        genre = genre[0]
    genre = clean_space(genre)
    if genre:
        tags["genre"] = genre
    composer = clean_space(info.get("composer") or "")
    if composer:
        tags["composer"] = composer
    if source_url:
        tags["comment"] = f"Origen: {source_url}"
    return {key: clean_space(value) for key, value in tags.items() if clean_space(value)}


def merge_enrichment(tags: dict[str, str], enriched: dict[str, str]) -> dict[str, str]:
    result = dict(tags)
    mapping = {"date": "date", "album": "album", "track": "track", "disc": "disc", "genre": "genre"}
    for dest, source in mapping.items():
        value = clean_space(enriched.get(source))
        if value and not result.get(dest):
            result[dest] = value
    return result


@dataclass
class CoverResult:
    path: str | None
    warnings: list[str] = field(default_factory=list)


def prepare_cover(source: str | bytes, destination: str, max_size: int = 500) -> CoverResult:
    """Convierte una miniatura a JPEG ≤max_size×max_size sin ampliarla."""
    raw_path: str | None = None
    warnings: list[str] = []
    if isinstance(source, bytes):
        raw_path = destination + ".raw"
        with open(raw_path, "wb") as handle:
            handle.write(source)
        source_path = raw_path
    else:
        source_path = source
    try:
        if not source_path or not os.path.isfile(source_path):
            return CoverResult(None, ["No hay imagen de carátula disponible."])
        try:
            info = probe_media(source_path)
            stream = first_stream(info, "video")
            width = int((stream or {}).get("width") or 0)
            height = int((stream or {}).get("height") or 0)
        except MediaError:
            width = height = 0
        filters: list[str] = []
        if width > 0 and height > 0:
            factor = min(1.0, max_size / float(width), max_size / float(height))
            new_w = max(1, int(width * factor))
            new_h = max(1, int(height * factor))
            if (new_w, new_h) != (width, height):
                filters = ["-vf", f"scale={new_w}:{new_h}:flags=lanczos"]
        outcome = run(
            [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", source_path,
             *filters, "-q:v", "3", "-frames:v", "1", "-f", "image2", destination],
            timeout=45,
        )
        if not outcome.ok or not os.path.isfile(destination) or os.path.getsize(destination) <= 0:
            return CoverResult(None, ["No se pudo preparar la carátula JPEG."])
        return CoverResult(destination, warnings)
    finally:
        if raw_path and os.path.exists(raw_path):
            try:
                os.unlink(raw_path)
            except OSError:
                pass


@dataclass
class TagResult:
    path: str
    cover_embedded: bool
    warnings: list[str] = field(default_factory=list)


def tag_audio(
    source: str,
    destination: str,
    tags: dict[str, str],
    *,
    cover: str | None = None,
    cancel_event=None,
) -> TagResult:
    """Reescribe metadatos/portada sin recodificar el audio."""
    warnings: list[str] = []
    ext = os.path.splitext(destination)[1].lower()
    base = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", source]
    if cover and os.path.isfile(cover):
        base += ["-i", cover, "-map", "0:a:0", "-map", "1:v", "-c:v", "mjpeg",
                 "-disposition:v:0", "attached_pic"]
    else:
        base += ["-map", "0:a:0"]
    base += ["-map_metadata", "0", "-c:a", "copy"]
    if ext == ".mp3":
        base += ["-id3v2_version", "3", "-write_id3v1", "1"]
    elif ext in (".m4a", ".mp4"):
        base += ["-movflags", "+faststart"]
    for key, value in tags.items():
        if value:
            base += ["-metadata", f"{key}={value}"]
    if cover and os.path.isfile(cover):
        base += ["-metadata:s:v", "title=Album cover", "-metadata:s:v", "comment=Cover (front)"]
    target = destination + ".tmp" + ext
    cmd = base + [target]
    outcome = run(cmd, cancel_event=cancel_event, timeout=180)
    if outcome.cancelled:
        raise MediaError("Etiquetado cancelado.", code="CANCELLED")
    cover_embedded = False
    if outcome.ok and os.path.isfile(target) and os.path.getsize(target) > 0:
        try:
            info = probe_media(target)
            cover_embedded = any(
                (stream.get("disposition") or {}).get("attached_pic") == 1
                for stream in info.get("streams") or []
            )
        except MediaError:
            cover_embedded = False
    if (not outcome.ok or not os.path.isfile(target)) and cover:
        # Algunos contenedores (Opus/Ogg/WebM) no aceptan una imagen adjunta con
        # FFmpeg. Se reintenta sin carátula y se informa la limitación real.
        try:
            if os.path.exists(target):
                os.unlink(target)
        except OSError:
            pass
        result = tag_audio(source, destination, tags, cover=None, cancel_event=cancel_event)
        result.warnings = ["La carátula no se pudo incrustar en este formato; se conservaron las etiquetas."]
        return result
    if not outcome.ok or not os.path.isfile(target):
        try:
            if os.path.exists(target):
                os.unlink(target)
        except OSError:
            pass
        raise MediaError(
            "No se pudieron escribir las etiquetas.",
            code="TAG_FAILED",
            detail=outcome.error_text,
        )
    os.replace(target, destination)
    if cover and not cover_embedded:
        warnings.append("La carátula no quedó incrustada en el archivo final.")
    return TagResult(destination, cover_embedded, warnings)


# ---------------------------------------------------------------------------
# MusicBrainz opcional con caché local y cancelación cooperativa
# ---------------------------------------------------------------------------


class MusicBrainzCache:
    def __init__(self, root: str | None = None):
        self.root = root or str(cache_dir() / "musicbrainz")
        self._lock = threading.Lock()

    def _key(self, artist: str, title: str, duration: float | None) -> str:
        bucket = int((duration or 0) // 5)
        text = f"{normalize_key(artist)}|{normalize_key(title)}|{bucket}"
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]

    def get(self, artist: str, title: str, duration: float | None, max_age_days: int = 30):
        key = self._key(artist, title, duration)
        payload = load_json(os.path.join(self.root, key + ".json"), None)
        if not isinstance(payload, dict):
            return None
        try:
            if time.time() - float(payload.get("created", 0)) > max_age_days * 86400:
                return None
        except (TypeError, ValueError):
            return None
        cover_path = os.path.join(self.root, key + ".jpg")
        if not os.path.isfile(cover_path):
            cover_path = None
        return payload.get("tags") or {}, cover_path

    def put(self, artist: str, title: str, duration: float | None,
            tags: dict[str, str], cover_bytes: bytes | None) -> str | None:
        key = self._key(artist, title, duration)
        os.makedirs(self.root, exist_ok=True)
        cover_path = None
        if cover_bytes:
            cover_path = os.path.join(self.root, key + ".jpg")
            tmp = cover_path + ".tmp"
            with open(tmp, "wb") as handle:
                handle.write(cover_bytes)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, cover_path)
        with self._lock:
            atomic_write_json(os.path.join(self.root, key + ".json"), {
                "created": time.time(),
                "tags": tags,
                "cover": bool(cover_bytes),
            })
        return cover_path


class Enricher:
    def __init__(self, cache: MusicBrainzCache | None = None):
        self.cache = cache or MusicBrainzCache()

    def _lookup(self, artist: str, title: str, duration: float | None) -> tuple[dict, bytes | None]:
        module = importlib.import_module("ytmusic")
        return module.mb_lookup(artist, title, duration or 0.0)

    def enrich(
        self,
        artist: str,
        title: str,
        duration: float | None,
        *,
        cancel_event=None,
    ) -> tuple[dict[str, str], str | None, list[str]]:
        warnings: list[str] = []
        if not artist or not title:
            return {}, None, warnings
        cached = self.cache.get(artist, title, duration)
        if cached is not None:
            tags, cover = cached
            return dict(tags), cover, warnings
        result: dict[str, Any] = {}
        error: list[str] = []

        def worker() -> None:
            try:
                result["value"] = self._lookup(artist, title, duration)
            except Exception as exc:  # MusicBrainz nunca debe romper la descarga
                error.append(str(exc))

        thread = threading.Thread(target=worker, daemon=True, name="ytmw-musicbrainz")
        thread.start()
        while thread.is_alive():
            if cancel_event is not None and cancel_event.is_set():
                return {}, None, ["Enriquecimiento cancelado; se conservaron los metadatos disponibles."]
            thread.join(timeout=0.25)
        if error:
            warnings.append(f"MusicBrainz no disponible: {error[0][:300]}")
            return {}, None, warnings
        tags, cover_bytes = result.get("value", ({}, None))
        tags = {str(key): clean_space(value) for key, value in (tags or {}).items() if clean_space(value)}
        cover_path = None
        try:
            cover_path = self.cache.put(artist, title, duration, tags, cover_bytes)
        except OSError:
            logger.warning("No se pudo escribir la caché de MusicBrainz")
        return tags, cover_path, warnings


# ---------------------------------------------------------------------------
# Organización y nombres de archivo
# ---------------------------------------------------------------------------


def track_number(value: str | None) -> str | None:
    if not value:
        return None
    match = re.match(r"^\s*(\d+)", str(value))
    if not match:
        return None
    try:
        return f"{int(match.group(1)):02d}"
    except ValueError:
        return None


def output_relative_parts(
    tags: dict[str, str],
    *,
    kind: str,
    extension: str,
    organization: str,
    playlist_title: str = "",
    ascii_names: bool = False,
) -> list[str]:
    title = clean_space(tags.get("title")) or "Sin título"
    artist = clean_space(tags.get("artist")) or "Artista desconocido"
    album = clean_space(tags.get("album"))
    playlist = clean_space(playlist_title) or "Playlist"
    ext = extension if extension.startswith(".") else "." + extension
    number = track_number(tags.get("track"))
    stem = f"{artist} - {title}" if artist.casefold() != title.casefold() else title
    if organization == "playlist":
        directory = [playlist]
        stem = f"{artist} - {title}" if artist.casefold() != title.casefold() else title
    elif organization == "artist":
        directory = [artist]
        stem = title
    elif organization == "artist_album" and album:
        directory = [artist, album]
        stem = f"{number} - {title}" if number else title
    else:
        directory = []
        stem = f"{artist} - {title}" if artist.casefold() != title.casefold() else title
    parts = [sanitize_component(part, ascii_names=ascii_names, max_length=80) for part in directory if part]
    filename = sanitize_filename(stem, ascii_names=ascii_names, max_length=max(12, 120 - len(ext))) + ext
    parts.append(filename)
    return parts


def mb_search_title(title: str) -> str:
    return re.sub(r"\s{2,}", " ", FEAT_FOR_SEARCH.sub("", title)).strip() or title


def copy_without_metadata(source: str, destination: str, *, cancel_event=None) -> TagResult:
    """Copia de emergencia para formatos que no aceptan reetiquetado."""
    if os.path.abspath(source) == os.path.abspath(destination):
        return TagResult(destination, False)
    try:
        shutil.copyfile(source, destination)
    except OSError as exc:
        raise MediaError(f"No se pudo copiar el archivo: {exc}", code="COPY_FAILED")
    return TagResult(destination, False, ["No se pudieron aplicar metadatos; se conservó el archivo original."])

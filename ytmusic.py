#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ytmusic.py — Descarga música de YouTube con la mejor calidad posible, toda la
información de la canción (título, artista, álbum, año, género, pista, portada)
y carátula incrustada.

Pensado para reproductores de auto tipo SoundStream con pantalla de 7"
(USB/SD, normalmente FAT32). Por eso el formato por defecto es MP3 CBR 320 kbps,
44.1 kHz, estéreo, etiquetas ID3v2.3 + ID3v1 y carátula JPEG de 500x500 px,
que es lo más compatible con esos equipos.

Requisitos:
    - yt-dlp  (https://github.com/yt-dlp/yt-dlp)
    - ffmpeg / ffprobe

Uso rápido:
    ./ytmusic.py "https://youtu.be/VIDEO_ID"
    ./ytmusic.py -o /run/media/$USER/USB/Musica --playlist "URL_DE_PLAYLIST"
    ./ytmusic.py --enrich "https://www.youtube.com/watch?v=..."

Enriquecimiento opcional (--enrich): consulta MusicBrainz y Cover Art Archive
para completar álbum, año, pista, género y una portada de mejor calidad.
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import unicodedata
from importlib.util import find_spec
from urllib import parse, request
from urllib.error import HTTPError, URLError

VERSION = "1.1.0"
DEFAULT_OUTPUT = os.path.expanduser("~/Music")
DEFAULT_ARCHIVE = os.path.expanduser("~/.cache/ytmusic/archive.txt")

# MusicBrainz exige un User-Agent identificable. Puedes personalizarlo con:
#   export YTMB_UA="mi-script/1.0 ( tu-correo@ejemplo.com )"
MB_UA = os.environ.get("YTMB_UA", f"ytmusic-dl/{VERSION} (contact: configurar YTMB_UA)")

COVER_SIZE = 500          # px; suficiente para pantallas de 7" y muy compatible
COVER_QUALITY = "3"       # calidad JPEG de ffmpeg (2 = mejor, 31 = peor)

YTDLP = shutil.which("yt-dlp") or "yt-dlp"
FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"

# ------------------------------------------------------------------------------
# Utilidades
# ------------------------------------------------------------------------------


def eprint(*args) -> None:
    print(*args, file=sys.stderr)


def die(msg: str, code: int = 1) -> None:
    eprint(f"error: {msg}")
    raise SystemExit(code)


def have(cmd: str) -> bool:
    return shutil.which(cmd) is not None


def mutagen_available() -> bool:
    return find_spec("mutagen") is not None


def norm(text: str) -> str:
    """Normaliza para comparar: sin acentos, minúsculas, solo alfanumérico."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^0-9a-zA-Z]+", " ", text).strip().lower()


# "feat. X", "ft. X", "(featuring X)" estorban en la búsqueda de MusicBrainz.
FEAT_RE = re.compile(r"(?i)\s*[\(\[\{]?\s*(?:feat\.?|ft\.?|featuring)\s+[^\)\]\}]+[\)\]\}]?")


def safe_tag(value: str | None) -> str:
    if not value:
        return ""
    value = str(value).replace("\x00", " ").replace("\n", " ").replace("\r", " ")
    return re.sub(r"\s{2,}", " ", value).strip()


def cap(text: str | None) -> str:
    text = safe_tag(text)
    return text[:1].upper() + text[1:] if text else text


# ------------------------------------------------------------------------------
# Argumentos de metadatos para yt-dlp
# ------------------------------------------------------------------------------

# Quita bloques entre paréntesis/corchetes que son "relleno" de YouTube:
# (Official Video), [Official Music Video], (Lyric Video), [HD], (Audio), etc.
JUNK_BRACKETS = re.compile(
    r"""(?ix)
    [\(\[]                                     # abre paréntesis o corchete
    \s*[^\)\]]*                                # contenido
    (?:
        official|oficial|videoclip|video\s*clip|visualizer|
        v[ií]deo|lyric|letra|audio|
        hd|hq|4k|8k|mv|m/v|music\s*video|
        en\s*vivo|live|remaster(?:ed)?|full\s*hd
    )
    [^\)\]]*
    [\)\]]                                     # cierra paréntesis o corchete
    """
)

# "Artista - Título" usando guion normal, en dash o em dash.
# Exige espacios alrededor del guion para no romper nombres como "T-Pain".
ARTIST_TITLE = re.compile(r"(?s)^(?P<artist>.+?)\s+[-–—]\s+(?P<title>.+)$")


def metadata_args(clean: bool) -> list[str]:
    """Opciones que limpian el título y separan artista/título."""
    args: list[str] = []

    if clean:
        # 1) Quitar "(Official Video)", "[Lyrics]", etc. del título
        args += ["--replace-in-metadata", "title", JUNK_BRACKETS.pattern, ""]

    # 2) "Artista - Canción"  ->  artist / title
    #    (si el título no tiene ese patrón, yt-dlp deja lo que ya había)
    args += ["--parse-metadata", f"title:{ARTIST_TITLE.pattern}"]

    if clean:
        # 3) Cortar sufijos tipo "| Label" o "｜ Canal"
        args += ["--replace-in-metadata", "artist,title", r"\s*[|｜].*$", ""]
        # 4) Colapsar espacios y recortar extremos
        args += ["--replace-in-metadata", "artist,title", r"\s{2,}", " "]
        args += ["--replace-in-metadata", "artist,title", r"^\s+|\s+$", ""]
        # 5) Quitar comillas decorativas
        args += ["--replace-in-metadata", "artist,title", r'["“”«»]', ""]
        # 6) Canales automáticos: "Artista - Topic" / "ArtistaVEVO"
        args += ["--replace-in-metadata", "uploader", r"\s*-\s*Topic$", ""]
        args += ["--replace-in-metadata", "uploader", r"\s*VEVO$", ""]

    return args


# ------------------------------------------------------------------------------
# Construcción del comando yt-dlp
# ------------------------------------------------------------------------------


def build_command(opts: argparse.Namespace) -> list[str]:
    cmd: list[str] = [YTDLP, "--newline", "--no-mtime", "--no-overwrites", "--continue",
                      "--ignore-errors", "--no-embed-chapters"]

    # Selección de audio: siempre la mejor pista disponible.
    cmd += ["-f", "bestaudio/best"]

    fmt = opts.format
    if fmt != "best":
        cmd += ["-x", "--audio-format", fmt]
        if opts.quality:
            cmd += ["--audio-quality", opts.quality]

    # --- Códec compatible con estéreos de auto -------------------------------
    # 44.1 kHz estéreo evita fallos típicos de equipos que no aceptan 48 kHz.
    if fmt in ("mp3", "m4a"):
        cmd += ["--ppa", "ExtractAudio+ffmpeg_o:-ar 44100 -ac 2"]

    # --- Carátula ------------------------------------------------------------
    # No usamos --embed-thumbnail de yt-dlp: así controlamos el tamaño y el
    # formato (JPEG 500x500) que es lo que mejor leen los equipos de auto.
    if opts.cover:
        cmd += ["--write-thumbnail", "--convert-thumbnails", "jpg"]

    # --- Etiquetas -----------------------------------------------------------
    cmd += ["--embed-metadata"]
    cmd += metadata_args(clean=opts.clean)

    # --- Nombres de archivo compatibles con FAT32 / Windows -------------------
    cmd += ["--windows-filenames", "--trim-filenames", "120"]
    if opts.ascii:
        cmd += ["--restrict-filenames"]

    template = opts.template
    if opts.folder_by_artist and "%(" not in template:
        template = "%(artist,uploader)s/" + template
    cmd += ["-o", os.path.join(opts.output, template)]

    # --- Playlist / cookies / archivo ---------------------------------------
    if not opts.playlist:
        cmd += ["--no-playlist"]
    if opts.cookies_from_browser:
        cmd += ["--cookies-from-browser", opts.cookies_from_browser]
    if opts.cookies:
        cmd += ["--cookies", opts.cookies]
    if opts.limit_rate:
        cmd += ["--limit-rate", opts.limit_rate]
    if opts.archive:
        os.makedirs(os.path.dirname(os.path.abspath(opts.archive)) or ".", exist_ok=True)
        cmd += ["--download-archive", opts.archive]

    # --- Post-proceso propio: portada, ID3v2.3 y enriquecimiento -------------
    # %(filepath)q NO se entrecomilla: yt-dlp ya lo escapa para el shell.
    if opts.cover or opts.enrich or fmt == "mp3":
        post = [
            "after_move:",
            shlex.quote(sys.executable),
            shlex.quote(os.path.abspath(__file__)),
            "--_post",
            "%(filepath)q",
        ]
        if opts.enrich:
            post.append("--enrich")
        if not opts.cover:
            post.append("--no-cover")
        if opts.keep_thumb:
            post.append("--keep-thumb")
        if opts.verbose:
            post.append("--verbose")
        cmd += ["--exec", " ".join(post)]

    if opts.dry_run:
        cmd += ["--simulate"]

    return cmd + opts.urls


# ------------------------------------------------------------------------------
# ffprobe / ffmpeg
# ------------------------------------------------------------------------------


def probe(path: str) -> dict:
    out = subprocess.run(
        [FFPROBE, "-v", "quiet", "-print_format", "json", "-show_format", path],
        capture_output=True, text=True,
    )
    if out.returncode != 0:
        return {}
    try:
        return json.loads(out.stdout or "{}").get("format", {}) or {}
    except json.JSONDecodeError:
        return {}


def make_cover(src: str, dst: str) -> bool:
    """Recorta/escala a un JPEG cuadrado máximo de COVER_SIZE px."""
    vf = f"scale={COVER_SIZE}:{COVER_SIZE}:force_original_aspect_ratio=decrease"
    res = subprocess.run(
        [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", src,
         "-vf", vf, "-q:v", COVER_QUALITY, "-frames:v", "1", dst],
        capture_output=True, text=True,
    )
    return res.returncode == 0 and os.path.isfile(dst)


def embed(path: str, cover: str | None, meta: dict[str, str]) -> bool:
    """Reescribe el archivo conservando el audio y sobrescribiendo etiquetas."""
    ext = os.path.splitext(path)[1].lower()
    if ext not in (".mp3", ".m4a"):
        # Opus/FLAC/WebM necesitan mutagen; ffmpeg no cubre bien la portada.
        return False

    tmp = f"{os.path.splitext(path)[0]}.ytmb-tmp{ext}"
    cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", path]

    if cover:
        cmd += ["-i", cover, "-map", "0:a", "-map", "1:v",
                "-c:v", "copy", "-c:a", "copy",
                "-disposition:v:0", "attached_pic"]
    else:
        cmd += ["-map", "0", "-c", "copy"]

    cmd += ["-map_metadata", "0"]
    if ext == ".mp3":
        # ID3v2.3 + ID3v1: la combinación que mejor leen los estéreos de auto.
        cmd += ["-id3v2_version", "3", "-write_id3v1", "1"]

    for key, value in meta.items():
        if value:
            cmd += ["-metadata", f"{key}={value}"]

    if cover:
        cmd += ["-metadata:s:v", "title=Album cover",
                "-metadata:s:v", "comment=Cover (front)"]

    cmd += [tmp]

    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not os.path.isfile(tmp):
        eprint(f"[aviso] no se pudo reetiquetar {os.path.basename(path)}: "
               f"{res.stderr.strip() or 'ffmpeg falló'}")
        if os.path.exists(tmp):
            os.remove(tmp)
        return False

    os.replace(tmp, path)
    return True


# ------------------------------------------------------------------------------
# MusicBrainz / Cover Art Archive (opcional)
# ------------------------------------------------------------------------------

_mb_last = 0.0


def mb_get(url: str, retries: int = 3) -> dict:
    """GET a MusicBrainz respetando 1 req/s y reintentando 503/429."""
    global _mb_last
    for attempt in range(retries):
        wait = 1.1 - (time.time() - _mb_last)
        if wait > 0:
            time.sleep(wait)
        req = request.Request(url, headers={
            "User-Agent": MB_UA,
            "Accept": "application/json",
        })
        try:
            with request.urlopen(req, timeout=25) as resp:
                _mb_last = time.time()
                return json.loads(resp.read().decode("utf-8", "replace"))
        except HTTPError as exc:
            _mb_last = time.time()
            if exc.code in (429, 503) and attempt + 1 < retries:
                time.sleep(2 * (attempt + 1))
                continue
            return {}
        except (URLError, TimeoutError, json.JSONDecodeError):
            _mb_last = time.time()
            return {}
    return {}


def http_image(url: str) -> bytes | None:
    req = request.Request(url, headers={"User-Agent": MB_UA, "Accept": "image/*"})
    try:
        with request.urlopen(req, timeout=25) as resp:
            ctype = resp.headers.get("Content-Type", "").lower()
            data = resp.read(3_000_000)
            if not data or (ctype and not ctype.startswith("image")):
                return None
            return data
    except (HTTPError, URLError, TimeoutError):
        return None


def _recording_search(artist: str, title: str) -> list[dict]:
    """Prueba varias consultas y acumula candidatos sin duplicados."""
    clean_title = re.sub(r"\s{2,}", " ", FEAT_RE.sub("", title)).strip() or title
    queries = [
        f'recording:"{clean_title}" AND artist:"{artist}"',
        f'{clean_title} {artist}',
        f'recording:"{clean_title}"',
    ]
    seen: dict[str, dict] = {}
    for query in queries:
        url = ("https://musicbrainz.org/ws/2/recording/?fmt=json&limit=15&query="
               + parse.quote(query))
        for rec in mb_get(url).get("recordings") or []:
            rid = rec.get("id")
            if rid and rid not in seen:
                seen[rid] = rec
        if len(seen) >= 5:
            break
    return list(seen.values())


def _artist_names(rec: dict) -> list[str]:
    names: list[str] = []
    for credit in rec.get("artist-credit") or []:
        if not isinstance(credit, dict):
            continue
        if credit.get("name"):
            names.append(credit["name"])
        artist_obj = credit.get("artist") or {}
        if artist_obj.get("name"):
            names.append(artist_obj["name"])
        if artist_obj.get("sort-name"):
            names.append(artist_obj["sort-name"])
    return names


def _similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a in b or b in a:
        return 0.95
    return difflib.SequenceMatcher(None, a, b).ratio()


# Lanzamientos que "ensucian" la etiqueta de álbum: gustos, directos, BSO...
BAD_SECONDARY = {"compilation", "live", "soundtrack", "remix", "dj-mix",
                 "mixtape/street", "demo", "interview", "audiobook",
                 "audio drama", "field recording", "spokenword"}
TYPE_ORDER = {"album": 0, "ep": 1, "single": 2, "broadcast": 3, "other": 4}


def _is_generic_release(rel: dict) -> bool:
    rg = rel.get("release-group") or {}
    primary = str(rg.get("primary-type") or "").lower()
    secondary = {str(s).lower() for s in (rg.get("secondary-types") or [])}
    return primary in BAD_SECONDARY or bool(secondary & BAD_SECONDARY)


def _release_key(rel: dict):
    rg = rel.get("release-group") or {}
    primary = (rg.get("primary-type") or "").lower()
    return (1 if _is_generic_release(rel) else 0,
            TYPE_ORDER.get(primary, 5),
            rel.get("date") or "9999")


def _tags_from_release(rec: dict, release: dict | None) -> tuple[dict[str, str], str | None]:
    """Álbum, año, pista y disco a partir del lanzamiento elegido."""
    meta: dict[str, str] = {}
    rgid = None

    if release:
        meta["album"] = safe_tag(release.get("title"))
        rgid = (release.get("release-group") or {}).get("id")
        date = release.get("date") or rec.get("first-release-date") or ""
    else:
        date = rec.get("first-release-date") or ""

    if date[:4].isdigit():
        meta["date"] = date[:4]

    if not release:
        return meta, rgid

    media_all = release.get("media") or []
    for medium in media_all:
        for track in medium.get("track") or []:
            if (track.get("recording") or {}).get("id") != rec.get("id"):
                continue
            pos = track.get("position") or track.get("number")
            total = medium.get("track-count")
            if pos:
                meta["track"] = f"{pos}/{total}" if total else str(pos)
            if len(media_all) > 1:
                meta["disc"] = f"{medium.get('position', 1)}/{len(media_all)}"
            break

    return meta, rgid


def _add_genre(rec: dict, rgid: str | None, meta: dict[str, str]) -> None:
    """Género: primero el de la grabación; si no, el del release-group."""
    genres = rec.get("genres") or []
    if genres:
        meta["genre"] = cap(max(genres, key=lambda g: g.get("count", 0)).get("name"))
        return
    if not rgid:
        return

    rg = mb_get(f"https://musicbrainz.org/ws/2/release-group/{rgid}"
                "?fmt=json&inc=genres+tags")
    genres = rg.get("genres") or []
    tags = rg.get("tags") or []
    if genres:
        meta["genre"] = cap(max(genres, key=lambda g: g.get("count", 0)).get("name"))
    elif tags:
        meta["genre"] = cap(max(tags, key=lambda t: t.get("count", 0)).get("name"))


def _find_cover(release: dict | None, rgid: str | None) -> bytes | None:
    rid = release.get("id") if release else None
    for url in (
        f"https://coverartarchive.org/release/{rid}/front-500" if rid else None,
        f"https://coverartarchive.org/release-group/{rgid}/front-500" if rgid else None,
    ):
        if url:
            data = http_image(url)
            if data:
                return data
    return None


def mb_lookup(artist: str, title: str, duration: float) -> tuple[dict[str, str], bytes | None]:
    """Busca la grabación y devuelve (etiquetas, portada) o ({}, None)."""
    recs = _recording_search(artist, title)
    if not recs:
        return {}, None

    clean_title = re.sub(r"\s{2,}", " ", FEAT_RE.sub("", title)).strip() or title
    n_title, n_artist = norm(clean_title), norm(artist)

    scored: list[tuple[float, dict]] = []
    for rec in recs:
        title_sim = _similarity(n_title, norm(rec.get("title")))
        artist_sim = max((_similarity(n_artist, norm(n)) for n in _artist_names(rec)),
                         default=0.0)
        if title_sim < 0.5 or artist_sim < 0.5:
            continue
        dur_sim = 0.0
        if duration and rec.get("length"):
            delta = abs(rec["length"] / 1000.0 - duration)
            dur_sim = max(0.0, 1.0 - delta / 20.0)
        scored.append((0.5 * title_sim + 0.35 * artist_sim + 0.15 * dur_sim, rec))

    scored.sort(key=lambda item: item[0], reverse=True)
    if not scored or scored[0][0] < 0.6:
        return {}, None

    # MusicBrainz tiene grabaciones duplicadas: si un candidato solo aparece en
    # recopilatorios, se prueba el siguiente hasta dar con el álbum original.
    fallback: tuple[dict, dict | None, str | None, dict] | None = None
    for _score, cand in scored[:4]:
        detail = mb_get(f"https://musicbrainz.org/ws/2/recording/{cand.get('id')}"
                        "?fmt=json&inc=releases+release-groups+artist-credits+genres")
        rec = {**cand, **{k: v for k, v in detail.items() if v}} if detail.get("id") else cand

        releases = sorted(rec.get("releases") or [], key=_release_key)
        release = releases[0] if releases else None
        meta, rgid = _tags_from_release(rec, release)

        if release and not _is_generic_release(release):
            _add_genre(rec, rgid, meta)
            return {k: v for k, v in meta.items() if v}, _find_cover(release, rgid)

        if fallback is None:
            fallback = (rec, release, rgid, meta)

    if fallback is None:
        return {}, None

    # Solo había recopilatorios/directos: mejor no inventar el álbum.
    rec, release, rgid, meta = fallback
    meta.pop("album", None)
    meta.pop("track", None)
    meta.pop("disc", None)
    _add_genre(rec, rgid, meta)
    return {k: v for k, v in meta.items() if v}, _find_cover(release, rgid)


# ------------------------------------------------------------------------------
# Post-proceso por archivo (invocado por yt-dlp con --exec)
# ------------------------------------------------------------------------------


def postprocess(path: str, opts: argparse.Namespace) -> None:
    if not os.path.isfile(path):
        return

    info = probe(path)
    tags = {k.lower(): v for k, v in (info.get("tags") or {}).items()}
    artist = safe_tag(tags.get("artist") or tags.get("album_artist"))
    title = safe_tag(tags.get("title"))
    try:
        duration = float(info.get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0.0

    base = os.path.splitext(path)[0]
    thumb = None
    for ext in (".jpg", ".jpeg", ".png", ".webp"):
        if os.path.isfile(base + ext):
            thumb = base + ext
            break

    # 1) Enriquecer con MusicBrainz (opcional)
    meta: dict[str, str] = {}
    mb_cover: bytes | None = None
    if opts.enrich and artist and title:
        if opts.verbose:
            eprint(f"[mb] buscando: {artist} — {title}")
        meta, mb_cover = mb_lookup(artist, title, duration)
        if opts.verbose and meta:
            eprint(f"[mb] {meta}")

    # 2) Portada: la de MusicBrainz tiene prioridad; si no, la de YouTube.
    cover_path = None
    if opts.cover:
        tmp_cover = f"{base}.ytmb-cover.jpg"
        if mb_cover:
            raw = f"{base}.ytmb-cover.bin"
            with open(raw, "wb") as fh:
                fh.write(mb_cover)
            ok = make_cover(raw, tmp_cover)
            os.remove(raw)
        elif thumb:
            ok = make_cover(thumb, tmp_cover)
        else:
            ok = False
        if ok:
            cover_path = tmp_cover

    # 3) Reescribir etiquetas / portada
    ext = os.path.splitext(path)[1].lower()
    if ext in (".mp3", ".m4a"):
        if cover_path or meta:
            embed(path, cover_path, meta)
        elif ext == ".mp3":
            # Normaliza a ID3v2.3 + ID3v1 aunque no haya nada que añadir:
            # muchos estéreos de auto no leen ID3v2.4.
            embed(path, None, {})
    elif (cover_path or meta) and opts.enrich:
        eprint(f"[aviso] {ext}: el enriquecimiento y la portada requieren "
               "MP3/M4A (o instalar mutagen). Se omite.")

    # 4) Limpiar temporales (solo miniaturas que pidió este script)
    if cover_path and os.path.exists(cover_path):
        os.remove(cover_path)
    if opts.cover and not opts.keep_thumb:
        for ext in (".webp", ".png", ".jpg", ".jpeg"):
            leftover = base + ext
            if os.path.isfile(leftover):
                os.remove(leftover)


# ------------------------------------------------------------------------------
# CLI
# ------------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="ytmusic.py",
        description="Descarga música de YouTube en la mejor calidad con todos los "
                    "metadatos y carátula, lista para estéreos de auto.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ejemplos:
  %(prog)s "https://youtu.be/VIDEO"
  %(prog)s -o ~/USB/Musica --playlist "https://www.youtube.com/playlist?list=..."
  %(prog)s --enrich "https://music.youtube.com/watch?v=..."
  %(prog)s -b urls.txt --ascii -o /run/media/usuario/USB/Musica
  %(prog)s --cookies-from-browser firefox "https://youtu.be/VIDEO"

Formatos:
  mp3 (por defecto)  -> máxima compatibilidad con equipos de auto
  m4a                -> AAC, buena compatibilidad en equipos modernos
  opus / flac        -> mejor fidelidad, pero muchos estéreos no los leen
  best               -> conserva el audio original de YouTube

Notas:
  * Requiere yt-dlp y ffmpeg en el PATH.
  * Si yt-dlp avisa "No supported JavaScript runtime", instala deno para
    mejorar la disponibilidad de formatos en YouTube.
  * Para opus/flac con portada hace falta mutagen (pip install --user mutagen).
  * --enrich consulta MusicBrainz y Cover Art Archive (1 petición/segundo),
    así que añade unos segundos por canción.
""",
    )
    p.add_argument("urls", nargs="*", help="URLs de YouTube / YouTube Music")
    p.add_argument("-b", "--batch-file", help="archivo con una URL por línea ('-' = stdin)")
    p.add_argument("-f", "--format", default="mp3",
                   choices=["mp3", "m4a", "opus", "flac", "best"],
                   help="formato de audio (por defecto: mp3)")
    p.add_argument("-q", "--quality", default="320k",
                   help="calidad para mp3/m4a: '320k', '256k' o VBR 0-10 (por defecto: 320k)")
    p.add_argument("-o", "--output", default=DEFAULT_OUTPUT,
                   help=f"carpeta de destino (por defecto: {DEFAULT_OUTPUT})")
    p.add_argument("-t", "--template", default="%(artist,uploader)s - %(title)s.%(ext)s",
                   help="plantilla de nombre; por defecto: %%(artist,uploader)s - %%(title)s.%%(ext)s")
    p.add_argument("--folder-by-artist", action="store_true",
                   help="organiza en subcarpetas por artista")
    p.add_argument("-p", "--playlist", action="store_true",
                   help="descargar la playlist completa (por defecto solo el video)")
    p.add_argument("-a", "--archive", default=DEFAULT_ARCHIVE,
                   help=f"archivo de descargas previas (por defecto: {DEFAULT_ARCHIVE})")
    p.add_argument("--no-archive", action="store_true", help="no usar archivo de descargas")
    p.add_argument("--cookies-from-browser", metavar="NAVEGADOR",
                   help="usar cookies de un navegador (firefox, chrome, brave...)")
    p.add_argument("--cookies", metavar="ARCHIVO", help="archivo de cookies en formato Netscape")
    p.add_argument("--limit-rate", metavar="VEL", help="límite de velocidad, p. ej. 2M")
    p.add_argument("--cover", dest="cover", action="store_true", default=True,
                   help="incrustar carátula JPEG 500x500 (por defecto: sí)")
    p.add_argument("--no-cover", dest="cover", action="store_false",
                   help="no incrustar carátula")
    p.add_argument("--keep-thumb", action="store_true",
                   help="conservar el archivo de miniatura junto al audio")
    p.add_argument("--enrich", action="store_true",
                   help="completar álbum/año/pista/género/portada con MusicBrainz")
    p.add_argument("--no-clean", dest="clean", action="store_false", default=True,
                   help="no quitar texto de relleno del título (la separación "
                        "'Artista - Canción' se mantiene)")
    p.add_argument("--ascii", action="store_true",
                   help="nombres de archivo solo ASCII (máxima compatibilidad FAT32)")
    p.add_argument("-n", "--dry-run", action="store_true",
                   help="mostrar el comando sin descargar")
    p.add_argument("--check", action="store_true", help="verificar dependencias y salir")
    p.add_argument("-v", "--verbose", action="store_true", help="salida detallada")
    p.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    # Interno: lo ejecuta yt-dlp con --exec después de mover el archivo.
    p.add_argument("--_post", metavar="ARCHIVO", help=argparse.SUPPRESS)
    return p


def check_deps() -> int:
    ok = True
    for name, path in (("yt-dlp", YTDLP), ("ffmpeg", FFMPEG), ("ffprobe", FFPROBE)):
        found = shutil.which(path) if os.path.sep not in path else os.access(path, os.X_OK)
        if found:
            try:
                ver = subprocess.run([path, "--version"] if name == "yt-dlp"
                                     else [path, "-version"],
                                     capture_output=True, text=True).stdout.splitlines()[0]
            except Exception:
                ver = "instalado"
            print(f"  [ok] {name}: {ver}")
        else:
            print(f"  [FALTA] {name}")
            ok = False
    print(f"  [{'ok' if mutagen_available() else 'info'}] mutagen: "
          f"{'disponible (opus/flac con portada)' if mutagen_available() else 'no instalado (solo MP3/M4A)'}")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    opts = parser.parse_args(argv)

    # --- Modo interno invocado por yt-dlp ------------------------------------
    if opts._post:
        try:
            postprocess(opts._post, opts)
        except Exception as exc:  # nunca fallar: yt-dlp marcaría error
            eprint(f"[aviso] post-proceso falló: {exc}")
        return 0

    if opts.check:
        return check_deps()

    if not have("yt-dlp"):
        die("no se encontró yt-dlp. Instálalo con: pipx install yt-dlp")
    if not have("ffmpeg") or not have("ffprobe"):
        die("no se encontró ffmpeg/ffprobe. Instálalo (Fedora: sudo dnf install ffmpeg)")

    if opts.no_archive:
        opts.archive = ""

    urls = list(opts.urls)
    if opts.batch_file:
        if opts.batch_file == "-":
            urls += [ln.strip() for ln in sys.stdin if ln.strip() and not ln.startswith("#")]
        else:
            with open(opts.batch_file, encoding="utf-8") as fh:
                urls += [ln.strip() for ln in fh if ln.strip() and not ln.lstrip().startswith("#")]

    if not urls:
        parser.error("indica al menos una URL (o usa -b archivo.txt)")

    os.makedirs(opts.output, exist_ok=True)

    if opts.format in ("opus", "flac", "best") and opts.cover and not mutagen_available():
        eprint("aviso: en OPUS/FLAC/BEST la portada requiere mutagen; se incrustarán "
               "solo etiquetas. Usa MP3/M4A o instala mutagen.")

    cmd = build_command(opts)

    if opts.dry_run:
        print(shlex.join(cmd))
        return 0

    if opts.verbose:
        print("Ejecutando:", shlex.join(cmd))

    return subprocess.call(cmd)


if __name__ == "__main__":
    raise SystemExit(main())

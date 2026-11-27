# -*- coding: utf-8 -*-
"""Servidor HTTP local, API JSON y capa de seguridad de YTMusic Web."""

from __future__ import annotations

import json
import logging
import mimetypes
import os
import platform
import re
import secrets
import shutil
import signal
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from . import (
    APP_TITLE,
    VERSION,
    cache_dir,
    config_dir,
    data_dir,
    web_dir,
)
from .archive import ArchiveStore
from .downloader import ytdlp_version
from .inspector import InspectionManager, InspectionError, canonical_video_url, validate_youtube_url
from .jobs import TERMINAL_STATUSES, JobManager
from .process_runner import command_version, terminate_all
from .profiles import get_profile, is_known, list_profiles
from .settings import (
    ConfigError,
    SettingsStore,
    normalize_audio,
    normalize_duplicates,
    normalize_inspection,
    normalize_output,
    normalize_video,
)
from .storage import (
    FAT32_MAX_FILE,
    StorageError,
    allowed_roots,
    browse,
    check_capacity,
    create_folder,
    destination_info,
    list_mounts,
    open_in_file_manager,
)
from .inspector import VIDEO_ID_RE

logger = logging.getLogger("ytmusic_web.server")

MAX_BODY_BYTES = 2 * 1024 * 1024
MAX_ITEMS = 1000
MAX_ACTIVE_JOBS = 10
STATIC_FILES = {
    "/app.css": "app.css",
    "/app.js": "app.js",
    "/favicon.svg": "favicon.svg",
}
SAFE_ASSET = re.compile(r"^[A-Za-z0-9._-]{1,120}$")
API_ID = re.compile(r"^[A-Za-z0-9-]{8,80}$")


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details: Any = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details

    def payload(self) -> dict[str, Any]:
        error: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.details is not None:
            error["details"] = self.details
        return {"success": False, "error": error}


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _safe_text(value: object, *, limit: int = 500) -> str:
    if value is None:
        return ""
    text = str(value).replace("\x00", " ").replace("\r", " ").replace("\n", " ")
    return re.sub(r"\s{2,}", " ", text).strip()[:limit]


def _item_from_payload(raw: object, index: int) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ApiError(400, "VALIDATION_ERROR", f"El elemento {index + 1} no es un objeto válido.")
    video_id = raw.get("video_id")
    url = raw.get("url")
    if isinstance(video_id, str) and VIDEO_ID_RE.match(video_id):
        canonical = canonical_video_url(video_id)
    elif isinstance(url, str):
        try:
            info = validate_youtube_url(url)
        except InspectionError as exc:
            raise ApiError(400, "INVALID_ITEM_URL", f"Elemento {index + 1}: {exc}")
        if info.kind != "video" or not info.video_id:
            raise ApiError(400, "INVALID_ITEM_URL", f"Elemento {index + 1}: se esperaba una URL de video.")
        video_id = info.video_id
        canonical = info.canonical_url
    else:
        raise ApiError(400, "INVALID_ITEM", f"El elemento {index + 1} no tiene un video de YouTube válido.")
    duration = raw.get("duration")
    try:
        duration_value = float(duration) if duration is not None else None
        if duration_value is not None and duration_value < 0:
            duration_value = None
    except (TypeError, ValueError):
        duration_value = None
    thumbnail = raw.get("thumbnail")
    if not isinstance(thumbnail, str) or not thumbnail.startswith(("https://", "http://")) or len(thumbnail) > 2048:
        thumbnail = None
    client_key = raw.get("client_key")
    if not isinstance(client_key, str) or not client_key.strip():
        client_key = f"{video_id}:{index}"
    else:
        client_key = re.sub(r"[^A-Za-z0-9_.:-]", "", client_key.strip())[:120] or f"{video_id}:{index}"
    return {
        "client_key": client_key,
        "id": video_id,
        "video_id": video_id,
        "title": _safe_text(raw.get("title") or "Sin título", limit=500),
        "artist": _safe_text(raw.get("artist"), limit=300),
        "channel": _safe_text(raw.get("channel"), limit=300),
        "url": canonical,
        "duration": duration_value,
        "thumbnail": thumbnail,
        "available": bool(raw.get("available", True)),
    }


def build_job_config(payload: dict[str, Any], settings: dict[str, Any]) -> dict[str, Any]:
    mode = payload.get("mode", settings.get("mode", "audio"))
    if mode not in ("audio", "video"):
        raise ApiError(400, "VALIDATION_ERROR", "El modo debe ser audio o video.")
    profile = payload.get("profile", settings.get("profile", "custom"))
    if not is_known(profile):
        raise ApiError(400, "UNKNOWN_PROFILE", "El perfil indicado no existe.")
    try:
        audio = normalize_audio(payload.get("audio"), settings.get("audio"))
        video = normalize_video(payload.get("video"), settings.get("video"))
        output = normalize_output(payload.get("output"), settings.get("output"))
        duplicates = normalize_duplicates(payload.get("duplicates") or settings.get("duplicates"))
    except ConfigError as exc:
        raise ApiError(400, "VALIDATION_ERROR", str(exc), {"field": exc.field} if exc.field else None)
    confirm_replace = payload.get("confirm_replace") is True
    if duplicates["policy"] == "replace" and not confirm_replace:
        raise ApiError(
            400, "REPLACE_CONFIRMATION_REQUIRED",
            "Para reemplazar archivos existentes debes confirmar la acción explícitamente.",
        )
    playlist_title = _safe_text(payload.get("playlist_title"), limit=300)
    config = {
        "mode": mode,
        "profile": profile,
        "audio": audio,
        "video": video,
        "output": output,
        "duplicates": duplicates,
        "playlist_title": playlist_title,
        "confirm_replace": confirm_replace,
    }
    return config


class Application:
    def __init__(
        self,
        *,
        settings: SettingsStore | None = None,
        archive: ArchiveStore | None = None,
        inspections: InspectionManager | None = None,
        jobs: JobManager | None = None,
        token: str | None = None,
        port: int = 8765,
        start_ts: float | None = None,
    ):
        self.settings = settings or SettingsStore()
        self.archive = archive or ArchiveStore()
        self.inspections = inspections or InspectionManager()
        self.jobs = jobs or JobManager(archive=self.archive)
        self.token = token or secrets.token_urlsafe(32)
        self.port = port
        self.start_ts = start_ts or time.time()
        self._deps: dict[str, Any] | None = None
        self._deps_lock = threading.Lock()

    # ------------------------------------------------------------------ health/env

    def dependencies(self, refresh: bool = False) -> dict[str, Any]:
        with self._deps_lock:
            if self._deps is not None and not refresh:
                return self._deps
            specs = [
                ("yt_dlp", "yt-dlp", "yt-dlp"),
                ("ffmpeg", "ffmpeg", "ffmpeg"),
                ("ffprobe", "ffprobe", "ffprobe"),
                ("deno", "deno", "deno"),
                ("node", "node", "node"),
                ("bun", "bun", "bun"),
                ("quickjs", "qjs", "quickjs"),
                ("xdg_open", "xdg-open", None),
            ]
            deps: dict[str, Any] = {}
            for key, binary, version_flag in specs:
                path = shutil.which(binary)
                version = None
                if path:
                    if key == "yt_dlp":
                        version = ytdlp_version()
                    elif version_flag is not None:
                        version = command_version(path)
                    else:
                        version = "disponible"
                deps[key] = {
                    "name": binary,
                    "available": bool(path),
                    "path": path,
                    "version": version,
                }
            try:
                from importlib.util import find_spec

                deps["mutagen"] = {
                    "name": "mutagen",
                    "available": bool(find_spec("mutagen")),
                    "version": "opcional",
                }
            except Exception:
                deps["mutagen"] = {"name": "mutagen", "available": False, "version": None}
            self._deps = deps
            return deps

    def diagnostics(self, deps: dict[str, Any] | None = None) -> dict[str, Any]:
        deps = deps or self.dependencies(refresh=True)
        warnings: list[str] = []
        required = ("yt_dlp", "ffmpeg", "ffprobe")
        missing = [deps[key]["name"] for key in required if not deps[key]["available"]]
        if missing:
            warnings.append("Faltan dependencias obligatorias: " + ", ".join(missing) + ".")
        if not deps.get("deno", {}).get("available"):
            if deps.get("node", {}).get("available"):
                warnings.append(
                    "Deno no está instalado. Node está disponible, pero yt-dlp no lo usa "
                    "por defecto; algunas calidades de YouTube pueden faltar."
                )
            else:
                warnings.append(
                    "No hay Deno ni otro runtime JavaScript habilitado. Algunas calidades "
                    "de YouTube pueden faltar hasta instalar uno compatible."
                )
        if not deps.get("xdg_open", {}).get("available"):
            warnings.append("xdg-open no está disponible; el botón Abrir carpeta no funcionará.")
        return {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "architecture": platform.machine(),
            "warnings": warnings,
            "js_runtimes": {
                key: deps[key] for key in ("deno", "node", "bun", "quickjs") if key in deps
            },
        }

    def health(self, refresh: bool = False) -> dict[str, Any]:
        deps = self.dependencies(refresh=refresh)
        required = ("yt_dlp", "ffmpeg", "ffprobe")
        ok = all(deps[key]["available"] for key in required)
        return {
            "app": "ytmusic-web",
            "name": APP_TITLE,
            "version": VERSION,
            "status": "ok" if ok else "degraded",
            "ok": ok,
            "dependencies": deps,
            "diagnostics": self.diagnostics(deps=deps),
            "uptime_seconds": int(time.time() - self.start_ts),
            "server_time": _now_iso(),
            "port": self.port,
        }

    def env(self) -> dict[str, Any]:
        settings = self.settings.get()
        try:
            mounts = list_mounts()
        except Exception:
            logger.exception("No se pudieron leer los montajes")
            mounts = []
        default_dir = settings["output"]["directory"]
        try:
            default_info = destination_info(default_dir, create=False)
        except StorageError:
            default_info = None
        return {
            "platform": "linux",
            "python": sys.version.split()[0],
            "home": str(Path.home()),
            "user": os.environ.get("USER") or os.environ.get("LOGNAME") or "",
            "default_output": default_dir,
            "default_info": default_info,
            "mounts": mounts,
            "allowed_roots": allowed_roots(),
            "paths": {
                "config": str(config_dir()),
                "data": str(data_dir()),
                "cache": str(cache_dir()),
                "settings": str(self.settings.path),
                "archive": str(self.archive.path),
            },
            "limits": {
                "max_items": MAX_ITEMS,
                "max_body_bytes": MAX_BODY_BYTES,
                "fat32_max_file": FAT32_MAX_FILE,
                "max_active_jobs": MAX_ACTIVE_JOBS,
                "max_inspection_entries": 1000,
            },
            "archive": self.archive.stats(),
            "server_time": _now_iso(),
        }

    # ------------------------------------------------------------------ API helpers

    def api_inspect_start(self, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        url = payload.get("url")
        if not isinstance(url, str):
            raise ApiError(400, "VALIDATION_ERROR", "Falta la URL de YouTube.")
        try:
            validate_youtube_url(url)
        except InspectionError as exc:
            raise ApiError(400, exc.code, str(exc))
        settings = self.settings.get()["inspection"]
        max_entries = payload.get("max_entries", settings["max_entries"])
        timeout = payload.get("timeout", settings["timeout"])
        try:
            inspection_cfg = normalize_inspection({
                "max_entries": max_entries,
                "timeout": timeout,
            })
        except ConfigError as exc:
            raise ApiError(400, "VALIDATION_ERROR", str(exc))
        snapshot = self.inspections.start(
            url,
            max_entries=inspection_cfg["max_entries"],
            timeout=float(inspection_cfg["timeout"]),
        )
        if payload.get("wait") is True:
            waited = self.inspections.wait(snapshot["inspection_id"], timeout=float(inspection_cfg["timeout"]) + 10)
            if waited:
                status = 200 if waited["status"] in ("completed", "failed", "cancelled") else 202
                return status, waited
        return 202, snapshot

    def api_inspect_get(self, inspection_id: str) -> dict[str, Any]:
        if not API_ID.match(inspection_id):
            raise ApiError(400, "VALIDATION_ERROR", "ID de inspección no válido.")
        snapshot = self.inspections.get(inspection_id)
        if not snapshot:
            raise ApiError(404, "NOT_FOUND", "La inspección no existe o expiró.")
        return snapshot

    def api_inspect_cancel(self, inspection_id: str) -> dict[str, Any]:
        snapshot = self.inspections.cancel(inspection_id)
        if not snapshot:
            raise ApiError(404, "NOT_FOUND", "La inspección no existe o expiró.")
        return snapshot

    def api_jobs_list(self, query: dict[str, list[str]]) -> dict[str, Any]:
        try:
            limit = int((query.get("limit") or ["20"])[0])
        except ValueError:
            limit = 20
        limit = max(1, min(limit, 100))
        jobs = self.jobs.list_jobs(limit=limit)
        active = self.jobs.active_job()
        return {"jobs": jobs, "active_job_id": active["job_id"] if active else None}

    def api_job_get(self, job_id: str, query: dict[str, list[str]]) -> dict[str, Any]:
        if not API_ID.match(job_id):
            raise ApiError(400, "VALIDATION_ERROR", "ID de trabajo no válido.")
        try:
            cursor = int((query.get("cursor") or ["0"])[0])
        except ValueError:
            cursor = 0
        include_logs = (query.get("logs") or ["1"])[0] not in ("0", "false", "no")
        snapshot = self.jobs.snapshot(job_id, cursor=max(0, cursor), include_logs=include_logs)
        if not snapshot:
            raise ApiError(404, "NOT_FOUND", "El trabajo no existe o expiró.")
        return snapshot

    def api_jobs_create(self, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        raw_items = payload.get("items")
        if not isinstance(raw_items, list) or not raw_items:
            raise ApiError(400, "VALIDATION_ERROR", "Selecciona al menos una canción.")
        if len(raw_items) > MAX_ITEMS:
            raise ApiError(400, "TOO_MANY_ITEMS", f"El máximo es {MAX_ITEMS} canciones por trabajo.")
        active = [job for job in self.jobs.list_jobs(limit=100)
                  if job["status"] in ("queued", "running", "cancelling")]
        if len(active) >= MAX_ACTIVE_JOBS:
            raise ApiError(429, "TOO_MANY_JOBS", "Hay demasiados trabajos en cola; espera a que terminen.")
        items = [_item_from_payload(raw, index) for index, raw in enumerate(raw_items)]
        config = build_job_config(payload, self.settings.get())
        destination = config["output"]["directory"]
        try:
            info = destination_info(destination, create=False)
        except StorageError as exc:
            raise ApiError(400, exc.code, str(exc))
        if not info["writable"]:
            raise ApiError(400, "PERMISSION_DENIED", "El destino no es escribible.")
        try:
            capacity = check_capacity(destination, items, config)
        except StorageError as exc:
            raise ApiError(400, exc.code, str(exc))
        if capacity["errors"]:
            first = capacity["errors"][0]
            raise ApiError(409, first["code"], first["message"], {
                "storage": capacity["storage"],
                "estimate": capacity["estimate"],
            })
        job = self.jobs.create_job(items, config)
        logger.info("Trabajo %s creado con %d elementos", job.id, len(items))
        return 202, {
            "job_id": job.id,
            "status": job.status,
            "items": len(items),
            "estimate": capacity["estimate"],
            "storage": capacity["storage"],
        }

    # ------------------------------------------------------------------ settings

    def api_settings_get(self) -> dict[str, Any]:
        return self.settings.get()

    def api_settings_put(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            return self.settings.update(payload)
        except ConfigError as exc:
            raise ApiError(400, "VALIDATION_ERROR", str(exc), {"field": exc.field} if exc.field else None)
        except OSError as exc:
            raise ApiError(500, "SETTINGS_WRITE_FAILED", f"No se pudieron guardar las preferencias: {exc}")

    # ------------------------------------------------------------------ storage

    def api_storage(self) -> dict[str, Any]:
        settings = self.settings.get()
        return {
            "mounts": list_mounts(),
            "roots": allowed_roots(),
            "default_output": settings["output"]["directory"],
            "fat32_max_file": FAT32_MAX_FILE,
        }

    def api_storage_browse(self, payload: dict[str, Any]) -> dict[str, Any]:
        path = payload.get("path")
        if path is not None and not isinstance(path, str):
            raise ApiError(400, "VALIDATION_ERROR", "La ruta debe ser texto.")
        try:
            return browse(path or self.settings.get()["output"]["directory"])
        except StorageError as exc:
            raise ApiError(403 if exc.code == "FORBIDDEN_PATH" else 400, exc.code, str(exc))

    def api_storage_create(self, payload: dict[str, Any]) -> dict[str, Any]:
        parent = payload.get("parent")
        name = payload.get("name")
        if not isinstance(parent, str) or not isinstance(name, str):
            raise ApiError(400, "VALIDATION_ERROR", "Faltan la carpeta padre y el nombre.")
        try:
            path = create_folder(parent, name)
            return {"path": path, "storage": destination_info(path, create=False)}
        except StorageError as exc:
            raise ApiError(400, exc.code, str(exc))

    def api_storage_check(self, payload: dict[str, Any]) -> dict[str, Any]:
        path = payload.get("path")
        if not isinstance(path, str) or not path.strip():
            raise ApiError(400, "VALIDATION_ERROR", "Falta la ruta a comprobar.")
        try:
            info = destination_info(path, create=False)
        except StorageError as exc:
            raise ApiError(400, exc.code, str(exc))
        items = payload.get("items")
        estimate = None
        config = None
        if isinstance(items, list) and items:
            try:
                config = build_job_config(payload, self.settings.get())
                estimate = check_capacity(path, items, config)
            except (ApiError, StorageError):
                estimate = None
        return {"storage": info, "capacity": estimate}

    def api_storage_open(self, payload: dict[str, Any]) -> dict[str, Any]:
        path = payload.get("path")
        if not isinstance(path, str) or not path.strip():
            raise ApiError(400, "VALIDATION_ERROR", "Falta la carpeta.")
        try:
            open_in_file_manager(path)
        except StorageError as exc:
            raise ApiError(400, exc.code, str(exc))
        return {"path": os.path.abspath(os.path.expanduser(path))}

    def shutdown(self) -> None:
        try:
            self.inspections.shutdown()
        finally:
            try:
                self.jobs.shutdown()
            finally:
                terminate_all()


class RequestHandler(BaseHTTPRequestHandler):
    server_version = f"YTMusicWeb/{VERSION}"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    @property
    def app(self) -> Application:
        return self.server.app  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args: Any) -> None:
        logger.debug("HTTP %s - %s", self.address_string(), fmt % args)

    # ------------------------------------------------------------------ dispatch

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_PUT(self) -> None:
        self._dispatch("PUT")

    def do_DELETE(self) -> None:
        self._send_error(ApiError(405, "METHOD_NOT_ALLOWED", "Método no permitido."))

    def do_OPTIONS(self) -> None:
        self._send_error(ApiError(405, "METHOD_NOT_ALLOWED", "No se admite CORS desde orígenes externos."))

    def _dispatch(self, method: str) -> None:
        try:
            self._route(method)
        except ApiError as exc:
            self._send_error(exc)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception:
            logger.exception("Error no controlado en %s %s", method, self.path)
            self._send_error(ApiError(500, "INTERNAL_ERROR", "Error interno del servidor."))

    def _route(self, method: str) -> None:
        self._check_host()
        parsed = urlsplit(self.path)
        path = parsed.path
        if path == "/" or path == "/index.html":
            if method != "GET":
                raise ApiError(405, "METHOD_NOT_ALLOWED", "Método no permitido.")
            self._serve_index()
            return
        if path in STATIC_FILES:
            if method != "GET":
                raise ApiError(405, "METHOD_NOT_ALLOWED", "Método no permitido.")
            self._serve_static(STATIC_FILES[path])
            return
        if path.startswith("/assets/"):
            if method != "GET":
                raise ApiError(405, "METHOD_NOT_ALLOWED", "Método no permitido.")
            name = path[len("/assets/"):]
            if not SAFE_ASSET.match(name) or name.startswith("."):
                raise ApiError(404, "NOT_FOUND", "Recurso no encontrado.")
            self._serve_asset(name)
            return
        if path.startswith("/api/"):
            self._dispatch_api(method, path, parse_qs(parsed.query))
            return
        raise ApiError(404, "NOT_FOUND", "Ruta no encontrada.")

    def _dispatch_api(self, method: str, path: str, query: dict[str, list[str]]) -> None:
        if path != "/api/health":
            self._check_origin()
            self._check_token()
        elif method != "GET":
            raise ApiError(405, "METHOD_NOT_ALLOWED", "Método no permitido.")

        if path == "/api/health" and method == "GET":
            refresh = (query.get("refresh") or ["0"])[0] not in ("", "0", "false", "no")
            self._send_ok(self.app.health(refresh=refresh))
            return
        if path == "/api/env" and method == "GET":
            self._send_ok(self.app.env())
            return
        if path == "/api/profiles" and method == "GET":
            self._send_ok({"profiles": list_profiles(), "custom": get_profile("custom")})
            return
        if path == "/api/settings":
            if method == "GET":
                self._send_ok(self.app.api_settings_get())
                return
            if method == "PUT":
                payload = self._read_json()
                self._send_ok(self.app.api_settings_put(payload))
                return
            raise ApiError(405, "METHOD_NOT_ALLOWED", "Método no permitido.")
        if path == "/api/storage" and method == "GET":
            self._send_ok(self.app.api_storage())
            return
        if path == "/api/storage/browse" and method == "POST":
            self._send_ok(self.app.api_storage_browse(self._read_json()))
            return
        if path == "/api/storage/create" and method == "POST":
            self._send_ok(self.app.api_storage_create(self._read_json()))
            return
        if path == "/api/storage/check" and method == "POST":
            self._send_ok(self.app.api_storage_check(self._read_json()))
            return
        if path == "/api/storage/open" and method == "POST":
            self._send_ok(self.app.api_storage_open(self._read_json()))
            return
        if path == "/api/inspect":
            if method != "POST":
                raise ApiError(405, "METHOD_NOT_ALLOWED", "Método no permitido.")
            status, data = self.app.api_inspect_start(self._read_json())
            self._send_json(status, {"success": True, "data": data})
            return
        match = re.match(r"^/api/inspect/([A-Za-z0-9-]{8,80})$", path)
        if match:
            if method == "GET":
                self._send_ok(self.app.api_inspect_get(match.group(1)))
                return
            raise ApiError(405, "METHOD_NOT_ALLOWED", "Método no permitido.")
        match = re.match(r"^/api/inspect/([A-Za-z0-9-]{8,80})/cancel$", path)
        if match and method == "POST":
            self._consume_body()
            self._send_ok(self.app.api_inspect_cancel(match.group(1)))
            return
        if path == "/api/jobs":
            if method == "GET":
                self._send_ok(self.app.api_jobs_list(query))
                return
            if method == "POST":
                status, data = self.app.api_jobs_create(self._read_json())
                self._send_json(status, {"success": True, "data": data})
                return
            raise ApiError(405, "METHOD_NOT_ALLOWED", "Método no permitido.")
        match = re.match(r"^/api/jobs/([A-Za-z0-9-]{8,80})$", path)
        if match:
            if method == "GET":
                self._send_ok(self.app.api_job_get(match.group(1), query))
                return
            raise ApiError(405, "METHOD_NOT_ALLOWED", "Método no permitido.")
        match = re.match(r"^/api/jobs/([A-Za-z0-9-]{8,80})/cancel$", path)
        if match and method == "POST":
            self._consume_body()
            job = self.app.jobs.get(match.group(1))
            if not job:
                raise ApiError(404, "NOT_FOUND", "El trabajo no existe.")
            if job.status in TERMINAL_STATUSES:
                raise ApiError(409, "JOB_FINISHED", "El trabajo ya terminó.")
            if job.cancel():
                self._send_ok({"job_id": job.id, "cancel_requested": True, "status": job.status})
            else:
                raise ApiError(409, "JOB_FINISHED", "El trabajo ya terminó.")
            return
        match = re.match(r"^/api/jobs/([A-Za-z0-9-]{8,80})/retry$", path)
        if match and method == "POST":
            self._consume_body()
            try:
                job = self.app.jobs.retry(match.group(1))
            except KeyError as exc:
                raise ApiError(404, "NOT_FOUND", str(exc))
            except ValueError as exc:
                raise ApiError(409, "RETRY_NOT_AVAILABLE", str(exc))
            self._send_json(202, {"success": True, "data": {
                "job_id": job.id, "status": job.status, "retry_of": match.group(1),
            }})
            return
        raise ApiError(404, "NOT_FOUND", "Ruta de API no encontrada.")

    # ------------------------------------------------------------------ security

    def _check_host(self) -> None:
        host = self.headers.get("Host")
        if not host:
            raise ApiError(400, "INVALID_HOST", "Falta la cabecera Host.")
        parsed = urlsplit("//" + host)
        hostname = (parsed.hostname or "").lower()
        try:
            port = parsed.port
        except ValueError:
            raise ApiError(403, "INVALID_HOST", "Host no permitido.")
        expected_port = self.server.server_port  # type: ignore[attr-defined]
        if hostname not in ("127.0.0.1", "localhost") or port != expected_port:
            raise ApiError(403, "INVALID_HOST", "Host no permitido. Abre la aplicación en 127.0.0.1.")
        fetch_site = (self.headers.get("Sec-Fetch-Site") or "").lower()
        if fetch_site == "cross-site":
            raise ApiError(403, "CROSS_SITE", "No se aceptan peticiones desde otros sitios.")

    def _check_origin(self) -> None:
        origin = self.headers.get("Origin")
        referer = self.headers.get("Referer")
        port = self.server.server_port  # type: ignore[attr-defined]
        allowed = {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}
        candidate = origin
        if not candidate and referer:
            parsed = urlsplit(referer)
            candidate = f"{parsed.scheme}://{parsed.netloc}"
        if candidate and candidate.rstrip("/") not in allowed:
            raise ApiError(403, "INVALID_ORIGIN", "Origen no permitido.")
        # Comprueba también que el referer, si existe, sea del mismo origen.
        if referer:
            parsed = urlsplit(referer)
            origin_from_referer = f"{parsed.scheme}://{parsed.netloc}"
            if origin_from_referer not in allowed:
                raise ApiError(403, "INVALID_ORIGIN", "Referer no permitido.")

    def _check_token(self) -> None:
        token = self.headers.get("X-YTMusic-Token") or ""
        if not token or not secrets.compare_digest(token, self.app.token):
            raise ApiError(401, "UNAUTHORIZED", "Token de sesión ausente o inválido. Recarga la página.")

    # ------------------------------------------------------------------ bodies/files

    def _read_json(self) -> dict[str, Any]:
        content_type = (self.headers.get("Content-Type") or "").lower()
        if not content_type.startswith("application/json"):
            raise ApiError(415, "UNSUPPORTED_MEDIA_TYPE", "Se requiere Content-Type: application/json.")
        length_header = self.headers.get("Content-Length")
        if length_header is None:
            raise ApiError(411, "LENGTH_REQUIRED", "Falta Content-Length.")
        try:
            length = int(length_header)
        except ValueError:
            raise ApiError(400, "INVALID_REQUEST", "Content-Length no válido.")
        if length < 0:
            raise ApiError(400, "INVALID_REQUEST", "Content-Length no válido.")
        if length > MAX_BODY_BYTES:
            raise ApiError(413, "PAYLOAD_TOO_LARGE", f"El cuerpo supera {MAX_BODY_BYTES} bytes.")
        if (self.headers.get("Transfer-Encoding") or "").lower() == "chunked":
            raise ApiError(411, "LENGTH_REQUIRED", "No se admiten cuerpos chunked.")
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        if len(raw) != length:
            raise ApiError(400, "INVALID_REQUEST", "El cuerpo de la petición está incompleto.")
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ApiError(400, "INVALID_JSON", "El cuerpo no es JSON UTF-8 válido.")
        if not isinstance(payload, dict):
            raise ApiError(400, "INVALID_JSON", "El cuerpo JSON debe ser un objeto.")
        return payload

    def _consume_body(self) -> None:
        """Consume un cuerpo opcional para no contaminar la conexión keep-alive."""
        length_header = self.headers.get("Content-Length")
        if not length_header:
            return
        try:
            length = int(length_header)
        except ValueError:
            raise ApiError(400, "INVALID_REQUEST", "Content-Length no válido.")
        if length < 0 or length > MAX_BODY_BYTES:
            raise ApiError(413, "PAYLOAD_TOO_LARGE", f"El cuerpo supera {MAX_BODY_BYTES} bytes.")
        if (self.headers.get("Transfer-Encoding") or "").lower() == "chunked":
            raise ApiError(411, "LENGTH_REQUIRED", "No se admiten cuerpos chunked.")
        if length:
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ApiError(400, "INVALID_REQUEST", "El cuerpo de la petición está incompleto.")

    def _content_security_policy(self) -> str:
        return (
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: https:; "
            "connect-src 'self'; "
            "font-src 'self'; "
            "media-src 'none'; "
            "object-src 'none'; "
            "base-uri 'none'; "
            "form-action 'self'; "
            "frame-ancestors 'none'"
        )

    def _security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        self.send_header("Content-Security-Policy", self._content_security_policy())
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Vary", "Origin")

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            if self.close_connection:
                self.send_header("Connection", "close")
            self._security_headers()
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _send_ok(self, data: Any, status: int = 200) -> None:
        self._send_json(status, {"success": True, "data": data})

    def _send_error(self, error: ApiError) -> None:
        # Ante un error no se reutiliza la conexión: puede quedar un cuerpo sin
        # consumir y el siguiente request se interpretaría mal.
        self.close_connection = True
        self._send_json(error.status, error.payload())

    def _serve_index(self) -> None:
        path = web_dir() / "index.html"
        if not path.is_file():
            raise ApiError(500, "UI_MISSING", "No se encontró web/index.html.")
        html = path.read_text(encoding="utf-8")
        html = html.replace("__YTMUSIC_TOKEN__", self.app.token)
        html = html.replace("__YTMUSIC_VERSION__", VERSION)
        data = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self._security_headers()
        # La página solo se sirve en local; no se cachea para inyectar el token actual.
        self.end_headers()
        self.wfile.write(data)

    def _serve_static(self, filename: str) -> None:
        path = web_dir() / filename
        if not path.is_file():
            raise ApiError(404, "NOT_FOUND", "Recurso no encontrado.")
        content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self._security_headers()
        self.end_headers()
        self.wfile.write(data)

    def _serve_asset(self, name: str) -> None:
        base = (web_dir() / "assets").resolve()
        path = (base / name).resolve()
        if base not in path.parents or not path.is_file():
            raise ApiError(404, "NOT_FOUND", "Recurso no encontrado.")
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self._security_headers()
        self.end_headers()
        self.wfile.write(data)

    def handle_one_request(self) -> None:
        try:
            super().handle_one_request()
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True


class AppHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address, handler_class, app: Application):
        super().__init__(server_address, handler_class)
        self.app = app

    def handle_error(self, request, client_address) -> None:
        logger.exception("Error atendiendo petición de %s", client_address)


def create_server(app: Application, host: str = "127.0.0.1", port: int = 8765) -> AppHTTPServer:
    server = AppHTTPServer((host, port), RequestHandler, app)
    app.port = server.server_port
    return server


def _existing_instance(port: int) -> dict[str, Any] | None:
    import urllib.request

    try:
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/health",
            headers={"Accept": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=1.5) as response:
            payload = json.loads(response.read().decode("utf-8"))
        if isinstance(payload, dict) and payload.get("data", {}).get("app") == "ytmusic-web":
            return payload.get("data")
    except Exception:
        return None
    return None


def _configure_logging(debug: bool) -> None:
    level = logging.DEBUG if debug else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if not debug:
        logging.getLogger("ytmusic_web.process").setLevel(logging.WARNING)
    try:
        from logging.handlers import RotatingFileHandler

        log_dir = cache_dir()
        log_dir.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            log_dir / "app.log", maxBytes=1_048_576, backupCount=3, encoding="utf-8"
        )
        handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)s %(name)s: %(message)s"
        ))
        handler.setLevel(level)
        logging.getLogger().addHandler(handler)
    except OSError:
        # El log persistente es opcional; la consola sigue funcionando.
        pass


def _add_user_runtime_paths(home: Path | None = None) -> None:
    """Añade rutas de instalación local (Deno) sin depender del shell.

    El instalador oficial de Deno coloca el binario en ``~/.deno/bin``. Los
    lanzadores gráficos y algunos servicios no heredan esa ruta del perfil del
    usuario, así que la app la añade a su propio PATH antes de detectar
    dependencias y de ejecutar yt-dlp. No instala nada ni modifica archivos del
    sistema.
    """
    base = home or Path.home()
    directory = base / ".deno" / "bin"
    if not (directory / "deno").is_file():
        return
    parts = [part for part in os.environ.get("PATH", "").split(os.pathsep) if part]
    if str(directory) not in parts:
        os.environ["PATH"] = os.pathsep.join([str(directory), *parts])


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        prog="ytmusic-web",
        description="YTMusic Web: descarga y organiza audio/video de YouTube en local.",
    )
    parser.add_argument("--port", type=int, default=int(os.environ.get("YTMUSIC_WEB_PORT", "8765")),
                        help="puerto local (por defecto 8765)")
    parser.add_argument("--no-browser", action="store_true", help="no abrir el navegador automáticamente")
    parser.add_argument("--debug", action="store_true", help="registro detallado")
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    parser.add_argument("--check-deps", action="store_true", help="verificar dependencias y salir")
    args = parser.parse_args(argv)
    _configure_logging(args.debug)

    if not 1 <= args.port <= 65535:
        print("error: el puerto debe estar entre 1 y 65535", file=sys.stderr)
        return 2
    if args.port < 1024 and os.geteuid() != 0:
        print("aviso: los puertos <1024 pueden requerir privilegios; usando el puerto indicado.", file=sys.stderr)

    _add_user_runtime_paths()
    app = Application(port=args.port)
    if args.check_deps:
        health = app.health()
        for key, dep in health["dependencies"].items():
            mark = "ok" if dep["available"] else "FALTA/opcional"
            print(f"  [{mark}] {dep['name']}: {dep.get('version') or ''}")
        return 0 if health["ok"] else 1

    existing = _existing_instance(args.port)
    if existing:
        print(f"YTMusic Web ya está en http://127.0.0.1:{args.port}/ (versión {existing.get('version')})", flush=True)
        if not args.no_browser:
            webbrowser.open(f"http://127.0.0.1:{args.port}/")
        return 0

    try:
        server = create_server(app, port=args.port)
    except OSError as exc:
        print(f"error: no se pudo escuchar en 127.0.0.1:{args.port}: {exc}", file=sys.stderr)
        return 1

    url = f"http://127.0.0.1:{server.server_port}/"
    missing = [name for name, dep in app.health()["dependencies"].items()
               if name in ("yt_dlp", "ffmpeg", "ffprobe") and not dep["available"]]
    if missing:
        print("aviso: faltan dependencias obligatorias: " + ", ".join(missing), file=sys.stderr)
        print("       La interfaz arrancará, pero las descargas fallarán hasta instalarlas.", file=sys.stderr)
    print(f"YTMusic Web {VERSION} en {url}", flush=True)
    print("Pulsa Ctrl+C para detener el servidor.", flush=True)
    if not args.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()

    stop_event = threading.Event()

    def stop_handler(signum, frame):  # noqa: ARG001
        stop_event.set()

    signals = [signal.SIGINT, signal.SIGTERM]
    if hasattr(signal, "SIGHUP"):
        signals.append(signal.SIGHUP)
    for sig in signals:
        try:
            signal.signal(sig, stop_handler)
        except (ValueError, OSError):
            pass

    thread = threading.Thread(target=server.serve_forever, daemon=True, name="ytmw-http")
    thread.start()
    try:
        while not stop_event.wait(0.5):
            pass
    except KeyboardInterrupt:
        stop_event.set()
    print("\nDeteniendo YTMusic Web…", flush=True)
    try:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    finally:
        app.shutdown()
    print("Servidor detenido.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

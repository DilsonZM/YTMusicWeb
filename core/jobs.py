# -*- coding: utf-8 -*-
"""Gestor thread-safe de trabajos con un único trabajador serial."""

from __future__ import annotations

import copy
import logging
import queue
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from . import utc_now
from .archive import ArchiveStore
from .pipeline import ItemOutcome, MediaProcessor, PipelineContext
from .process_runner import terminate_all
from .storage import StorageError, cleanup_empty_job_workspace, cleanup_stale_workspaces, ensure_destination

logger = logging.getLogger("ytmusic_web.jobs")

TERMINAL_STATUSES = {"completed", "completed_with_errors", "cancelled", "failed"}
ITEM_STATUSES = {
    "pending", "inspecting", "downloading", "converting", "enriching", "tagging",
    "validating", "saving", "completed", "skipped", "failed", "cancelled",
}
ACTIVE_ITEM_STATUSES = {"inspecting", "downloading", "converting", "enriching", "tagging",
                        "validating", "saving"}
STAGE_LABELS = {
    "download": "Descargando",
    "inspect": "Inspeccionando",
    "enrich": "Enriqueciendo metadatos",
    "convert": "Convirtiendo",
    "tag": "Etiquetando",
    "validate": "Validando",
    "save": "Guardando",
    "done": "Completado",
}
STATUS_LABELS = {
    "queued": "En cola",
    "running": "En curso",
    "cancelling": "Cancelando",
    "completed": "Completado",
    "completed_with_errors": "Completado con errores",
    "cancelled": "Cancelado",
    "failed": "Fallido",
}

LOG_CAPACITY = 4000
JOB_RETENTION = 40


@dataclass
class Job:
    id: str
    config: dict[str, Any]
    items: list[dict[str, Any]]
    retry_of: str | None = None
    status: str = "queued"
    created_at: str = field(default_factory=utc_now)
    created_ts: float = field(default_factory=time.time)
    started_at: str | None = None
    started_ts: float | None = None
    finished_at: str | None = None
    finished_ts: float | None = None
    error: dict[str, Any] | None = None
    current_item_id: str | None = None
    cancel_event: threading.Event = field(default_factory=threading.Event)
    lock: threading.RLock = field(default_factory=threading.RLock)
    logs: list[dict[str, Any]] = field(default_factory=list)
    first_seq: int = 1
    next_seq: int = 1
    dropped_logs: int = 0

    def log(self, level: str, message: str, item_id: str | None = None) -> None:
        level = level.upper()
        if level not in ("INFO", "SUCCESS", "WARNING", "ERROR", "DEBUG"):
            level = "INFO"
        message = str(message)[:4000]
        with self.lock:
            entry = {
                "seq": self.next_seq,
                "ts": utc_now(),
                "level": level,
                "message": message,
                "item_id": item_id,
            }
            self.logs.append(entry)
            self.next_seq += 1
            while len(self.logs) > LOG_CAPACITY:
                self.logs.pop(0)
                self.first_seq = self.logs[0]["seq"] if self.logs else self.next_seq
                self.dropped_logs += 1

    def _logs_snapshot(self, cursor: int = 0) -> dict[str, Any]:
        if not isinstance(cursor, int) or cursor < 0:
            cursor = 0
        truncated = bool(self.dropped_logs) and cursor < self.first_seq
        entries = [dict(entry) for entry in self.logs if entry["seq"] > cursor]
        return {
            "entries": entries,
            "next_cursor": self.next_seq - 1,
            "first_cursor": self.first_seq,
            "truncated": truncated,
            "dropped": self.dropped_logs,
            "capacity": LOG_CAPACITY,
        }

    def cancel(self) -> bool:
        with self.lock:
            if self.status in TERMINAL_STATUSES:
                return False
            self.cancel_event.set()
            if self.status == "queued":
                self.status = "cancelled"
                self.finished_at = utc_now()
                self.finished_ts = time.time()
                for item in self.items:
                    if item["status"] == "pending":
                        item["status"] = "cancelled"
                        item["message"] = "Cancelado antes de empezar"
                self.log("WARNING", "Trabajo cancelado antes de comenzar.")
            else:
                self.status = "cancelling"
                self.log("WARNING", "Cancelación solicitada; terminando el proceso actual de forma segura…")
            return True

    def item(self, item_id: str) -> dict[str, Any] | None:
        for item in self.items:
            if item["item_id"] == item_id:
                return item
        return None

    def update_item(self, item_id: str, **fields: Any) -> None:
        with self.lock:
            item = self.item(item_id)
            if item is None:
                return
            status = fields.pop("status", None)
            if status:
                if status not in ITEM_STATUSES:
                    logger.warning("Estado de ítem desconocido: %s", status)
                elif status != item.get("status"):
                    now = time.monotonic()
                    previous = item.get("status", "pending")
                    since = item.get("_status_since")
                    if previous not in ("pending", "completed", "failed", "cancelled", "skipped") and since:
                        elapsed_stage = max(0.0, now - float(since))
                        timings = item.setdefault("timings", {})
                        timings[previous] = round(float(timings.get(previous, 0.0)) + elapsed_stage, 3)
                    item["status"] = status
                    item["_status_since"] = now
                if status in TERMINAL_STATUSES and item.get("progress", {}).get("percent") is None:
                    item["progress"]["percent"] = 100.0 if status == "completed" else None
            message = fields.pop("message", None)
            if message is not None:
                item["message"] = str(message)[:500]
            for key, value in fields.items():
                if key in ("error", "warnings", "duration", "workdir"):
                    item[key] = value
            if status in ("completed", "skipped") and item.get("progress"):
                item["progress"]["percent"] = 100.0
                item["progress"]["indeterminate"] = False
                item["progress"]["stage"] = "done"

    def update_progress(self, item_id: str, **progress: Any) -> None:
        allowed = {
            "stage", "percent", "indeterminate", "downloaded_bytes", "total_bytes",
            "speed", "eta_seconds", "current_output",
        }
        with self.lock:
            item = self.item(item_id)
            if item is None:
                return
            current = item.setdefault("progress", {})
            if "percent" in progress and progress.get("percent") is None:
                # Una etapa sin medición no borra el último porcentaje conocido
                # del flujo; el indicador de etapa sigue siendo indeterminado.
                progress = dict(progress)
                progress.pop("percent", None)
            new_percent = progress.get("percent")
            current_percent = current.get("percent")
            if (
                new_percent is not None
                and current_percent is not None
                and float(new_percent) < float(current_percent)
            ):
                # El progreso de un elemento nunca retrocede (varias salidas,
                # cambios de etapa o reintentos internos).
                progress = dict(progress)
                progress.pop("percent", None)
            for key, value in progress.items():
                if key in allowed:
                    current[key] = value
            if progress.get("stage") not in (None, "download"):
                if "speed" not in progress:
                    current["speed"] = None
                if "eta_seconds" not in progress:
                    current["eta_seconds"] = None

    def add_output(self, item_id: str, output: dict[str, Any]) -> None:
        with self.lock:
            item = self.item(item_id)
            if item is None:
                return
            existing = item.setdefault("outputs", [])
            for old in existing:
                if old.get("path") == output.get("path") and old.get("kind") == output.get("kind"):
                    return
            existing.append(output)

    def _counts(self) -> dict[str, int]:
        counts = {"total": len(self.items), "completed": 0, "failed": 0, "skipped": 0,
                  "cancelled": 0, "pending": 0, "active": 0}
        for item in self.items:
            status = item.get("status", "pending")
            if status in counts:
                counts[status] += 1
            if status in ACTIVE_ITEM_STATUSES:
                counts["active"] += 1
            if status == "pending":
                counts["pending"] += 1
        counts["processed"] = counts["completed"] + counts["failed"] + counts["skipped"] + counts["cancelled"]
        return counts

    def _progress(self, counts: dict[str, int]) -> dict[str, Any]:
        total = counts["total"]
        if total == 0:
            percent = 100.0
        else:
            fraction = 0.0
            for item in self.items:
                status = item.get("status")
                if status in ("completed", "failed", "skipped", "cancelled"):
                    fraction += 1.0
                elif status in ACTIVE_ITEM_STATUSES:
                    item_percent = item.get("progress", {}).get("percent")
                    if item_percent is not None:
                        fraction += max(0.0, min(1.0, float(item_percent) / 100.0))
                    else:
                        fraction += 0.15
            percent = max(0.0, min(100.0, fraction / total * 100.0))
        if self.status in TERMINAL_STATUSES and self.status != "cancelled":
            percent = 100.0 if self.status in ("completed", "completed_with_errors") else percent
        current = self.item(self.current_item_id) if self.current_item_id else None
        current_progress = (current or {}).get("progress") or {}
        now = time.time()
        elapsed = (self.finished_ts or now) - (self.started_ts or self.created_ts)
        eta = None
        if counts["processed"] > 0 and total > counts["processed"] and elapsed > 0:
            avg = elapsed / counts["processed"]
            eta = avg * (total - counts["processed"])
        return {
            "percent": round(percent, 1),
            "approximate": True,
            "total": total,
            "processed": counts["processed"],
            "completed": counts["completed"],
            "failed": counts["failed"],
            "skipped": counts["skipped"],
            "cancelled": counts["cancelled"],
            "pending": counts["pending"],
            "active": counts["active"],
            "current_item_id": self.current_item_id,
            "current_item_title": (current or {}).get("title"),
            "current_stage": current_progress.get("stage"),
            "current_stage_label": STAGE_LABELS.get(current_progress.get("stage") or "", ""),
            "current_item_percent": current_progress.get("percent"),
            "current_item_indeterminate": current_progress.get("indeterminate", True),
            "download_speed": current_progress.get("speed"),
            "download_eta": current_progress.get("eta_seconds"),
            "elapsed_seconds": max(0, int(elapsed)),
            "eta_seconds": int(eta) if eta is not None else None,
        }

    def snapshot(self, *, cursor: int = 0, include_logs: bool = True) -> dict[str, Any]:
        with self.lock:
            counts = self._counts()
            progress = self._progress(counts)
            items = []
            files: list[dict[str, Any]] = []
            stage_totals: dict[str, float] = {}
            for item in self.items:
                item_copy = copy.deepcopy(item)
                item_copy.pop("_status_since", None)
                # No se exponen rutas internas salvo el espacio de trabajo de un
                # fallo, que el usuario necesita para recuperar la fuente.
                for stage, seconds in (item_copy.get("timings") or {}).items():
                    try:
                        stage_totals[stage] = round(stage_totals.get(stage, 0.0) + float(seconds), 3)
                    except (TypeError, ValueError):
                        continue
                items.append(item_copy)
                for output in item_copy.get("outputs") or []:
                    validation = output.get("validation") or {}
                    files.append({
                        "kind": output.get("kind"),
                        "path": output.get("path"),
                        "format": output.get("format"),
                        "size": output.get("size"),
                        "validated": output.get("validated"),
                        "cover_embedded": output.get("cover_embedded"),
                        "details": validation.get("details") or {},
                    })
            summary = {
                **counts,
                "files": files,
                "outputs": len(files),
                "bytes": sum(int(file.get("size") or 0) for file in files),
                "destination": (self.config.get("output") or {}).get("directory"),
                "elapsed_seconds": progress["elapsed_seconds"],
                "retry_of": self.retry_of,
                "timings": stage_totals,
            }
            payload = {
                "job_id": self.id,
                "status": self.status,
                "status_label": STATUS_LABELS.get(self.status, self.status),
                "created_at": self.created_at,
                "started_at": self.started_at,
                "finished_at": self.finished_at,
                "current_item_id": self.current_item_id,
                "config": copy.deepcopy(self.config),
                "items": items,
                "counts": counts,
                "progress": progress,
                "summary": summary,
                "error": copy.deepcopy(self.error),
                "retry_of": self.retry_of,
            }
            if include_logs:
                payload["logs"] = self._logs_snapshot(cursor)
            return payload


class JobManager:
    def __init__(
        self,
        *,
        archive: ArchiveStore | None = None,
        processor_factory: Callable[[], Any] | None = None,
    ):
        self.archive = archive or ArchiveStore()
        self.processor_factory = processor_factory or (
            lambda: MediaProcessor(archive=self.archive)
        )
        self._processor: Any = None
        self._lock = threading.RLock()
        self._jobs: dict[str, Job] = {}
        self._queue: queue.Queue[str] = queue.Queue()
        self._stop = threading.Event()
        self._worker = threading.Thread(target=self._work_loop, daemon=True, name="ytmw-worker")
        self._worker.start()

    # ------------------------------------------------------------------ public

    def create_job(self, items: list[dict[str, Any]], config: dict[str, Any],
                   *, retry_of: str | None = None) -> Job:
        if not items:
            raise ValueError("El trabajo no contiene canciones.")
        job = Job(
            id=str(uuid.uuid4()),
            config=copy.deepcopy(config),
            items=[_normalize_item(item) for item in items],
            retry_of=retry_of,
        )
        job.log("INFO", f"Trabajo en cola: {len(job.items)} elemento(s), destino {config['output']['directory']}.")
        with self._lock:
            self._jobs[job.id] = job
            self._enforce_retention()
        self._queue.put(job.id)
        return job

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def snapshot(self, job_id: str, *, cursor: int = 0, include_logs: bool = True) -> dict[str, Any] | None:
        job = self.get(job_id)
        if not job:
            return None
        return job.snapshot(cursor=cursor, include_logs=include_logs)

    def list_jobs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            jobs = sorted(self._jobs.values(), key=lambda job: job.created_ts, reverse=True)
        result = []
        for job in jobs[:max(1, min(limit, 100))]:
            snapshot = job.snapshot(include_logs=False)
            result.append({
                "job_id": snapshot["job_id"],
                "status": snapshot["status"],
                "status_label": snapshot["status_label"],
                "created_at": snapshot["created_at"],
                "finished_at": snapshot["finished_at"],
                "counts": snapshot["counts"],
                "progress": snapshot["progress"],
                "summary": snapshot["summary"],
                "retry_of": snapshot["retry_of"],
            })
        return result

    def active_job(self) -> dict[str, Any] | None:
        for job in self.list_jobs(limit=20):
            if job["status"] in ("queued", "running", "cancelling"):
                return job
        return None

    def cancel(self, job_id: str) -> bool:
        job = self.get(job_id)
        if not job:
            return False
        return job.cancel()

    def retry(self, job_id: str) -> Job:
        job = self.get(job_id)
        if not job:
            raise KeyError("Trabajo no encontrado.")
        with job.lock:
            if job.status not in TERMINAL_STATUSES:
                raise ValueError("El trabajo aún está activo; espera a que termine.")
            failed = [copy.deepcopy(item) for item in job.items if item.get("status") == "failed"]
            if not failed:
                raise ValueError("No hay canciones fallidas para reintentar.")
            config = copy.deepcopy(job.config)
            config["retry_of"] = job.id
            retry_items = []
            for item in failed:
                retry_items.append({
                    "client_key": item.get("client_key"),
                    "id": item.get("video_id") or item.get("id"),
                    "video_id": item.get("video_id"),
                    "title": item.get("title"),
                    "artist": item.get("artist"),
                    "channel": item.get("channel"),
                    "url": item.get("url"),
                    "duration": item.get("duration"),
                    "thumbnail": item.get("thumbnail"),
                    "available": item.get("available", True),
                })
        new_job = self.create_job(retry_items, config, retry_of=job_id)
        new_job.log("INFO", f"Reintento de {len(retry_items)} canción(es) fallida(s) del trabajo {job_id[:8]}.")
        return new_job

    def ensure_destination(self, config: dict[str, Any]) -> None:
        ensure_destination(config["output"]["directory"])

    def shutdown(self) -> None:
        self._stop.set()
        with self._lock:
            jobs = list(self._jobs.values())
        for job in jobs:
            if job.status in ("queued", "running", "cancelling"):
                job.cancel()
        terminate_all()
        if self._worker.is_alive():
            self._worker.join(timeout=10)

    # ------------------------------------------------------------------ worker

    def _work_loop(self) -> None:
        while not self._stop.is_set():
            try:
                job_id = self._queue.get(timeout=0.25)
            except queue.Empty:
                continue
            try:
                self._run_job(job_id)
            except Exception:
                logger.exception("Fallo inesperado en el trabajador")
                job = self.get(job_id)
                if job:
                    with job.lock:
                        job.status = "failed"
                        job.error = {"code": "WORKER_ERROR", "message": "Fallo inesperado del trabajador."}
                        job.finished_at = utc_now()
                        job.finished_ts = time.time()
                        job.log("ERROR", "Fallo inesperado del trabajador.")
            finally:
                self._queue.task_done()
                with self._lock:
                    self._enforce_retention()

    def _run_job(self, job_id: str) -> None:
        job = self.get(job_id)
        if job is None:
            return
        if job.status == "cancelled":
            return
        with job.lock:
            if job.cancel_event.is_set():
                job.status = "cancelled"
                job.finished_at = utc_now()
                job.finished_ts = time.time()
                return
            job.status = "running"
            job.started_at = utc_now()
            job.started_ts = time.time()
        job.log("INFO", "Comenzando trabajo.")
        destination = job.config["output"]["directory"]
        try:
            ensure_destination(destination)
            try:
                cleanup_stale_workspaces(destination, max_age_days=7)
            except OSError:
                logger.warning("No se pudieron limpiar temporales antiguos")
        except StorageError as exc:
            with job.lock:
                for item in job.items:
                    if item["status"] == "pending":
                        item["status"] = "failed"
                        item["error"] = {"code": exc.code, "message": str(exc)}
                job.status = "failed"
                job.error = {"code": exc.code, "message": str(exc)}
                job.finished_at = utc_now()
                job.finished_ts = time.time()
            job.log("ERROR", f"No se pudo preparar el destino: {exc}")
            return

        if self._processor is None:
            try:
                self._processor = self.processor_factory()
            except Exception:
                logger.exception("No se pudo crear el procesador")
                with job.lock:
                    job.status = "failed"
                    job.error = {"code": "PROCESSOR_ERROR", "message": "No se pudo iniciar el motor multimedia."}
                    job.finished_at = utc_now()
                    job.finished_ts = time.time()
                return

        job_failed = False
        for item in job.items:
            if job.cancel_event.is_set():
                break
            if item["status"] != "pending":
                continue
            if not item.get("available", True) or not item.get("url"):
                with job.lock:
                    item["status"] = "failed"
                    item["error"] = {"code": "UNAVAILABLE", "message": "El video no está disponible."}
                    item["message"] = "No disponible"
                job.log("ERROR", f"{item.get('title')}: no disponible.", item["item_id"])
                continue
            with job.lock:
                job.current_item_id = item["item_id"]
                item["status"] = "downloading"
                item["message"] = "Iniciando descarga…"
                item["attempts"] = int(item.get("attempts") or 0) + 1
                job.log("INFO", f"Procesando: {item.get('title')}", item["item_id"])
            context = PipelineContext(
                job_id=job.id,
                item_id=item["item_id"],
                config=job.config,
                cancel_event=job.cancel_event,
                on_status=lambda status, extra, item_id=item["item_id"]: self._on_status(job, item_id, status, extra),
                on_progress=lambda progress, item_id=item["item_id"]: job.update_progress(item_id, **progress),
                on_output=lambda output, item_id=item["item_id"]: job.add_output(item_id, output),
                on_log=lambda level, message, item_id=item["item_id"]: job.log(level, message, item_id),
            )
            try:
                outcome: ItemOutcome = self._processor.process(item, context)
            except Exception as exc:
                logger.exception("El procesador falló en %s", item.get("id"))
                outcome = ItemOutcome(
                    "failed",
                    error={"code": "PROCESSOR_ERROR", "message": f"Error del procesador: {exc}"},
                )
            with job.lock:
                item["status"] = outcome.status if outcome.status in ITEM_STATUSES else "failed"
                if outcome.error:
                    item["error"] = outcome.error
                    item["message"] = outcome.error.get("message")
                else:
                    item["error"] = None
                    item["message"] = "Completado" if outcome.status == "completed" else (
                        outcome.skip_reason or outcome.status
                    )
                if outcome.duration:
                    item["duration"] = outcome.duration
                if outcome.warnings:
                    item["warnings"] = list(dict.fromkeys(outcome.warnings))
                if outcome.workdir:
                    item["workdir"] = outcome.workdir
                for output in outcome.outputs:
                    existing = item.setdefault("outputs", [])
                    if not any(
                        old.get("path") == output.get("path") and old.get("kind") == output.get("kind")
                        for old in existing
                    ):
                        existing.append(output)
                if item["status"] == "completed":
                    item["progress"] = {
                        "stage": "done", "percent": 100.0, "indeterminate": False,
                        "downloaded_bytes": item.get("progress", {}).get("downloaded_bytes"),
                        "total_bytes": item.get("progress", {}).get("total_bytes"),
                    }
                elif item["status"] == "failed":
                    job_failed = True
                elif item["status"] == "skipped":
                    item["progress"]["percent"] = 100.0
                    item["progress"]["indeterminate"] = False
                job.current_item_id = None

        with job.lock:
            remaining = [item for item in job.items if item["status"] == "pending"]
            if job.cancel_event.is_set():
                for item in remaining:
                    item["status"] = "cancelled"
                    item["message"] = "Cancelado"
                job.status = "cancelled"
                job.log("WARNING", "Trabajo cancelado.")
                if job.cancel_event.is_set() and job.status == "cancelling":
                    job.status = "cancelled"
            elif job_failed or any(item["status"] == "failed" for item in job.items):
                job.status = "completed_with_errors"
            elif job.error:
                job.status = "failed"
            else:
                job.status = "completed"
            job.finished_at = utc_now()
            job.finished_ts = time.time()
            job.current_item_id = None
            cleanup_empty_job_workspace(destination, job.id)
            counts = job._counts()
            job.log(
                "SUCCESS" if job.status == "completed" else "INFO",
                "Trabajo finalizado: "
                f"{counts['completed']} completadas, {counts['failed']} fallidas, "
                f"{counts['skipped']} omitidas, {counts['cancelled']} canceladas.",
            )

    def _on_status(self, job: Job, item_id: str, status: str, extra: dict[str, Any]) -> None:
        fields = dict(extra)
        fields["status"] = status
        job.update_item(item_id, **fields)
        if status in ("completed", "failed", "skipped", "cancelled"):
            job.log(
                "WARNING" if status == "cancelled" else ("ERROR" if status == "failed" else "INFO"),
                f"Elemento {status}: {job.item(item_id).get('title') if job.item(item_id) else ''}",
                item_id,
            )

    # ------------------------------------------------------------------ retention

    def _enforce_retention(self) -> None:
        jobs = sorted(self._jobs.values(), key=lambda job: job.created_ts)
        terminal = [job for job in jobs if job.status in TERMINAL_STATUSES]
        excess = len(terminal) - JOB_RETENTION
        if excess > 0:
            for job in terminal[:excess]:
                self._jobs.pop(job.id, None)


def _normalize_item(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "item_id": str(item.get("item_id") or uuid.uuid4().hex[:12]),
        "client_key": str(item.get("client_key") or ""),
        "id": str(item.get("id") or item.get("video_id") or ""),
        "video_id": str(item.get("video_id") or item.get("id") or ""),
        "title": str(item.get("title") or "Sin título"),
        "artist": str(item.get("artist") or ""),
        "channel": str(item.get("channel") or ""),
        "url": str(item.get("url") or ""),
        "duration": _duration(item.get("duration")),
        "thumbnail": item.get("thumbnail") if isinstance(item.get("thumbnail"), str) else None,
        "available": bool(item.get("available", True)),
        "status": "pending",
        "progress": {
            "stage": "pending", "percent": 0.0, "indeterminate": False,
            "downloaded_bytes": None, "total_bytes": None, "speed": None,
            "eta_seconds": None, "current_output": None,
        },
        "message": "Pendiente",
        "error": None,
        "warnings": [],
        "outputs": [],
        "attempts": 0,
        "timings": {},
        "_status_since": time.monotonic(),
    }


def _duration(value: object) -> float | None:
    try:
        number = float(value)  # type: ignore[arg-type]
        return number if number >= 0 else None
    except (TypeError, ValueError):
        return None


def format_job_summary(snapshot: dict[str, Any]) -> str:
    summary = snapshot.get("summary") or {}
    lines = [
        f"Trabajo {snapshot.get('job_id')} — {snapshot.get('status_label')}",
        f"Destino: {summary.get('destination')}",
        f"Completadas: {summary.get('completed')} | Fallidas: {summary.get('failed')} | "
        f"Omitidas: {summary.get('skipped')} | Canceladas: {summary.get('cancelled')}",
    ]
    for file in summary.get("files") or []:
        lines.append(f"- [{file.get('kind')}] {file.get('path')}")
    return "\n".join(lines)

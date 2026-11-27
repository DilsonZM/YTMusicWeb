# -*- coding: utf-8 -*-
"""Orquestación por canción: descarga → metadatos → conversión → validación → publicación."""

from __future__ import annotations

import logging
import os
import threading
from dataclasses import dataclass, field
from typing import Any, Callable

from . import utc_now
from .archive import ArchiveStore, normalize_expected_kinds, signature_for
from .converter import (
    ConversionCancelled,
    MediaError,
    convert_avi,
    convert_mp4,
    encode_audio,
    first_stream,
    media_duration,
    probe_media,
)
from .downloader import DownloadCancelled, DownloadError, Downloader
from .metadata import (
    CoverResult,
    Enricher,
    copy_without_metadata,
    derive_tags,
    merge_enrichment,
    output_relative_parts,
    prepare_cover,
    tag_audio,
)
from .storage import (
    FAT32_MAX_FILE,
    StorageError,
    cleanup_workspace,
    destination_info,
    ensure_destination,
    fsync_file,
    publish_atomic,
    reserve_workspace,
    unique_base,
)
from .validation import ValidationResult, validate_output

logger = logging.getLogger("ytmusic_web.pipeline")

_AUDIO_EXT = {"mp3": ".mp3", "m4a": ".m4a", "opus": ".opus", "flac": ".flac"}


@dataclass
class ItemOutcome:
    status: str
    outputs: list[dict[str, Any]] = field(default_factory=list)
    error: dict[str, Any] | None = None
    warnings: list[str] = field(default_factory=list)
    workdir: str | None = None
    skip_reason: str = ""
    duration: float | None = None
    source_info: dict[str, Any] = field(default_factory=dict)


class PipelineContext:
    """Interfaz entre el pipeline y el gestor de trabajos (o un fake en tests)."""

    def __init__(
        self,
        *,
        job_id: str,
        item_id: str,
        config: dict[str, Any],
        cancel_event: threading.Event,
        on_status: Callable[[str, dict[str, Any]], None],
        on_progress: Callable[[dict[str, Any]], None],
        on_output: Callable[[dict[str, Any]], None],
        on_log: Callable[[str, str], None],
    ):
        self.job_id = job_id
        self.item_id = item_id
        self.config = config
        self.cancel_event = cancel_event
        self._on_status = on_status
        self._on_progress = on_progress
        self._on_output = on_output
        self._on_log = on_log

    def cancelled(self) -> bool:
        return self.cancel_event.is_set()

    def status(self, status: str, **extra: Any) -> None:
        self._on_status(status, extra)

    def progress(self, **progress: Any) -> None:
        self._on_progress(progress)

    def output(self, output: dict[str, Any]) -> None:
        self._on_output(output)

    def log(self, level: str, message: str) -> None:
        self._on_log(level, message)


class MediaProcessor:
    def __init__(self, downloader: Downloader | None = None, archive: ArchiveStore | None = None,
                 enricher: Enricher | None = None):
        self.downloader = downloader or Downloader()
        self.archive = archive or ArchiveStore()
        self.enricher = enricher or Enricher()

    def process(self, item: dict[str, Any], context: PipelineContext) -> ItemOutcome:
        if context.cancelled():
            return ItemOutcome("cancelled")
        config = context.config
        mode = str(config.get("mode") or "audio")
        audio = dict(config.get("audio") or {})
        video = dict(config.get("video") or {})
        output_cfg = dict(config.get("output") or {})
        destination = os.path.abspath(output_cfg.get("directory") or "")
        policy = str((config.get("duplicates") or {}).get("policy") or "skip")
        source_id = str(item.get("video_id") or item.get("id") or "")
        title_fallback = str(item.get("title") or "")
        artist_fallback = str(item.get("artist") or item.get("channel") or "")
        playlist_title = str(config.get("playlist_title") or item.get("playlist_title") or "")
        expected_kinds = normalize_expected_kinds(mode, video)
        outputs: list[dict[str, Any]] = []
        warnings: list[str] = []
        workdir: str | None = None

        try:
            if policy == "replace" and not config.get("confirm_replace"):
                raise StorageError(
                    "La política de reemplazo requiere autorización explícita.",
                    code="REPLACE_NOT_CONFIRMED",
                )
            ensure_destination(destination)
            existing_by_kind: dict[str, dict[str, Any]] = {}
            if policy == "skip":
                for kind in expected_kinds:
                    record = self.archive.find(
                        source_id, signature_for(kind, config), destination, kind=kind,
                    )
                    if record:
                        existing_by_kind[kind] = record
                if len(existing_by_kind) == len(expected_kinds):
                    for record in existing_by_kind.values():
                        output = _archive_output(record)
                        outputs.append(output)
                        context.output(output)
                    context.log("INFO", "Ya existe una salida validada para esta configuración; se omite.")
                    return ItemOutcome(
                        "skipped", outputs=outputs,
                        skip_reason="Ya existe una salida validada con la misma configuración y destino.",
                        duration=item.get("duration"),
                    )

            storage_info = destination_info(destination, create=True)
            if storage_info.get("free") is not None and storage_info["free"] < 40 * 1024**2:
                raise StorageError(
                    "Quedan menos de 40 MB libres en el destino; el trabajo se detiene de forma segura.",
                    code="INSUFFICIENT_STORAGE",
                )

            workdir = reserve_workspace(destination, context.job_id, context.item_id)
            context.status("downloading", message="Descargando fuente de YouTube…")
            context.progress(stage="download", percent=None, indeterminate=True,
                             downloaded_bytes=None, total_bytes=None, speed=None, eta_seconds=None)
            want_cover = bool(audio.get("cover")) and (mode == "audio" or bool(video.get("also_mp3")))
            download = self.downloader.download(
                item.get("url") or "",
                workdir,
                mode=mode,
                video=video,
                want_thumbnail=want_cover,
                cancel_event=context.cancel_event,
                on_progress=lambda progress: self._on_download_progress(context, progress),
                on_log=lambda line: self._download_log(context, line),
            )
            for warning in download.warnings:
                warnings.append(warning)
                context.log("WARNING", warning)
            source_path = download.source_path
            source_info = probe_media(source_path)
            duration = download.duration or media_duration(source_info) or item.get("duration")
            context.log("INFO", f"Fuente descargada: {os.path.basename(source_path)}")
            fresh = destination_info(destination, create=False)
            needed = max(30 * 1024**2, int(os.path.getsize(source_path) * 2.2))
            if fresh.get("free") is not None and fresh["free"] < needed:
                raise StorageError(
                    "El espacio libre cayó por debajo de lo necesario para convertir. "
                    "Se detiene antes de escribir salidas incompletas.",
                    code="INSUFFICIENT_STORAGE",
                )

            context.status("inspecting", message="Preparando metadatos…")
            context.progress(stage="inspect", percent=45.0, indeterminate=False)
            info = dict(download.info or {})
            tags = derive_tags(
                info,
                fallback_title=title_fallback,
                fallback_artist=artist_fallback,
                source_url=item.get("url") or "",
            )
            if not tags.get("date") and info.get("release_date"):
                tags["date"] = str(info["release_date"])[:4]

            cover_result = CoverResult(None)
            if audio.get("enrich"):
                context.status("enriching", message="Consultando MusicBrainz…")
                context.progress(stage="enrich", percent=50.0, indeterminate=False)
                enriched, mb_cover, enrich_warnings = self.enricher.enrich(
                    tags.get("artist", ""), tags.get("title", ""), duration,
                    cancel_event=context.cancel_event,
                )
                if context.cancelled():
                    raise DownloadCancelled()
                tags = merge_enrichment(tags, enriched)
                for warning in enrich_warnings:
                    warnings.append(warning)
                    context.log("WARNING", warning)
                if enriched:
                    context.log("INFO", "MusicBrainz completó metadatos: " + ", ".join(sorted(enriched)))
                if mb_cover and os.path.isfile(mb_cover):
                    cover_result = prepare_cover(mb_cover, os.path.join(workdir, "cover.jpg"))
                elif download.thumbnail:
                    cover_result = prepare_cover(download.thumbnail, os.path.join(workdir, "cover.jpg"))
            elif want_cover and download.thumbnail:
                cover_result = prepare_cover(download.thumbnail, os.path.join(workdir, "cover.jpg"))
            for warning in cover_result.warnings:
                warnings.append(warning)
                context.log("WARNING", warning)

            if context.cancelled():
                raise DownloadCancelled()

            ext_map = self._extension_map(mode, audio, video, source_path)
            targets, skipped_kinds = self._plan_targets(
                tags, config, playlist_title, expected_kinds, ext_map, destination,
                existing_by_kind, policy,
            )
            for kind in sorted(skipped_kinds - set(existing_by_kind)):
                context.log("INFO", "Se omite una salida porque el archivo ya existe en el destino.")
            for kind, record in existing_by_kind.items():
                if kind in skipped_kinds:
                    output = _archive_output(record)
                    outputs.append(output)
                    context.output(output)
            if not targets:
                context.log("INFO", "Todas las salidas ya existen; no se genera nada nuevo.")
                cleanup_workspace(workdir)
                context.status("skipped", message="Archivos ya existentes")
                return ItemOutcome(
                    "skipped", outputs=outputs, warnings=warnings,
                    skip_reason="Los archivos solicitados ya existen en el destino.",
                    duration=duration,
                )

            self._disk_guard(destination)
            generated_kinds = [
                kind for kind in expected_kinds
                if kind in targets and kind not in existing_by_kind and kind not in skipped_kinds
            ]
            total_generated = max(1, len(generated_kinds))

            for kind in expected_kinds:
                if context.cancelled():
                    raise DownloadCancelled()
                if kind in existing_by_kind or kind in skipped_kinds or kind not in targets:
                    continue
                try:
                    output_index = generated_kinds.index(kind)
                except ValueError:
                    output_index = 0
                slice_span = 45.0 / total_generated
                slice_start = 45.0 + slice_span * output_index
                slice_end = slice_start + slice_span
                tag_percent = slice_start + slice_span * 0.88
                validate_percent = slice_start + slice_span * 0.93
                save_percent = slice_start + slice_span * 0.97
                target_path = targets[kind]
                ext = os.path.splitext(target_path)[1]
                staged = os.path.join(workdir, f"out_{kind}{ext}")
                context.progress(stage="convert", percent=slice_start, indeterminate=False,
                                 current_output=kind)

                if kind == "audio":
                    fmt = str(audio.get("format", "mp3"))
                    context.status("converting", message=f"Creando {fmt.upper() if fmt != 'best' else 'audio original'}…")
                    validation = self._make_audio(
                        context, source_path, source_info, staged, audio, tags,
                        cover_result.path, duration=duration, warnings=warnings,
                        progress_start=slice_start, progress_end=slice_end,
                    )
                elif kind == "mp3":
                    context.status("converting", message="Creando MP3 adicional…")
                    mp3_audio = dict(audio)
                    mp3_audio["format"] = "mp3"
                    quality = str(mp3_audio.get("quality", "320k"))
                    if not (quality.startswith("vbr-") or quality.endswith("k")):
                        mp3_audio["quality"] = "320k"
                    validation = self._make_audio(
                        context, source_path, source_info, staged, mp3_audio, tags,
                        cover_result.path, duration=duration, warnings=warnings,
                        progress_start=slice_start, progress_end=slice_end,
                    )
                elif kind == "avi":
                    context.status("converting", message="Convirtiendo a AVI Xvid…")
                    result = convert_avi(
                        source_path, staged, video, tags, source_info=source_info,
                        cancel_event=context.cancel_event,
                        on_progress=lambda progress: self._on_ffmpeg_progress(
                            context, progress, slice_start, slice_end,
                        ),
                        on_log=lambda line: self._ffmpeg_log(context, line),
                    )
                    warnings.extend(result.warnings)
                    for warning in result.warnings:
                        context.log("WARNING", warning)
                    context.status("tagging", message="Metadatos RIFF incluidos…")
                    context.progress(stage="tag", percent=tag_percent, indeterminate=False)
                    context.status("validating", message="Validando AVI…")
                    context.progress(stage="validate", percent=validate_percent, indeterminate=False)
                    validation = validate_output(staged, "avi", {
                        "max_height": video.get("max_height", 720),
                        "max_fps": video.get("max_fps", 30),
                        "audio_bitrate": video.get("audio_bitrate", "192k"),
                    })
                elif kind in ("mp4", "original"):
                    context.status("converting", message="Preparando MP4 sin recodificar…")
                    original_config = dict(video)
                    original_config["allow_transcode"] = False
                    if kind == "original":
                        source_video = first_stream(source_info, "video")
                        height = int((source_video or {}).get("height") or 0)
                        if height and height > int(video.get("max_height", 720)):
                            warning = (
                                "No se conservó el MP4 original porque su resolución supera el máximo del perfil."
                            )
                            warnings.append(warning)
                            context.log("WARNING", warning)
                            continue
                    try:
                        result = convert_mp4(
                            source_path, staged, original_config, tags, source_info=source_info,
                            cancel_event=context.cancel_event,
                            on_progress=lambda progress: self._on_ffmpeg_progress(
                                context, progress, slice_start, slice_end,
                            ),
                            on_log=lambda line: self._ffmpeg_log(context, line),
                        )
                    except MediaError as exc:
                        if kind == "original" and exc.code == "MP4_INCOMPATIBLE":
                            warning = "No se conservó el MP4 original: la fuente no es H.264/AAC."
                            warnings.append(warning)
                            context.log("WARNING", warning)
                            continue
                        raise
                    warnings.extend(result.warnings)
                    for warning in result.warnings:
                        context.log("WARNING", warning)
                    context.status("tagging", message="Metadatos del contenedor MP4…")
                    context.progress(stage="tag", percent=tag_percent, indeterminate=False)
                    context.status("validating", message="Validando MP4…")
                    context.progress(stage="validate", percent=validate_percent, indeterminate=False)
                    validation = validate_output(staged, "mp4", {
                        "max_height": video.get("max_height", 720),
                        "max_fps": video.get("max_fps", "auto"),
                        "require_no_reencode": result.method == "mp4_copy",
                    })
                else:
                    continue

                if kind in ("audio", "mp3"):
                    context.status("validating", message="Validando audio con FFprobe…")
                    context.progress(stage="validate", percent=validate_percent, indeterminate=False)
                self._check_validation(validation, kind, warnings, context)
                context.status("saving", message="Publicando archivo…")
                context.progress(stage="save", percent=save_percent, indeterminate=False)
                self._check_output_size(staged, destination)
                final_path = self._publish(staged, target_path, policy)
                if final_path is None:
                    continue
                record = self._record_output(
                    context, final_path, kind, validation, duration, source_id, config, tags,
                )
                outputs.append(record)
                context.output(record)

            if context.cancelled():
                raise DownloadCancelled()
            cleanup_workspace(workdir)
            context.status("completed", message="Listo")
            context.progress(stage="done", percent=100.0, indeterminate=False)
            return ItemOutcome(
                "completed", outputs=outputs, warnings=warnings,
                duration=duration, source_info=source_info,
            )
        except (DownloadCancelled, ConversionCancelled):
            if workdir:
                cleanup_workspace(workdir)
            context.status("cancelled", message="Cancelado")
            return ItemOutcome(
                "cancelled", outputs=outputs, warnings=warnings,
                error={"code": "CANCELLED", "message": "Elemento cancelado por el usuario."},
                duration=item.get("duration"),
            )
        except DownloadError as exc:
            context.log("ERROR", str(exc))
            if exc.detail:
                context.log("DEBUG", exc.detail)
            return ItemOutcome(
                "failed", outputs=outputs, warnings=warnings,
                error={"code": exc.code, "message": str(exc), "detail": exc.detail},
                workdir=workdir, duration=item.get("duration"),
            )
        except StorageError as exc:
            context.log("ERROR", str(exc))
            return ItemOutcome(
                "failed", outputs=outputs, warnings=warnings,
                error={"code": exc.code, "message": str(exc)},
                workdir=workdir, duration=item.get("duration"),
            )
        except MediaError as exc:
            message = str(exc)
            context.log("ERROR", message)
            if exc.detail:
                context.log("DEBUG", exc.detail)
            return ItemOutcome(
                "failed", outputs=outputs, warnings=warnings,
                error={"code": exc.code, "message": message, "detail": exc.detail},
                workdir=workdir, duration=item.get("duration"),
            )
        except Exception as exc:  # defensa: nunca tumbar el trabajador
            logger.exception("Error inesperado procesando %s", item.get("id"))
            context.log("ERROR", f"Error inesperado: {exc}")
            return ItemOutcome(
                "failed", outputs=outputs, warnings=warnings,
                error={"code": "INTERNAL_ERROR", "message": f"Error inesperado: {exc}"},
                workdir=workdir, duration=item.get("duration"),
            )

    # ------------------------------------------------------------------ helpers

    def _extension_map(self, mode: str, audio: dict[str, Any], video: dict[str, Any],
                       source_path: str) -> dict[str, str]:
        source_ext = os.path.splitext(source_path)[1].lower() or ".m4a"
        if mode == "audio":
            fmt = audio.get("format", "mp3")
            return {"audio": _AUDIO_EXT.get(fmt, source_ext)}
        if video.get("container") == "avi":
            mapping = {"avi": ".avi"}
            if video.get("also_mp3"):
                mapping["mp3"] = ".mp3"
            if video.get("keep_original"):
                mapping["original"] = ".mp4"
            return mapping
        mapping = {"mp4": ".mp4"}
        if video.get("also_mp3"):
            mapping["mp3"] = ".mp3"
        return mapping

    def _plan_targets(
        self,
        tags: dict[str, str],
        config: dict[str, Any],
        playlist_title: str,
        kinds: list[str],
        ext_map: dict[str, str],
        destination: str,
        existing_by_kind: dict[str, dict[str, Any]],
        policy: str,
    ) -> tuple[dict[str, str], set[str]]:
        output_cfg = config.get("output") or {}
        organization = str(output_cfg.get("organization") or "flat")
        ascii_names = bool(output_cfg.get("ascii_names"))
        skipped: set[str] = set(existing_by_kind)
        generated = [kind for kind in kinds if kind not in skipped]
        if not generated:
            return {}, skipped
        reference = generated[0]
        ref_parts = output_relative_parts(
            tags, kind=reference, extension=ext_map.get(reference, ".bin"),
            organization=organization, playlist_title=playlist_title,
            ascii_names=ascii_names,
        )
        directory = os.path.join(destination, *ref_parts[:-1]) if len(ref_parts) > 1 else destination
        base = os.path.splitext(ref_parts[-1])[0]
        extensions = [ext_map.get(kind, ".bin") for kind in generated]
        if policy == "rename":
            base = unique_base(directory, base, extensions)
        elif policy == "skip":
            for kind in list(generated):
                candidate = os.path.join(directory, base + ext_map.get(kind, ".bin"))
                if os.path.exists(candidate):
                    skipped.add(kind)
                    generated.remove(kind)
            if not generated:
                return {}, skipped
        planned: dict[str, str] = {}
        for kind in generated:
            parts = output_relative_parts(
                tags, kind=kind, extension=ext_map.get(kind, ".bin"),
                organization=organization, playlist_title=playlist_title,
                ascii_names=ascii_names,
            )
            directory_kind = os.path.join(destination, *parts[:-1]) if len(parts) > 1 else destination
            filename = base + ext_map.get(kind, ".bin") if policy == "rename" else parts[-1]
            planned[kind] = os.path.join(directory_kind, filename)
        return planned, skipped

    def _disk_guard(self, destination: str) -> None:
        info = destination_info(destination, create=False)
        if info.get("free") is not None and info["free"] < 50 * 1024**2:
            raise StorageError(
                "El espacio libre en el destino es inferior a 50 MB; no se escriben archivos incompletos.",
                code="INSUFFICIENT_STORAGE",
            )

    def _check_output_size(self, staged: str, destination: str) -> None:
        info = destination_info(destination, create=False)
        if info.get("fat32") and os.path.getsize(staged) > FAT32_MAX_FILE:
            raise StorageError(
                "El archivo final supera el límite de 4 GiB de FAT32.",
                code="FAT32_FILE_TOO_LARGE",
            )
        # El archivo temporal vive en el mismo filesystem que el destino; el
        # renombrado no necesita espacio adicional. Solo se exige un mínimo
        # para que el sistema pueda completar la operación.
        if info.get("free") is not None and info["free"] < 4 * 1024**2:
            raise StorageError(
                "No hay espacio suficiente para publicar el archivo final.",
                code="INSUFFICIENT_STORAGE",
            )

    def _make_audio(
        self,
        context: PipelineContext,
        source_path: str,
        source_info: dict[str, Any],
        staged: str,
        audio: dict[str, Any],
        tags: dict[str, str],
        cover: str | None,
        *,
        duration: float | None,
        warnings: list[str],
        progress_start: float = 40.0,
        progress_end: float = 90.0,
    ) -> ValidationResult:
        fmt = str(audio.get("format", "mp3"))
        span = max(0.0, progress_end - progress_start)
        tag_percent = progress_start + span * 0.88
        if fmt == "best":
            context.status("tagging", message="Aplicando metadatos al audio original…")
            context.progress(stage="tag", percent=tag_percent, indeterminate=False)
            try:
                result = tag_audio(
                    source_path, staged, tags, cover=cover, cancel_event=context.cancel_event,
                )
                for warning in result.warnings:
                    warnings.append(warning)
                    context.log("WARNING", warning)
            except MediaError:
                result = copy_without_metadata(source_path, staged)
                warnings.extend(result.warnings)
                for warning in result.warnings:
                    context.log("WARNING", warning)
            return validate_output(staged, "audio", {
                "format": "best",
                "require_cover": False,
                "require_id3": False,
                "source_duration": duration,
            })
        staged_encoded = os.path.join(
            os.path.dirname(staged), "encoded_" + os.path.basename(staged)
        )
        context.status("converting", message=f"Codificando {fmt.upper()}…")
        encode_audio(
            source_path, staged_encoded, audio, source_info=source_info,
            cancel_event=context.cancel_event,
            on_progress=lambda progress: self._on_ffmpeg_progress(
                context, progress, progress_start, progress_end,
            ),
            on_log=lambda line: self._ffmpeg_log(context, line),
        )
        context.status("tagging", message="Incrustando etiquetas y carátula…")
        context.progress(stage="tag", percent=tag_percent, indeterminate=False)
        result = tag_audio(
            staged_encoded, staged, tags, cover=cover, cancel_event=context.cancel_event,
        )
        for warning in result.warnings:
            warnings.append(warning)
            context.log("WARNING", warning)
        sample_rate = audio.get("sample_rate", "auto")
        channels = audio.get("channels", "auto")
        if fmt == "opus":
            sample_rate = 48000
        return validate_output(staged, "audio", {
            "format": fmt,
            "quality": audio.get("quality", "320k"),
            "sample_rate": sample_rate,
            "channels": channels,
            "require_cover": bool(audio.get("cover")),
            "require_id3": fmt == "mp3",
            "source_duration": duration,
        })

    def _publish(self, staged: str, target: str, policy: str) -> str | None:
        overwrite = policy == "replace"
        try:
            publish_atomic(staged, target, overwrite=overwrite)
        except StorageError as exc:
            if exc.code == "ALREADY_EXISTS" and policy == "skip":
                return None
            raise
        fsync_file(target)
        return target

    def _record_output(self, context: PipelineContext, path: str, kind: str,
                       validation: ValidationResult, duration: float | None, source_id: str,
                       config: dict[str, Any], tags: dict[str, str]) -> dict[str, Any]:
        output = {
            "kind": kind,
            "path": path,
            "format": os.path.splitext(path)[1].lstrip(".").lower(),
            "size": os.path.getsize(path) if os.path.isfile(path) else 0,
            "validated": True,
            "validation": validation.to_dict(),
            "cover_embedded": validation.cover_embedded,
            "duration": duration,
            "created_at": utc_now(),
        }
        try:
            self.archive.add(
                source_id=source_id,
                kind=kind,
                signature=signature_for(kind, config),
                destination=str((config.get("output") or {}).get("directory") or ""),
                path=path,
                size=output["size"],
                title=tags.get("title", ""),
                job_id=context.job_id,
                details={**validation.details, "cover": validation.cover_embedded},
            )
        except OSError:
            logger.exception("No se pudo registrar la salida en el historial")
        context.log("SUCCESS", f"Guardado {os.path.basename(path)}")
        return output

    def _check_validation(self, validation: ValidationResult, kind: str,
                          warnings: list[str], context: PipelineContext) -> None:
        for warning in validation.warnings:
            if warning not in warnings:
                warnings.append(warning)
                context.log("WARNING", warning)
        if not validation.ok:
            raise MediaError(
                "La validación técnica falló: " + " ".join(validation.errors),
                code="VALIDATION_FAILED",
                detail="; ".join(validation.errors),
            )

    def _on_download_progress(self, context: PipelineContext, progress) -> None:
        percent = None
        if progress.percent is not None:
            percent = 40.0 * progress.percent / 100.0
        context.progress(
            stage="download",
            percent=percent,
            indeterminate=percent is None,
            downloaded_bytes=progress.downloaded_bytes,
            total_bytes=progress.total_bytes,
            speed=progress.speed,
            eta_seconds=progress.eta,
        )

    def _on_ffmpeg_progress(self, context: PipelineContext, progress,
                            start: float = 40.0, end: float = 90.0) -> None:
        percent = None
        if progress.fraction is not None:
            # La conversión ocupa el 85% de la franja asignada a esta salida;
            # el resto se reserva para etiquetado, validación y publicación.
            percent = start + (end - start) * 0.85 * progress.fraction
        context.progress(
            stage="convert",
            percent=percent,
            indeterminate=percent is None,
            speed=None,
            eta_seconds=None,
        )

    def _download_log(self, context: PipelineContext, line: str) -> None:
        text = line.strip()
        if not text:
            return
        if "[download]" in text and "ETA" in text:
            return
        level = "WARNING" if text.upper().startswith("WARNING") else (
            "ERROR" if text.upper().startswith("ERROR") else "DEBUG"
        )
        context.log(level, text[:2000])

    def _ffmpeg_log(self, context: PipelineContext, line: str) -> None:
        context.log("DEBUG", line[:2000])


def _archive_output(record: dict[str, Any]) -> dict[str, Any]:
    details = record.get("details") or {}
    return {
        "kind": record.get("kind"),
        "path": record.get("path"),
        "format": os.path.splitext(str(record.get("path") or ""))[1].lstrip(".").lower(),
        "size": int(record.get("size") or 0),
        "validated": bool(record.get("validated")),
        "validation": {"ok": True, "kind": record.get("kind"), "details": details},
        "cover_embedded": bool(details.get("cover")),
        "duration": details.get("duration"),
        "created_at": record.get("created_at"),
        "reused": True,
    }

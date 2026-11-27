# -*- coding: utf-8 -*-
"""Almacenamiento local, montajes Linux, espacio y nombres seguros.

El navegador nunca recibe una ruta del host desde un input HTML: las rutas se
validan en el backend y el navegador de carpetas solo expone directorios bajo
raíces permitidas.
"""

from __future__ import annotations

import ctypes
import errno
import os
import re
import shutil
import tempfile
import unicodedata
import uuid
from pathlib import Path
from typing import Any, Iterable

FAT32_MAX_FILE = 4 * 1024**3 - 1
_TMP_PREFIX = ".ytmusic-web-tmp"
_INVALID_CHARS = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]')
_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}
_MOUNT_ESCAPE = re.compile(r"\\([0-7]{3})")


class StorageError(ValueError):
    def __init__(self, message: str, *, code: str = "STORAGE_ERROR"):
        super().__init__(message)
        self.code = code


def _unescape_mount(value: str) -> str:
    return _MOUNT_ESCAPE.sub(lambda match: chr(int(match.group(1), 8)), value)


def read_mounts() -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    try:
        with open("/proc/self/mounts", "r", encoding="utf-8") as handle:
            lines = handle.readlines()
    except OSError:
        return entries
    seen: set[str] = set()
    for line in lines:
        parts = line.split()
        if len(parts) < 4:
            continue
        device, mountpoint, fstype, options = parts[0], parts[1], parts[2], parts[3]
        mountpoint = _unescape_mount(mountpoint)
        if mountpoint in seen:
            continue
        seen.add(mountpoint)
        if fstype in {"proc", "sysfs", "devtmpfs", "devpts", "cgroup", "cgroup2", "securityfs",
                      "debugfs", "tracefs", "configfs", "fusectl", "pstore", "bpf", "autofs",
                      "mqueue", "hugetlbfs", "rpc_pipefs", "nsfs", "binfmt_misc"}:
            continue
        entries.append({
            "device": device,
            "mountpoint": mountpoint,
            "fstype": fstype,
            "options": options,
            "readonly": "ro" in options.split(","),
        })
    return entries


def _find_mount_for(path: str, mounts: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
    mounts = mounts if mounts is not None else read_mounts()
    path = os.path.abspath(path)
    best: dict[str, Any] | None = None
    for mount in mounts:
        mountpoint = mount["mountpoint"]
        try:
            if path == mountpoint or path.startswith(mountpoint.rstrip("/") + "/"):
                if best is None or len(mountpoint) > len(best["mountpoint"]):
                    best = mount
        except (TypeError, ValueError):
            continue
    return best


def _usage(path: str) -> tuple[int, int, int] | None:
    try:
        usage = shutil.disk_usage(path)
        return usage.total, usage.used, usage.free
    except OSError:
        return None


def _writable(path: str, mount: dict[str, Any] | None) -> bool:
    if mount and mount.get("readonly"):
        return False
    try:
        return os.path.isdir(path) and os.access(path, os.W_OK | os.X_OK)
    except OSError:
        return False


def _label(device: str, mountpoint: str) -> str:
    if device.startswith("/dev/disk/by-label/"):
        return os.path.basename(device)
    try:
        by_label = Path("/dev/disk/by-label")
        if by_label.is_dir():
            for link in by_label.iterdir():
                if os.path.realpath(link) == os.path.realpath(device):
                    return link.name
    except OSError:
        pass
    base = os.path.basename(mountpoint.rstrip("/")) or mountpoint
    return base


def _is_removable(mountpoint: str, device: str, user: str) -> bool:
    """Heurística prudente: no toda carpeta de /mnt es una unidad extraíble."""
    prefixes = (
        f"/run/media/{user}/", f"/media/{user}/", "/run/media/", "/media/",
    )
    candidate = mountpoint.rstrip("/") + "/"
    if any(candidate.startswith(prefix) for prefix in prefixes):
        return True
    # /mnt solo se considera extraíble si es un dispositivo de bloque distinto.
    if candidate.startswith("/mnt/") and device.startswith("/dev/"):
        name = os.path.basename(device)
        for sys_path in (
            f"/sys/class/block/{name}/removable",
            f"/sys/class/block/{name}/../removable",
        ):
            try:
                with open(sys_path, "r", encoding="ascii") as handle:
                    return handle.read().strip() == "1"
            except OSError:
                continue
        return True
    return False


def mount_info(mount: dict[str, Any], user: str | None = None) -> dict[str, Any]:
    user = user or os.environ.get("USER") or os.environ.get("LOGNAME") or str(os.getuid())
    mountpoint = mount["mountpoint"]
    total = used = free = None
    usage = _usage(mountpoint)
    if usage:
        total, used, free = usage
    return {
        "mountpoint": mountpoint,
        "device": mount.get("device", ""),
        "fstype": mount.get("fstype", ""),
        "label": _label(mount.get("device", ""), mountpoint),
        "total": total,
        "used": used,
        "free": free,
        "percent_used": round(used / total * 100, 1) if total and used is not None else None,
        "writable": _writable(mountpoint, mount),
        "removable": _is_removable(mountpoint, mount.get("device", ""), user),
        "options": mount.get("options", ""),
        "fat32": mount.get("fstype", "").lower() in ("vfat", "fat", "fat32", "msdos"),
    }


def allowed_roots() -> list[str]:
    user = os.environ.get("USER") or os.environ.get("LOGNAME") or str(os.getuid())
    roots = [
        str(Path.home()),
        f"/run/media/{user}",
        f"/media/{user}",
        "/media",
        "/mnt",
        "/tmp",
        "/var/tmp",
    ]
    # Incluye los puntos de montaje reales aunque no estén en los prefijos.
    for mount in read_mounts():
        target = mount["mountpoint"]
        if target.startswith(("/run/media/", "/media/", "/mnt/")):
            roots.append(target)
    result: list[str] = []
    seen: set[str] = set()
    for root in roots:
        resolved = os.path.realpath(os.path.expanduser(root))
        if resolved not in seen and os.path.isdir(resolved):
            seen.add(resolved)
            result.append(resolved)
    return result


def is_within_allowed(path: str, roots: Iterable[str] | None = None) -> bool:
    resolved = os.path.realpath(os.path.abspath(os.path.expanduser(path)))
    for root in roots or allowed_roots():
        try:
            if os.path.commonpath([resolved, root]) == root:
                return True
        except ValueError:
            continue
    return False


def list_mounts() -> list[dict[str, Any]]:
    user = os.environ.get("USER") or os.environ.get("LOGNAME") or str(os.getuid())
    mounts = read_mounts()
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for mount in mounts:
        target = mount["mountpoint"]
        removable_path = target.startswith(("/run/media/", "/media/", "/mnt/"))
        if not removable_path:
            continue
        info = mount_info(mount, user)
        if not info["writable"]:
            continue
        # Evita mostrar montajes que no aportan un destino útil o que son
        # duplicados del mismo punto.
        if target in seen:
            continue
        seen.add(target)
        result.append(info)
    # Añade el destino por defecto si no está entre los montajes dedicados.
    default = str(Path.home() / "Music")
    info = destination_info(default, create=False) if os.path.isdir(default) else None
    if info and info["mountpoint"] not in seen:
        result.append({
            "mountpoint": default,
            "device": info["device"],
            "fstype": info["fstype"],
            "label": "Música",
            "total": info["total"],
            "used": info["used"],
            "free": info["free"],
            "percent_used": info["percent_used"],
            "writable": info["writable"],
            "removable": False,
            "options": "",
            "fat32": info["fat32"],
            "is_default": True,
        })
    result.sort(key=lambda item: (not item.get("removable"), item["mountpoint"]))
    return result


def destination_info(path: str, *, create: bool = False) -> dict[str, Any]:
    """Inspecciona un destino potencial sin escribir en él salvo ``create``."""
    try:
        normalized = os.path.abspath(os.path.expanduser(path))
    except (TypeError, ValueError):
        raise StorageError("Ruta de destino no válida.", code="INVALID_PATH")
    if not normalized or "\x00" in normalized:
        raise StorageError("Ruta de destino no válida.", code="INVALID_PATH")
    if normalized == os.path.sep:
        raise StorageError("No se permite usar la raíz del sistema como destino.", code="INVALID_PATH")
    existing = normalized
    while not os.path.exists(existing):
        parent = os.path.dirname(existing)
        if parent == existing:
            break
        existing = parent
    if not os.path.isdir(existing):
        raise StorageError("La ruta de destino no es una carpeta.", code="NOT_A_DIRECTORY")
    if not os.access(existing, os.W_OK | os.X_OK):
        raise StorageError("No hay permisos de escritura en la carpeta de destino.", code="PERMISSION_DENIED")
    mount = _find_mount_for(existing)
    usage = _usage(existing)
    total, used, free = usage if usage else (None, None, None)
    # Comprueba que se pueda crear un archivo temporal en el ancestro.
    probe_ok = False
    if os.access(existing, os.W_OK | os.X_OK):
        try:
            fd, probe = tempfile.mkstemp(prefix=".ytmw-probe-", dir=existing)
            os.close(fd)
            os.unlink(probe)
            probe_ok = True
        except OSError:
            probe_ok = False
    if create and not os.path.isdir(normalized):
        try:
            os.makedirs(normalized, exist_ok=True)
        except OSError as exc:
            raise StorageError(f"No se pudo crear el destino: {exc.strerror or exc}", code="CREATE_FAILED")
    fstype = (mount or {}).get("fstype", "")
    return {
        "path": normalized,
        "exists": os.path.isdir(normalized),
        "parent": os.path.dirname(normalized),
        "writable": probe_ok,
        "device": (mount or {}).get("device", ""),
        "mountpoint": (mount or {}).get("mountpoint", ""),
        "fstype": fstype,
        "fat32": fstype.lower() in ("vfat", "fat", "fat32", "msdos"),
        "total": total,
        "used": used,
        "free": free,
        "percent_used": round(used / total * 100, 1) if total and used is not None else None,
        "fat32_max_file": FAT32_MAX_FILE if fstype.lower() in ("vfat", "fat", "fat32", "msdos") else None,
        "nearest_existing": existing,
    }


def ensure_destination(path: str) -> dict[str, Any]:
    info = destination_info(path, create=True)
    if not info["exists"]:
        raise StorageError("El destino no existe y no se pudo crear.", code="CREATE_FAILED")
    if not info["writable"]:
        raise StorageError("El destino no es escribible.", code="PERMISSION_DENIED")
    return info


def browse(path: str, *, limit: int = 500) -> dict[str, Any]:
    if not isinstance(path, str) or not path.strip():
        path = str(Path.home())
    path = os.path.abspath(os.path.expanduser(path.strip()))
    if not is_within_allowed(path):
        raise StorageError("Solo se pueden explorar carpetas bajo las raíces permitidas.", code="FORBIDDEN_PATH")
    if not os.path.isdir(path):
        raise StorageError("La carpeta no existe o no es un directorio.", code="NOT_FOUND")
    real = os.path.realpath(path)
    if not is_within_allowed(real):
        raise StorageError("La ruta resuelta queda fuera de las raíces permitidas.", code="FORBIDDEN_PATH")
    entries: list[dict[str, Any]] = []
    try:
        with os.scandir(real) as iterator:
            for entry in iterator:
                if entry.name.startswith("."):
                    continue
                try:
                    if not entry.is_dir(follow_symlinks=False):
                        continue
                except OSError:
                    continue
                child = os.path.join(real, entry.name)
                if os.path.islink(child):
                    resolved = os.path.realpath(child)
                    if not is_within_allowed(resolved):
                        continue
                entries.append({
                    "name": entry.name,
                    "path": child,
                    "writable": os.access(child, os.W_OK | os.X_OK),
                })
                if len(entries) >= limit:
                    break
    except PermissionError:
        raise StorageError("No hay permisos para leer esta carpeta.", code="PERMISSION_DENIED")
    except OSError as exc:
        raise StorageError(f"No se pudo leer la carpeta: {exc.strerror or exc}", code="READ_FAILED")
    entries.sort(key=lambda item: item["name"].casefold())
    parent = os.path.dirname(real)
    if parent == real or not is_within_allowed(parent):
        parent = None
    info = destination_info(real, create=False)
    return {
        "path": real,
        "parent": parent,
        "entries": entries,
        "roots": [{"label": _root_label(root), "path": root} for root in allowed_roots()],
        "storage": info,
        "truncated": len(entries) >= limit,
    }


def _root_label(root: str) -> str:
    home = str(Path.home())
    if root == home:
        return "Inicio"
    if root in ("/media", "/mnt", "/tmp", "/var/tmp"):
        return root
    return os.path.basename(root.rstrip("/")) or root


def create_folder(parent: str, name: str) -> str:
    if not isinstance(name, str):
        raise StorageError("Nombre de carpeta no válido.", code="INVALID_NAME")
    name = name.strip()
    if not name or name in (".", ".."):
        raise StorageError("Indica un nombre de carpeta.", code="INVALID_NAME")
    if "/" in name or "\\" in name or "\x00" in name:
        raise StorageError("El nombre no puede contener separadores.", code="INVALID_NAME")
    safe_name = sanitize_filename(name, max_length=120)
    if not safe_name or safe_name in (".", ".."):
        raise StorageError("El nombre de carpeta no es válido.", code="INVALID_NAME")
    parent = os.path.abspath(os.path.expanduser(parent))
    if not is_within_allowed(parent):
        raise StorageError("Solo se pueden crear carpetas bajo las raíces permitidas.", code="FORBIDDEN_PATH")
    info = destination_info(parent, create=False)
    if not info["writable"]:
        raise StorageError("No hay permisos para crear la carpeta.", code="PERMISSION_DENIED")
    target = os.path.join(parent, safe_name)
    try:
        os.mkdir(target)
    except FileExistsError:
        raise StorageError("Ya existe una carpeta con ese nombre.", code="ALREADY_EXISTS")
    except OSError as exc:
        raise StorageError(f"No se pudo crear la carpeta: {exc.strerror or exc}", code="CREATE_FAILED")
    return target


def sanitize_filename(value: str, *, ascii_names: bool = False, max_length: int = 120) -> str:
    text = unicodedata.normalize("NFC", str(value or ""))
    if ascii_names:
        text = unicodedata.normalize("NFKD", text)
        text = text.encode("ascii", "ignore").decode("ascii")
    text = text.replace("–", "-").replace("—", "-").replace("’", "'")
    text = _INVALID_CHARS.sub("", text)
    text = re.sub(r"\s+", " ", text).strip().strip(". ")
    if not text:
        text = "Sin titulo"
    stem = text.split(".", 1)[0].upper()
    if stem in _RESERVED:
        text = "_" + text
    if not text:
        text = "Sin titulo"
    return text[:max_length].rstrip(". ") or "Sin titulo"


def sanitize_component(value: str, *, ascii_names: bool = False, max_length: int = 120) -> str:
    return sanitize_filename(value, ascii_names=ascii_names, max_length=max_length)


def safe_relative(base: str, parts: Iterable[str]) -> str:
    """Construye una ruta bajo ``base`` sin permitir escapar de ella."""
    base = os.path.abspath(os.path.expanduser(base))
    cleaned: list[str] = []
    for part in parts:
        value = str(part or "").strip()
        if not value:
            continue
        if value in (".", ".."):
            raise StorageError("La ruta contiene un componente no permitido.", code="FORBIDDEN_PATH")
        if "/" in value or "\\" in value or "\x00" in value:
            value = sanitize_component(value)
        cleaned.append(value)
    target = os.path.abspath(os.path.join(base, *cleaned)) if cleaned else base
    if os.path.commonpath([target, base]) != base:
        raise StorageError("La ruta generada queda fuera del destino.", code="FORBIDDEN_PATH")
    return target


def unique_base(directory: str, base: str, extensions: Iterable[str]) -> str:
    exts = [ext if ext.startswith(".") else f".{ext}" for ext in extensions]
    candidate = base
    for index in range(2, 5000):
        if not any(os.path.exists(os.path.join(directory, candidate + ext)) for ext in exts):
            return candidate
        candidate = f"{base} ({index})"
    raise StorageError("Demasiadas colisiones de nombre en el destino.", code="NAME_COLLISION")


def reserve_workspace(destination: str, job_id: str, item_id: str) -> str:
    """Crea un espacio de trabajo oculto en el mismo filesystem que el destino."""
    root = os.path.join(destination, _TMP_PREFIX, str(job_id))
    work = os.path.join(root, str(item_id))
    try:
        os.makedirs(work, exist_ok=True)
        os.chmod(root, 0o700)
        os.chmod(work, 0o700)
    except OSError as exc:
        raise StorageError(f"No se pudo crear el espacio temporal: {exc.strerror or exc}", code="CREATE_FAILED")
    return work


def cleanup_workspace(path: str) -> None:
    if not path:
        return
    root = os.path.abspath(path)
    if _TMP_PREFIX not in root:
        return
    shutil.rmtree(root, ignore_errors=True)


def cleanup_empty_job_workspace(destination: str, job_id: str) -> None:
    """Elimina los directorios temporales vacíos de un trabajo terminado."""
    job_dir = os.path.join(os.path.abspath(destination), _TMP_PREFIX, str(job_id))
    try:
        if os.path.isdir(job_dir) and not os.listdir(job_dir):
            os.rmdir(job_dir)
        root = os.path.dirname(job_dir)
        if os.path.isdir(root) and not os.listdir(root):
            os.rmdir(root)
    except OSError:
        pass


def cleanup_stale_workspaces(destination: str, max_age_days: int = 7) -> int:
    """Elimina espacios temporales antiguos, nunca los de trabajos activos."""
    import time

    root = os.path.join(destination, _TMP_PREFIX)
    if not os.path.isdir(root):
        return 0
    cutoff = time.time() - max_age_days * 86400
    removed = 0
    try:
        for entry in os.scandir(root):
            if not entry.is_dir(follow_symlinks=False):
                continue
            try:
                if entry.stat().st_mtime < cutoff:
                    shutil.rmtree(entry.path, ignore_errors=True)
                    removed += 1
            except OSError:
                continue
    except OSError:
        return removed
    try:
        if not os.listdir(root):
            os.rmdir(root)
    except OSError:
        pass
    return removed


def publish_atomic(source: str, destination: str, *, overwrite: bool = False) -> None:
    """Publica un archivo sin dejar un nombre final incompleto.

    Si el archivo temporal está en el mismo filesystem se usa renombrado
    atómico. En Linux se usa ``renameat2(RENAME_NOREPLACE)`` cuando no se permite
    sobrescribir, de modo que un archivo que aparezca por una carrera no se pisa.
    Si no está disponible se usa un fallback seguro con enlace duro; en el peor
    caso, un filesystem sin hardlinks cae a una comprobación previa y renombrado.
    """
    source = os.path.abspath(source)
    destination = os.path.abspath(destination)
    if not os.path.isfile(source):
        raise StorageError("El archivo temporal no existe.", code="SOURCE_MISSING")
    os.makedirs(os.path.dirname(destination), exist_ok=True)
    if os.path.exists(destination) and not overwrite:
        raise StorageError("El archivo final ya existe.", code="ALREADY_EXISTS")
    try:
        same_fs = os.stat(source).st_dev == os.stat(os.path.dirname(destination)).st_dev
    except OSError:
        same_fs = False
    if same_fs:
        if overwrite:
            os.replace(source, destination)
            return
        try:
            _rename_noreplace(source, destination)
            return
        except OSError:
            # Puede fallar en algunos montajes; cae al copiado seguro.
            pass
    partial = os.path.join(
        os.path.dirname(destination),
        f".{os.path.basename(destination)}.{uuid.uuid4().hex[:10]}.part",
    )
    try:
        with open(source, "rb") as src_handle, open(partial, "wb") as dst_handle:
            shutil.copyfileobj(src_handle, dst_handle, length=1024 * 1024)
            dst_handle.flush()
            os.fsync(dst_handle.fileno())
        if not overwrite:
            _rename_noreplace(partial, destination)
        else:
            os.replace(partial, destination)
        try:
            os.unlink(source)
        except OSError:
            pass
    except Exception:
        try:
            if os.path.exists(partial):
                os.unlink(partial)
        except OSError:
            pass
        raise


def _rename_noreplace(source: str, destination: str) -> None:
    """Renombra sin sobrescribir, usando renameat2 en Linux cuando existe."""
    at_fdcwd = -100
    rename_noreplace_flag = 1
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        renameat2 = libc.renameat2
    except (OSError, AttributeError):
        renameat2 = None
    if renameat2 is not None:
        try:
            renameat2.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
            renameat2.restype = ctypes.c_int
            result = renameat2(
                at_fdcwd, os.fsencode(source), at_fdcwd, os.fsencode(destination),
                rename_noreplace_flag,
            )
        except (OSError, ValueError):
            result = -1
        if result == 0:
            return
        err = ctypes.get_errno()
        if err == errno.EEXIST:
            raise StorageError("El archivo final ya existe.", code="ALREADY_EXISTS")
        if err not in (errno.ENOSYS, errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP):
            raise OSError(err, os.strerror(err), destination)
    # Fallback POSIX: un enlace duro falla si el destino existe.
    if os.path.exists(destination):
        raise StorageError("El archivo final ya existe.", code="ALREADY_EXISTS")
    try:
        os.link(source, destination)
        os.unlink(source)
        return
    except FileExistsError:
        raise StorageError("El archivo final ya existe.", code="ALREADY_EXISTS")
    except OSError as exc:
        if exc.errno not in (errno.EPERM, errno.EOPNOTSUPP, errno.ENOTSUP, errno.EXDEV):
            raise
    # Último recurso para filesystems sin hardlinks (p. ej. FAT): se comprueba
    # de nuevo y se renombra. La app usa un único trabajador, y la ventana de
    # carrera con un proceso externo queda reducida al mínimo.
    if os.path.exists(destination):
        raise StorageError("El archivo final ya existe.", code="ALREADY_EXISTS")
    os.replace(source, destination)


def fsync_file(path: str) -> None:
    try:
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass


def _audio_kbps(audio: dict[str, Any]) -> int:
    fmt = audio.get("format", "mp3")
    quality = str(audio.get("quality", "320k"))
    if quality.startswith("vbr-"):
        try:
            level = int(quality.split("-", 1)[1])
        except (IndexError, ValueError):
            level = 2
        return max(96, 250 - level * 18)
    if quality.endswith("k") and quality[:-1].isdigit():
        base = int(quality[:-1])
    else:
        base = 320
    if fmt == "mp3":
        return base
    if fmt == "m4a":
        return min(base, 320)
    if fmt == "opus":
        return 160
    if fmt == "flac":
        return 900
    return 160


_VIDEO_KBPS = {240: 450, 360: 800, 480: 1400, 720: 2500, 1080: 4500}


def estimate_item_bytes(duration: float | None, config: dict[str, Any]) -> int | None:
    if not duration or duration <= 0:
        return None
    mode = config.get("mode")
    audio = config.get("audio") or {}
    video = config.get("video") or {}
    seconds = float(duration)
    if mode == "audio":
        return int(seconds * _audio_kbps(audio) * 1000 / 8 * 1.05)
    height = int(video.get("max_height", 720))
    video_kbps = _VIDEO_KBPS.get(height, 2500)
    total_kbps = video_kbps + 192
    if video.get("also_mp3"):
        total_kbps += _audio_kbps(audio)
    if video.get("keep_original") and video.get("container") == "avi":
        total_kbps += int(video_kbps * 0.9) + 160
    factor = 1.10
    return int(seconds * total_kbps * 1000 / 8 * factor)


def estimate_job(items: Iterable[dict[str, Any]], config: dict[str, Any]) -> dict[str, Any]:
    total = 0
    known = 0
    unknown = 0
    max_file = 0
    for item in items:
        duration = item.get("duration")
        size = estimate_item_bytes(duration, config)  # type: ignore[arg-type]
        if size is None:
            unknown += 1
        else:
            known += 1
            total += size
            max_file = max(max_file, size)
    baseline = 25 * 1024**2
    required = max(baseline, int(total * 1.15) + baseline) if known else baseline
    return {
        "estimated_bytes": total,
        "required_bytes": required,
        "known_duration_items": known,
        "unknown_duration_items": unknown,
        "largest_file_estimate": max_file,
        "approximate": True,
    }


def check_capacity(destination: str, items: Iterable[dict[str, Any]], config: dict[str, Any]) -> dict[str, Any]:
    info = destination_info(destination, create=False)
    estimate = estimate_job(items, config)
    free = info.get("free")
    errors: list[dict[str, str]] = []
    if free is not None and estimate["required_bytes"] > free:
        errors.append({
            "code": "INSUFFICIENT_STORAGE",
            "message": (
                f"Espacio insuficiente: se necesitan aproximadamente "
                f"{_human(estimate['required_bytes'])} y hay {_human(free)} libres."
            ),
        })
    if info.get("fat32") and estimate.get("largest_file_estimate", 0) > FAT32_MAX_FILE:
        errors.append({
            "code": "FAT32_FILE_TOO_LARGE",
            "message": "Una salida estimada supera el límite de 4 GiB por archivo de FAT32. Reduce la resolución/duración o usa otro filesystem.",
        })
    return {
        "storage": info,
        "estimate": estimate,
        "errors": errors,
    }


def _human(value: int | None) -> str:
    if value is None:
        return "desconocido"
    size = float(value)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def open_in_file_manager(path: str, opener: str = "xdg-open") -> None:
    """Abre una carpeta validada con argumentos en lista, sin shell."""
    import subprocess

    info = destination_info(path, create=False)
    if not info["exists"]:
        raise StorageError("La carpeta no existe.", code="NOT_FOUND")
    if not shutil.which(opener):
        raise StorageError("No se encontró xdg-open en este sistema.", code="OPENER_MISSING")
    try:
        subprocess.Popen(
            [opener, info["path"]],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as exc:
        raise StorageError(f"No se pudo abrir la carpeta: {exc.strerror or exc}", code="OPEN_FAILED")


def filesystem_stats(path: str) -> dict[str, Any]:
    try:
        st = os.statvfs(path)
        return {
            "block_size": st.f_frsize,
            "blocks": st.f_blocks,
            "free_blocks": st.f_bavail,
            "free_bytes": st.f_bavail * st.f_frsize,
        }
    except OSError:
        return {}

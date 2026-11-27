# -*- coding: utf-8 -*-
"""Ejecución segura de subprocesos y cancelación por grupos de procesos.

Nunca se usa ``shell=True``. Cada proceso se inicia en una sesión propia en
Linux para poder terminar también a sus hijos (por ejemplo, el FFmpeg que lanza
yt-dlp durante una descarga o conversión).
"""

from __future__ import annotations

import logging
import os
import signal
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Iterable

logger = logging.getLogger("ytmusic_web.process")

LineCallback = Callable[[str], None]
_LIVE_PROCESSES: set[subprocess.Popen[str]] = set()
_LIVE_LOCK = threading.Lock()


class ProcessCancelled(Exception):
    """Se lanza cuando la ejecución fue cancelada por el usuario."""


@dataclass
class ProcessOutcome:
    args: list[str]
    returncode: int
    cancelled: bool = False
    timed_out: bool = False
    duration: float = 0.0
    stdout_tail: list[str] = field(default_factory=list)
    stderr_tail: list[str] = field(default_factory=list)
    stdout: str = ""
    captured_truncated: bool = False

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.cancelled and not self.timed_out

    @property
    def error_text(self) -> str:
        parts = [line for line in self.stderr_tail if line.strip()]
        if not parts:
            parts = [line for line in self.stdout_tail if line.strip()]
        return "\n".join(parts[-20:])[:8000]


def _terminate_process(proc: subprocess.Popen[str], grace: float = 4.0) -> None:
    if proc.poll() is not None:
        return
    try:
        if os.name == "posix":
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        else:  # pragma: no cover - el proyecto objetivo es Linux
            proc.terminate()
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.terminate()
        except OSError:
            pass
    deadline = time.monotonic() + grace
    while proc.poll() is None and time.monotonic() < deadline:
        time.sleep(0.05)
    if proc.poll() is None:
        try:
            if os.name == "posix":
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            else:  # pragma: no cover
                proc.kill()
        except (ProcessLookupError, PermissionError, OSError):
            try:
                proc.kill()
            except OSError:
                pass


def terminate_all() -> None:
    """Mata todos los procesos vivos al apagar el servidor."""
    with _LIVE_LOCK:
        processes = list(_LIVE_PROCESSES)
    for proc in processes:
        _terminate_process(proc, grace=2.0)
    with _LIVE_LOCK:
        _LIVE_PROCESSES.clear()


def _register(proc: subprocess.Popen[str]) -> None:
    with _LIVE_LOCK:
        _LIVE_PROCESSES.add(proc)


def _unregister(proc: subprocess.Popen[str]) -> None:
    with _LIVE_LOCK:
        _LIVE_PROCESSES.discard(proc)


def _reader(
    stream,
    callback: LineCallback | None,
    tail: deque[str],
    capture: list[str] | None,
    max_capture: int,
    state: dict[str, object],
) -> None:
    try:
        for raw_line in iter(stream.readline, ""):
            line = raw_line.rstrip("\r\n")
            tail.append(line[:8000])
            if capture is not None:
                current = state.get("captured_bytes", 0)
                encoded = line.encode("utf-8", "replace")
                if isinstance(current, int) and current + len(encoded) <= max_capture:
                    capture.append(raw_line)
                    state["captured_bytes"] = current + len(encoded)
                else:
                    state["captured_truncated"] = True
            if callback is not None:
                try:
                    callback(line)
                except Exception:  # un callback nunca debe romper la lectura
                    logger.exception("Error en callback de subproceso")
    except (OSError, ValueError):
        pass
    finally:
        try:
            stream.close()
        except OSError:
            pass


def run(
    args: Iterable[str],
    *,
    on_stdout: LineCallback | None = None,
    on_stderr: LineCallback | None = None,
    cancel_event: threading.Event | None = None,
    timeout: float | None = None,
    cwd: str | os.PathLike[str] | None = None,
    env: dict[str, str] | None = None,
    capture_stdout: bool = False,
    max_capture: int = 32 * 1024 * 1024,
) -> ProcessOutcome:
    """Ejecuta un comando y devuelve su resultado sin bloquear los pipes.

    ``cancel_event`` y ``timeout`` terminan el grupo de procesos completo. El
    stdout/stderr se consumen en hilos separados para evitar interbloqueos.
    """
    command = [os.fspath(part) for part in args]
    if not command:
        raise ValueError("lista de argumentos vacía")
    if any("\x00" in part for part in command):
        raise ValueError("argumento con byte NUL")

    started = time.monotonic()
    proc = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        cwd=os.fspath(cwd) if cwd else None,
        env=env,
        start_new_session=True,
    )
    _register(proc)
    stdout_tail: deque[str] = deque(maxlen=250)
    stderr_tail: deque[str] = deque(maxlen=250)
    captured: list[str] = []
    state: dict[str, object] = {"captured_bytes": 0, "captured_truncated": False}
    threads = [
        threading.Thread(
            target=_reader,
            args=(proc.stdout, on_stdout, stdout_tail, captured if capture_stdout else None,
                  max_capture, state),
            daemon=True,
            name="ytmw-stdout",
        ),
        threading.Thread(
            target=_reader,
            args=(proc.stderr, on_stderr, stderr_tail, None, max_capture, state),
            daemon=True,
            name="ytmw-stderr",
        ),
    ]
    for thread in threads:
        thread.start()

    cancelled = False
    timed_out = False
    deadline = started + timeout if timeout else None
    try:
        while True:
            if proc.poll() is not None:
                break
            if cancel_event is not None and cancel_event.is_set():
                cancelled = True
                _terminate_process(proc)
                break
            if deadline is not None and time.monotonic() > deadline:
                timed_out = True
                _terminate_process(proc)
                break
            time.sleep(0.08)
    finally:
        # Aseguramos que los lectores terminen incluso si el proceso fue matado.
        for thread in threads:
            thread.join(timeout=3.0)
        try:
            proc.wait(timeout=3.0)
        except subprocess.TimeoutExpired:  # pragma: no cover
            _terminate_process(proc, grace=0.5)
        _unregister(proc)

    duration = time.monotonic() - started
    return ProcessOutcome(
        args=command,
        returncode=proc.returncode if proc.returncode is not None else -1,
        cancelled=cancelled,
        timed_out=timed_out,
        duration=duration,
        stdout_tail=list(stdout_tail),
        stderr_tail=list(stderr_tail),
        stdout="".join(captured),
        captured_truncated=bool(state.get("captured_truncated")),
    )


def command_version(path: str, *, timeout: float = 5.0) -> str | None:
    """Devuelve la primera línea de versión de un ejecutable, o None."""
    if not path:
        return None
    if os.path.sep in path:
        if not os.access(path, os.X_OK):
            return None
    elif not _which(path):
        return None
    for flag in ("--version", "-version"):
        try:
            outcome = run([path, flag], timeout=timeout, capture_stdout=True, max_capture=65536)
        except (OSError, ValueError):
            return None
        if outcome.ok:
            text = outcome.stdout.strip() or "\n".join(outcome.stdout_tail).strip()
            return text.splitlines()[0][:200] if text else "instalado"
        # FFmpeg acepta -version; yt-dlp --version; probamos el siguiente flag.
    return None


def _which(command: str) -> str | None:
    from shutil import which

    return which(command)

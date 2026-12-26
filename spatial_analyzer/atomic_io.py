"""Atomares Schreiben von Textdateien (Befunde #19, #28, #33, #35; 09.12.2026).

Erst in eine Temp-Datei im Zielordner schreiben, auf die Platte bringen und
dann per `os.replace` an den Zielort: ein Abbruch hinterlaesst nie eine halb
geschriebene Datei, und eine vorhandene Datei bleibt bis zum Ersetzen intakt.
"""

from __future__ import annotations

import errno
import hashlib
import os
import tempfile
import time
from pathlib import Path


def _rename_exclusive(source: str | Path, target: Path) -> None:
    """Ein einziger Systemaufruf. Ein Platzhalter mit replace wäre austauschbar."""
    import ctypes
    import sys

    src, dst = os.fsencode(source), os.fsencode(target)
    if b"\0" in src or b"\0" in dst:
        raise ValueError("Nullbyte im Dateinamen")
    if sys.platform in ("linux", "darwin"):
        libc = ctypes.CDLL(None, use_errno=True)
        path, flag = ctypes.c_char_p, ctypes.c_uint
        if sys.platform == "linux" and hasattr(libc, "renameat2"):
            rename = libc.renameat2
            rename.argtypes = [ctypes.c_int, path, ctypes.c_int, path, flag]
            rename.restype = ctypes.c_int
            result = rename(-100, src, -100, dst, 1)  # AT_FDCWD, RENAME_NOREPLACE
        elif sys.platform == "darwin" and hasattr(libc, "renamex_np"):
            rename = libc.renamex_np
            rename.argtypes = [path, path, flag]
            rename.restype = ctypes.c_int
            result = rename(src, dst, 4)  # RENAME_EXCL
        else:
            result = None
        if result == 0:
            return
        if result is not None:
            code = ctypes.get_errno()
            raise OSError(code, os.strerror(code), target)
    raise OSError(errno.ENOTSUP, "Sicheres Anlegen fehlt. Anderes Ziel wählen.", target)


def publish_new_file(source: str | Path, target: Path) -> None:
    """Fertige Datei im Zielordner ohne Ersetzen veröffentlichen. Tempname beim Aufrufer."""
    if os.name == "nt":
        os.rename(source, target)
        return
    try:
        os.link(source, target)
    except OSError as exc:
        unsupported = {errno.EPERM, errno.EACCES, errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOSYS}
        if exc.errno not in unsupported:
            raise
        _rename_exclusive(source, target)


def replace_with_retry(source: Path, target: Path) -> None:
    """Überbrückt eine kurze Windows-Dateisperre (#273), höchstens 2 s Wartezeit."""
    for delay in (0.05, 0.1, 0.2, 0.4, 0.5, 0.75):
        try:
            source.replace(target)
            return
        except PermissionError:
            time.sleep(delay)
    source.replace(target)


def atomic_write_text(path: str | Path, text: str, *, newline: str | None = None) -> Path:
    """Schreibt `text` (UTF-8) atomar nach `path` und gibt den Pfad zurueck."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline=newline) as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        replace_with_retry(Path(tmp), target)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return target


def sha256_of(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

"""Atomares Schreiben von Textdateien (Befunde #19, #28, #33, #35; 09.12.2026).

Erst in eine Temp-Datei im Zielordner schreiben, auf die Platte bringen und
dann per `os.replace` an den Zielort: ein Abbruch hinterlaesst nie eine halb
geschriebene Datei, und eine vorhandene Datei bleibt bis zum Ersetzen intakt.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path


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
        os.replace(tmp, target)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return target


def sha256_of(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

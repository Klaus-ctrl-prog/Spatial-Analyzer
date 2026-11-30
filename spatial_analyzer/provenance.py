"""Herkunftsangaben (Provenance) fuer Import und Bericht.

Zweck: Ergebnisse bleiben ueber REW-Versionen, Kalibrierdateien und
Analyzer-Staende hinweg nachvollziehbar (Forschungsfrage 30, REW-5.40-
Hinweise in docs/REW_540_HINWEISE.md). Bezug: docs/SPECIFICATION.md
Abschnitt 3.A (Datenimport) und 3.F (Berichte).

Reine Dokumentation: Nichts hier beeinflusst Berechnung, Gates oder
Exporte. Nicht ermittelbare Angaben werden als `None` eingetragen, nie
geraten.
"""

from __future__ import annotations

import hashlib
import platform
import subprocess
from pathlib import Path
from typing import Any

from spatial_analyzer import __version__

# Von REW `GET /measurements/{uuid}` uebernommene Felder (REW-Name -> Schluessel).
REW_META_FIELDS: dict[str, str] = {
    "rewVersion": "rew_version",
    "sampleRate": "sample_rate_hz",
    "micCalPath": "mic_cal_path",
    "soundcardCalPath": "soundcard_cal_path",
    "date": "date",
}


def file_sha256(path: str | Path | None) -> str | None:
    """SHA-256 einer lokal lesbaren Datei, sonst None."""
    if not path:
        return None
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except (OSError, ValueError):
        return None


def _git(args: list[str], cwd: Path) -> str | None:
    try:
        out = subprocess.run(
            ["git", *args], cwd=cwd, capture_output=True, text=True, timeout=5, check=True
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip()


def analyzer_build_info() -> dict[str, Any]:
    """Version und (falls aus einem Git-Arbeitsbaum gestartet) Commit des Analyzers."""
    repo = Path(__file__).resolve().parent.parent
    commit = _git(["rev-parse", "HEAD"], repo) if (repo / ".git").exists() else None
    dirty: bool | None = None
    if commit:
        status = _git(["status", "--porcelain", "--untracked-files=no"], repo)
        dirty = None if status is None else bool(status)
    return {
        "analyzer_version": __version__,
        "git_commit": commit or None,
        "git_dirty": dirty,
        "python_version": platform.python_version(),
    }


def measurement_provenance(meta: dict[str, Any] | None, ir_windows_raw: dict[str, Any] | None) -> dict[str, Any]:
    """Herkunft einer REW-Messung aus Metadaten und IR-Fenstern.

    `meta` ist die Antwort von `GET /measurements/{uuid}` (oder None, wenn
    nicht abrufbar). Der Hash der Mikrofon-Kalibrierdatei wird nur
    berechnet, wenn der von REW gemeldete Pfad lokal lesbar ist.
    """
    result: dict[str, Any] = {key: None for key in REW_META_FIELDS.values()}
    if isinstance(meta, dict):
        for rew_key, key in REW_META_FIELDS.items():
            value = meta.get(rew_key)
            if isinstance(value, (str, int, float)) and not isinstance(value, bool):
                result[key] = value
    cal = result["mic_cal_path"]
    result["mic_cal_sha256"] = file_sha256(cal) if isinstance(cal, str) else None
    result["ir_windows"] = dict(ir_windows_raw) if isinstance(ir_windows_raw, dict) else None
    return result

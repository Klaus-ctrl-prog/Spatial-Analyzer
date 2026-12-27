"""Two-phase integrity records for session manifests, under the session writer lock.

See docs/SPECIFICATION.md, Wohnzimmer im Fenster (#284), for resume semantics.
"""
from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path
from typing import Any, NoReturn

from .atomic_io import atomic_write_text

UNPROVEN = "Früherer Stand ohne Integritätsnachweis. Herkunft bleibt ungeprüft."


class Conflict(ValueError):
    """Previously saved session no longer matches its evidence."""


def checksum(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def conflict(path: Path, side: Path, reason: str, note: Path | None = None) -> NoReturn:
    """Only save evidence. Never replace a source or reuse an earlier backup directory."""
    try:
        folder = Path(tempfile.mkdtemp(prefix="Konflikt-", dir=path.parent))
        for src in (path, side, note):
            if src is None or not src.is_file() or src.is_symlink():
                continue
            raw = src.read_bytes()
            dest = folder / src.name
            with dest.open("xb") as stream:
                stream.write(raw)
            if dest.read_bytes() != raw:
                raise OSError("Kopie nicht lesbar")
        detail = f"Kopie unter {folder}."
    except OSError as exc:
        detail = f"Kopie unvollständig ({exc}). Ordner separat sichern."
    raise Conflict(f"Stopp. {reason} {detail} Vor dem Fortsetzen Original und Sicherung prüfen.")


def differences(record: Any, name: str, run: str | None, sha: str, count: int) -> list[str]:
    """One comparison for resume and import. Legacy files have an explicit null run ID."""
    fields = {"manifest_name": (name, "Dateiname"), "run_id": (run, "Sitzung (run_id)"),
              "sha256": (sha, "Prüfsumme (SHA-256)"), "n_entries": (count, "Eintragszahl (n_entries)")}
    return [label for key, (expected, label) in fields.items()
            if not isinstance(record, dict) or key not in record
            or type(record[key]) is not type(expected) or record[key] != expected]


def inspect(path: Path, side: Path, raw: bytes, manifest: dict[str, Any]) -> dict[str, Any]:
    """Require evidence even for historical files. Reading alone remains possible."""
    run = manifest.get("run_id")
    count = len(manifest.get("entries", []))
    sha = checksum(raw)
    try:
        envelope = json.loads(side.read_bytes())
    except FileNotFoundError:
        conflict(path, side, "Prüfdatei (.integritaet) fehlt. Erst gemeinsam prüfen. "
                 "Nach Klärung nur an einer Kopie fortsetzen (python -m spatial_analyzer.session_recovery --help).")
    except (OSError, ValueError, RecursionError):
        conflict(path, side, "Begleitdatei unlesbar.")
    if not isinstance(envelope, dict):
        conflict(path, side, "Ungültige Begleitdatei.")
    # Before the manifest swap the previous record is current. After it only the
    # pending one matches. Never carry an unrelated pending record forward.
    reasons = []
    for label, record in (("Prüfdatei", envelope), ("Zwischenstand", envelope.get("pending"))):
        if not isinstance(record, dict):
            continue
        errors = differences(record, path.name, run, sha, count)
        if not errors:
            return {k: v for k, v in record.items() if k != "pending"}
        reasons.append(f"{label} weicht ab bei {', '.join(errors)}.")
    conflict(path, side, " ".join(reasons))


def previous_record(path: Path, side: Path, loaded: str | None, run_id: str | None,
                    notes: Path | None = None) -> dict[str, Any]:
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        if loaded is not None or side.exists() or side.is_symlink():
            conflict(path, side, "Manifest fehlt.")
        return {}
    if path.is_symlink() or side.is_symlink():
        conflict(path, side, "Verknüpftes Manifest oder verknüpfte Begleitdatei.")
    if loaded != checksum(raw):
        conflict(path, side, "Das Manifest wurde seit dem Laden geändert.")
    data = json.loads(raw)
    if data.get("run_id") != run_id:
        conflict(path, side, "Fremde Sitzung.")
    record = inspect(path, side, raw, data)
    if UNPROVEN in data.get("resume_warnings", []):
        record["unproven"] = True
    if notes is not None:
        for entry in data["entries"]:
            if entry.get("status", "completed") != "completed":
                continue
            name = entry["measurement_name"] + ".txt"
            if Path(name).name != name:
                conflict(path, side, "Ungültiger Notizname.")
            note = notes / name
            if note.is_symlink():
                conflict(path, side, "Verknüpfte Notiz.")
            if note.is_file() and note.read_bytes().replace(b"\r\n", b"\n") != entry.get("notes_text", "").encode():
                conflict(path, side, f"Notiz {name} widerspricht dem Manifest.", note)
    return record


def stage(path: Path, side: Path, old: dict[str, Any], payload: bytes, run_id: str | None, count: int) -> None:
    pending = dict(run_id=run_id, manifest_name=path.name, sha256=checksum(payload), n_entries=count)
    atomic_write_text(side, json.dumps({**old, "pending": pending}, indent=2))

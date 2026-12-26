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


def inspect(path: Path, side: Path, raw: bytes, manifest: dict[str, Any]) -> dict[str, Any]:
    """Return the verified current record, or an explicitly unproven legacy record."""
    run = manifest.get("run_id")
    count = len(manifest["entries"])
    sha = checksum(raw)
    try:
        envelope = json.loads(side.read_bytes())
    except FileNotFoundError:
        if "integrity_required" in manifest or side.is_symlink():
            conflict(path, side, "Begleitdatei fehlt.")
        return dict(run_id=run, manifest_name=path.name, sha256=sha, n_entries=count, unproven=True)
    except (ValueError, RecursionError):
        conflict(path, side, "Begleitdatei unlesbar.")
    if not isinstance(envelope, dict):
        conflict(path, side, "Ungültige Begleitdatei.")
    # Before the manifest swap the previous record is current. After it only the
    # pending one matches. Never carry an unrelated pending record forward.
    for record in (envelope, envelope.get("pending")):
        if (
            isinstance(record, dict) and record.get("run_id") == run
            and record.get("manifest_name") == path.name and record.get("sha256") == sha
            and type(record.get("n_entries")) is int and record["n_entries"] == count
        ):
            return {k: v for k, v in record.items() if k != "pending"}
    conflict(path, side, "Manifest und Begleitdatei passen nicht zusammen.")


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

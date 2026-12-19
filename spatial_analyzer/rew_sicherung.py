"""G2: Inhaltskontrolle lokaler REW-Sicherungen. Siehe docs/SPECIFICATION.md 3.H."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np

from .mdat import MdatParser
from .rew_client import RewApiError


def ordner() -> Path:
    return Path.home() / "Documents" / "Spatial-Sicherungen"


def digest(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def ir_digest(samples: np.ndarray) -> str:
    return hashlib.sha256(samples.astype(">f4").tobytes()).hexdigest()


def pruefe_datei(pfad: Path, erwartet: dict[str, Any]) -> str:
    """UUID nur zur Zuordnung. IR separat gegen die unveraenderte API-Antwort pruefen."""
    raw = pfad.read_bytes()
    daten = MdatParser().parse_bytes_all(raw)
    if daten.skipped or not daten.records or len(daten.records) != len(erwartet):
        raise RewApiError("Sicherung unvollstaendig oder ohne pruefbare Impulsantwort")
    gesehen: set[str] = set()
    for record in daten.records:
        uid = record.unknown_fields["rew_measurement"]["uuid"]
        ir = record.impulse_response
        if not uid or uid in gesehen or uid not in erwartet or ir is None:
            raise RewApiError("Sicherung mit fehlender, doppelter oder unbekannter Messung")
        gesehen.add(uid)
        soll = erwartet[uid]
        # REW b156, docs/belege/rew_rohdaten_b156_20261219.json, ir_rueckweg.
        percent = ir.samples.astype(np.float32) * np.float32(100)
        if (ir_digest(percent) != soll["ir"] or ir.start_time_s != soll["start"]
                or abs(ir.sample_interval_s * soll["rate"] - 1.0) > 1e-6):
            raise RewApiError(f"Sicherung: IR oder Zeitbezug abweichend bei {uid}")
    return hashlib.sha256(raw).hexdigest()

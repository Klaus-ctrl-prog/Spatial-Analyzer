"""Geraete-Einstellungen per Anweisung + Datei in die REW-Notes bringen.

Saxx DS120 und Mosconi PICO lassen sich nicht direkt vom Geraet auslesen
(kein belegtes USB-Protokoll). Die Session fordert deshalb zur richtigen
Zeit auf, den aktuellen Zustand in der Hersteller-Software als Datei zu
speichern, findet die neue Datei selbst und uebersetzt sie in Klartext:
- Saxx: `.datdsp` (adapters/saxx_ds120/datdsp_decoder.py)
- Mosconi: `.SD4` (adapters/mosconi_pico/sd4_reader.py)

Nur lesend (docs/SPECIFICATION.md Abschnitt 2: keine Hardware-Schnittstelle,
kein Schreiben in Geraete-Dateien). Eine Datei zaehlt nur, wenn sie NACH der Anweisung geschrieben wurde - so kann
nie ein alter Stand versehentlich in die Notes geraten.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from spatial_analyzer.adapters.mosconi_pico import sd4_reader
from spatial_analyzer.adapters.mosconi_pico.sd4 import Sd4Error
from spatial_analyzer.adapters.saxx_ds120 import datdsp_decoder


@dataclass(frozen=True)
class DeviceKind:
    key: str
    label: str
    suffix: str
    instruction: str
    reader: Callable[[Path], list[str]]
    errors: tuple[type[Exception], ...]


DEVICES: dict[str, DeviceKind] = {
    "saxx": DeviceKind(
        "saxx",
        "Saxx DS120",
        ".datdsp",
        "Saxx-Software: aktuellen Zustand als Datei (.datdsp) speichern",
        datdsp_decoder.settings_lines,
        (datdsp_decoder.DecodeError, OSError),
    ),
    "mosconi": DeviceKind(
        "mosconi",
        "Mosconi PICO",
        ".sd4",
        "Mosconi-GUI: aktuelles Setup als Datei (.SD4) speichern",
        sd4_reader.settings_lines,
        (Sd4Error, OSError),
    ),
}


def newest_file_since(folder: Path, suffix: str, since: float) -> Path | None:
    if not folder.is_dir():
        return None
    candidates = [
        p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == suffix and p.stat().st_mtime >= since
    ]
    return max(candidates, key=lambda p: p.stat().st_mtime, default=None)


def capture_device_settings(
    kind: str,
    folder: str | Path,
    reason: str,
    input_fn: Callable[[str], str] = input,
    print_fn: Callable[[str], None] = print,
    clock: Callable[[], float] = time.time,
) -> dict[str, object] | None:
    """Anweisung ausgeben, auf die neue Datei warten, Klartext liefern.

    Rueckgabe: {"device", "file", "lines", "read_at", "reason"} oder None,
    wenn der Nutzer bewusst ohne Datei weitermacht (`s`)."""
    dev = DEVICES[kind]
    target = Path(folder)
    target.mkdir(parents=True, exist_ok=True)
    # 2 s Toleranz fuer Dateisystem-Zeitaufloesung.
    since = clock() - 2.0
    print_fn(f"\n>>> {dev.label} ({reason}): {dev.instruction}")
    print_fn(f"    Ordner: {target}")
    while True:
        answer = input_fn("    Gespeichert? [Enter]=einlesen  [s]=ohne Datei weiter > ").strip().lower()
        if answer == "s":
            print_fn(f"    WARNUNG: {dev.label}-Einstellungen fehlen in den Notes.")
            return None
        found = newest_file_since(target, dev.suffix, since)
        if found is None:
            print_fn(f"    Keine neue {dev.suffix}-Datei in {target} gefunden (nur Dateien nach der Anweisung zaehlen).")
            continue
        try:
            lines = dev.reader(found)
        except dev.errors as exc:
            print_fn(f"    Datei {found.name} nicht lesbar: {exc}")
            continue
        print_fn(f"    {dev.label}: {found.name} eingelesen ({len(lines)} Zeilen).")
        return {
            "device": kind,
            "file": str(found),
            "lines": lines,
            "read_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "reason": reason,
        }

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

import hashlib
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
    instruction: tuple[str, ...]
    reader: Callable[[Path], list[str]]
    errors: tuple[type[Exception], ...]
    # Dateiendungen der FALSCHEN Speicheroption -> Hinweis, was stattdessen.
    wrong_suffixes: tuple[tuple[str, str], ...] = ()


DEVICES: dict[str, DeviceKind] = {
    "saxx": DeviceKind(
        "saxx",
        "Saxx DS120",
        ".datdsp",
        (
            # Menuepunkte aus dem Programmtext der Saxx-Software V1.0.8 (05.12.2026).
            'Saxx-Software (Saxx am PC angeschlossen): Menuepunkt "Save file from device" waehlen,',
            "Dateityp .datdsp, Name egal, in den Ordner unten speichern.",
            'NICHT "Save preset" (schreibt ins Geraet) und NICHT "Save all presets to PC" (.datgrp, alle 20 Presets).',
        ),
        datdsp_decoder.settings_lines,
        (datdsp_decoder.DecodeError, OSError),
        ((".datgrp", 'Das war "Save all presets to PC" (.datgrp). Bitte "Save file from device" (.datdsp) nehmen.'),),
    ),
    "mosconi": DeviceKind(
        "mosconi",
        "Mosconi PICO",
        ".sd4",
        (
            # Menuename vom Nutzer bestaetigt (05.12.2026): "Save full setup" -> .SD4.
            'Mosconi-GUI (Geraet verbunden): "Save full setup" waehlen (Datei .SD4),',
            'Name egal, in den Ordner unten. NICHT "Save preset" (nur ein Preset, vermutlich .PR4).',
        ),
        sd4_reader.settings_lines,
        (Sd4Error, OSError),
        ((".pr4", "Das war \"Save preset\" (.PR4). Bitte \"Save full setup\" (.SD4) nehmen."),),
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

    Rueckgabe: {"device", "file", "sha256", "lines", "read_at", "reason"} oder None,
    wenn der Nutzer bewusst ohne Datei weitermacht (`s`)."""
    dev = DEVICES[kind]
    target = Path(folder)
    target.mkdir(parents=True, exist_ok=True)
    # 2 s Toleranz fuer Dateisystem-Zeitaufloesung.
    since = clock() - 2.0
    print_fn(f"\n>>> {dev.label} ({reason}):")
    for line in dev.instruction:
        print_fn(f"    {line}")
    print_fn(f"    Ordner: {target}")
    while True:
        answer = input_fn("    Gespeichert? [Enter]=einlesen  [s]=ohne Datei weiter  [q]=Pause > ").strip().lower()
        if answer == "s":
            print_fn(f"    WARNUNG: {dev.label}-Einstellungen fehlen in den Notes.")
            return None
        found = newest_file_since(target, dev.suffix, since)
        if found is None:
            print_fn(f"    Keine neue {dev.suffix}-Datei in {target} gefunden (nur Dateien nach der Anweisung zaehlen).")
            for suffix, hint in dev.wrong_suffixes:
                if newest_file_since(target, suffix, since) is not None:
                    print_fn(f"    {hint}")
            continue
        try:
            # Pruefsumme vor und nach dem Einlesen: schreibt die Geraete-Software
            # noch, passen Hash und Klartext sonst nicht zusammen.
            digest = hashlib.sha256(found.read_bytes()).hexdigest()
            lines = dev.reader(found)
            if hashlib.sha256(found.read_bytes()).hexdigest() != digest:
                print_fn(f"    Datei {found.name} hat sich beim Einlesen geaendert. Speichern abwarten, dann Enter.")
                continue
        except dev.errors as exc:
            print_fn(f"    Datei {found.name} nicht lesbar: {exc}")
            continue
        print_fn(f"    {dev.label}: {found.name} eingelesen ({len(lines)} Zeilen).")
        return {
            "device": kind,
            "file": str(found),
            "sha256": digest,
            "lines": lines,
            "read_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "reason": reason,
        }

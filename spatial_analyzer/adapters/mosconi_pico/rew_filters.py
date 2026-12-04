"""REW-Filterliste (GET /measurements/<id>/filters) -> PEQ-Bandliste fuer den SD4-Schreiber.

Reine Umformung, keine Filterberechnung. Nimmt nur aktive Peaking-Filter (REW-Typ "PK") und laesst
Baender weg, die ausserhalb des Durchlassbereichs des Wegs liegen (dort wirkt die Weiche ohnehin).
Alles Weggelassene oder Auffaellige wird als Meldung zurueckgegeben, damit der Aufrufer es sieht.

Doppelte (entschieden 04.12.2026): REW wendet exakt gleiche Filter beide an (Wirkung addiert sich). Standard
ist deshalb "erhalten": beide werden uebernommen und als Hinweis gemeldet. Entfernt wird ein exakter Doppelter
nur, wenn der Aufrufer es mit `drop_exact_duplicates=True` ausdruecklich bestaetigt (dann Meldung
"weggelassen"). Doppelt heisst exakt gleiche Werte (fc, gain, q wie von REW geliefert). Nahe, aber verschiedene
Filter (z. B. 100,04 Hz gegen 100,0 Hz) sind keine Doppelten. Sie koennen im SD4 gleich quantisiert werden
(ganze Hz, Q/Gain in 1/1024); `patch_peq` meldet solche nach der Quantisierung identischen Baender in
`adjustments` (die Rundungsmeldung allein greift erst ab 0,05 Hz Abweichung).

Grenzen (fail-closed, RewFilterError): nicht endliche Werte, bool statt Zahl, und mehr als
`BANDS_PER_SLOT` (10, SD4-Dateikapazitaet je Kanal) uebrig bleibende Baender - nichts wird still abgeschnitten.
"""

from __future__ import annotations

import math
from typing import Any

from spatial_analyzer.adapters.mosconi_pico.sd4 import BANDS_PER_SLOT

HALF_OCTAVE = 2 ** 0.5


class RewFilterError(ValueError):
    """Ungueltige REW-Filterliste oder Durchlassbereich."""


def peq_from_rew_filters(filters: list[dict[str, Any]], *, passband_hz: tuple[float, float] | None = None,
                         margin: float = HALF_OCTAVE, drop_exact_duplicates: bool = False,
                         ) -> tuple[list[dict[str, float]], list[str]]:
    """Gibt (Bandliste fuer `export_sd4(peq=...)`, Meldungen zu weggelassenen oder auffaelligen Filtern) zurueck.

    Exakte Doppelte bleiben standardmaessig beide erhalten (wie in REW) und zaehlen zur Bandgrenze; nur mit
    `drop_exact_duplicates=True` (ausdrueckliche Bestaetigung des Aufrufers) wird der zweite weggelassen.

    Ohne `passband_hz` wird nichts wegen der Lage weggelassen. Mit Durchlassbereich (lo, hi) bleiben Filter
    mit lo/margin <= fc <= hi*margin (Standard: eine halbe Oktave Spielraum).
    """
    if not isinstance(filters, list):
        raise RewFilterError("Filterliste muss eine Liste sein.")
    if passband_hz is not None:
        lo, hi = passband_hz
        if not all(isinstance(v, (int, float)) and math.isfinite(v) and v > 0 for v in (lo, hi)) or lo >= hi:
            raise RewFilterError("passband_hz muss (unten, oben) mit 0 < unten < oben sein.")
        if not isinstance(margin, (int, float)) or margin < 1:
            raise RewFilterError("margin muss >= 1 sein.")
    if not isinstance(drop_exact_duplicates, bool):
        raise RewFilterError("drop_exact_duplicates muss True oder False sein.")
    bands: list[dict[str, float]] = []
    dropped: list[str] = []
    seen: dict[tuple[float, float, float], Any] = {}
    for f in filters:
        if not isinstance(f, dict):
            raise RewFilterError("Filtereintrag ist kein Objekt.")
        typ, idx = f.get("type"), f.get("index", "?")
        if typ in (None, "None"):
            continue
        if not f.get("enabled", False):
            dropped.append(f"Filter {idx}: ausgeschaltet")
            continue
        if typ != "PK":
            dropped.append(f"Filter {idx}: Typ {typ} wird nicht uebernommen (nur PK)")
            continue
        try:
            raw = (f["frequency"], f["gaindB"], f["q"])
            if any(isinstance(v, bool) for v in raw):
                raise TypeError("bool")
            fc, gain, q = (float(v) for v in raw)
        except (KeyError, TypeError, ValueError) as exc:
            raise RewFilterError(f"Filter {idx}: frequency, gaindB und q als Zahlen erforderlich.") from exc
        if not all(math.isfinite(v) for v in (fc, gain, q)):
            raise RewFilterError(f"Filter {idx}: frequency, gaindB und q muessen endlich sein.")
        if passband_hz is not None and not passband_hz[0] / margin <= fc <= passband_hz[1] * margin:
            dropped.append(f"Filter {idx}: {fc:g} Hz ausserhalb des Durchlassbereichs {passband_hz[0]:g}-{passband_hz[1]:g} Hz")
            continue
        key = (fc, gain, q)  # exakt, nicht gerundet: nahe, verschiedene Filter sind keine Doppelten
        if key in seen:
            what = f"Filter {idx}: exakter Doppelter von Filter {seen[key]} ({fc:g} Hz, {gain:g} dB, Q {q:g}); "
            if drop_exact_duplicates:
                dropped.append(what + "auf Bestaetigung weggelassen (REW wendet beide an)")
                continue
            dropped.append(what + "beide uebernommen wie in REW (Wirkung addiert sich) - pruefen")
        else:
            seen[key] = idx
        bands.append({"fc_hz": fc, "gain_db": gain, "q": q})
    if len(bands) > BANDS_PER_SLOT:
        raise RewFilterError(f"{len(bands)} Baender uebrig, die SD4-Datei fasst {BANDS_PER_SLOT} je Kanal; "
                             "nichts wird still abgeschnitten (Durchlassbereich enger fassen oder in REW reduzieren).")
    bands.sort(key=lambda b: b["fc_hz"])
    return bands, dropped

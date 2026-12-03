"""REW-Filterliste (GET /measurements/<id>/filters) -> PEQ-Bandliste fuer den SD4-Schreiber.

Reine Umformung, keine Filterberechnung. Nimmt nur aktive Peaking-Filter (REW-Typ "PK") und laesst
Baender weg, die ausserhalb des Durchlassbereichs des Wegs liegen (dort wirkt die Weiche ohnehin),
sowie exakte Doppelte. Alles Weggelassene wird zurueckgegeben, damit der Aufrufer es sieht.
"""

from __future__ import annotations

import math
from typing import Any

HALF_OCTAVE = 2 ** 0.5


class RewFilterError(ValueError):
    """Ungueltige REW-Filterliste oder Durchlassbereich."""


def peq_from_rew_filters(filters: list[dict[str, Any]], *, passband_hz: tuple[float, float] | None = None,
                         margin: float = HALF_OCTAVE) -> tuple[list[dict[str, float]], list[str]]:
    """Gibt (Bandliste fuer `export_sd4(peq=...)`, Liste der weggelassenen Filter mit Grund) zurueck.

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
    bands: list[dict[str, float]] = []
    dropped: list[str] = []
    seen: set[tuple[float, float, float]] = set()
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
            fc, gain, q = float(f["frequency"]), float(f["gaindB"]), float(f["q"])
        except (KeyError, TypeError, ValueError) as exc:
            raise RewFilterError(f"Filter {idx}: frequency, gaindB und q erforderlich.") from exc
        if passband_hz is not None and not passband_hz[0] / margin <= fc <= passband_hz[1] * margin:
            dropped.append(f"Filter {idx}: {fc:g} Hz ausserhalb des Durchlassbereichs {passband_hz[0]:g}-{passband_hz[1]:g} Hz")
            continue
        key = (round(fc, 1), round(gain, 2), round(q, 2))
        if key in seen:
            dropped.append(f"Filter {idx}: Doppelter ({fc:g} Hz)")
            continue
        seen.add(key)
        bands.append({"fc_hz": fc, "gain_db": gain, "q": q})
    bands.sort(key=lambda b: b["fc_hz"])
    return bands, dropped

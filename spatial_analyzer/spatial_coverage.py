"""Raeumliche Abdeckung der Messpositionen (#155, docs/SPECIFICATION.md Abschnitt 3.C).

Nur Warnung: Modenbefunde werden weder ergaenzt noch geloescht noch korrigiert.

Kriterium (vorab festgelegt, physikalisch begruendet): Ausdehnung D = groesster
Abstand zweier gemittelter Positionen; Grenzfrequenz f_D = c / (2 D). Unterhalb
von f_D ist D < lambda/2. Im diffusen Feld faellt die Korrelation des Schalldrucks
zweier Punkte mit sinc(kr) und hat ihre erste Nullstelle bei r = lambda/2; alle
Positionen sind dort untereinander positiv korreliert und bilden im Wesentlichen
ein Raumgebiet ab. Im Modenbereich deckt D < lambda/2 keine halbe Periode der
Modenform entlang irgendeiner Achse ab - eine raumweite Resonanz ist dann nicht
von einer oertlichen Feldstruktur zu trennen.

Bekannte Grenze: verteilt, aber zufaellig in Druckminima liegende Positionen sind
ohne Raumkenntnis nicht erkennbar. Nicht gefunden heisst nicht sicher nicht vorhanden.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

SPEED_OF_SOUND_M_S = 343.0

STATUS_UNTER = "UNTER_GRENZE"
STATUS_UEBER = "UEBER_GRENZE"
STATUS_NICHT_PRUEFBAR = "NICHT_PRUEFBAR"

HINWEIS = (
    "Raeumliche Abdeckung (#155): Unterhalb von f_grenze_hz ist die groesste Ausdehnung der "
    "Messpositionen kleiner als eine halbe Wellenlaenge - Befunde dort koennen oertliche "
    "Feldstruktur sein, eine raumweite Aussage ist nicht belegt (UNTER_GRENZE). Oberhalb ist "
    "Repraesentativitaet nicht ausgeschlossen, aber auch nicht belegt (UEBER_GRENZE). Positionen, "
    "die zufaellig in Druckminima liegen, sind ohne Raumkenntnis nicht erkennbar: eine nicht "
    "gemeldete Resonanz ist nicht sicher nicht vorhanden."
)


def valid_position_m(value: Any) -> bool:
    """True, wenn `value` drei endliche Zahlen (x, y, z in m) sind."""
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return False
    return all(
        isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))
        for v in value
    )


def coverage(position_ids: Sequence[str], positions: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Ausdehnung und Grenzfrequenz der Positionen `position_ids` (Kanal-Mittelung)."""
    by_id = {p.get("id"): p for p in positions}
    coords = [by_id.get(pid, {}).get("position_m") for pid in position_ids]
    n = len(position_ids)
    if n < 2 or not all(valid_position_m(c) for c in coords):
        return {
            "status": STATUS_NICHT_PRUEFBAR,
            "n_positionen": n,
            "ausdehnung_m": None,
            "f_grenze_hz": None,
            "grund": "weniger als 2 Positionen"
            if n < 2
            else "Koordinaten (position_m) fehlen fuer mindestens eine Position",
        }
    pts = [tuple(float(v) for v in c) for c in coords]  # type: ignore[union-attr]
    d = max(math.dist(a, b) for i, a in enumerate(pts) for b in pts[i + 1 :])
    f_grenze = math.inf if d <= 0 else SPEED_OF_SOUND_M_S / (2.0 * d)
    return {
        "status": "GEPRUEFT",
        "n_positionen": n,
        "ausdehnung_m": d,
        "f_grenze_hz": f_grenze if math.isfinite(f_grenze) else None,
        "grund": None if d > 0 else "alle Positionen identisch",
    }


def finding_status(freq_hz: float, cov: dict[str, Any]) -> str:
    """Kennzeichnung eines Bassbefunds gegen die Grenzfrequenz."""
    if cov["status"] == STATUS_NICHT_PRUEFBAR:
        return STATUS_NICHT_PRUEFBAR
    f_grenze = cov["f_grenze_hz"]
    if f_grenze is None or freq_hz < f_grenze:
        return STATUS_UNTER
    return STATUS_UEBER

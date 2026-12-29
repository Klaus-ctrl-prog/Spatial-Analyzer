"""Hoerbarkeit des Nachklingens je Mode nach Fazenda, Stephenson & Goldberg (2015).
Bezug: docs/SPECIFICATION.md Abschnitt 3.D.1 (Bassresonanz- & Abklinganalyse).

Quelle: B. M. Fazenda, M. Stephenson, A. Goldberg, "Perceptual thresholds for the effects of room
modes as a function of modal decay", J. Acoust. Soc. Am. 137(3), 1088-1098 (2015),
DOI 10.1121/1.4908217. Zahlen aus Abschnitt VII (Conclusion) der Autorenfassung.

NUR ZUSATZINFORMATION. Die Schwelle betrifft allein das hoerbare Nachklingen einer Mode
("modal decay" = Zeit bis -60 dB nach Ende der Anregung, entspricht `ModalComponent.t60_s`).
Eine Mode unter der Schwelle kann trotzdem eine hoerbare Pegelueberhoehung erzeugen. Diese
Einstufung aendert weder K1-K3 noch eine EQ-Entscheidung.

Schwellen:
- "musik" (Standard, praxisnah): Mittel ueber zwei Musikstuecke und 75/85 dB SPL, 10 Hoerer,
  Kopfhoerer, simulierter Quaderraum. Gemessen mit kumulativer Grenzfrequenz 63/125/250 Hz,
  alle Moden bis zur Grenze mit gleicher Abklingzeit; die 63-Hz-Schwelle gilt laut Paper bis
  63 Hz. Unter 63 Hz wird sie nach unten durch die kuenstliche Kurve begrenzt (die Musikschwelle ist
  laut Paper die tolerantere, also nie niedriger als die kuenstliche; bei 32 Hz liegt diese schon bei
  0,9 s). Unter 32 Hz und ueber 250 Hz: keine Schwelle.
- "kuenstlich" (ungunstigster Fall, Einzeltoene ohne Maskierung): 16 ausgewertete Hoerer,
  Mittelwerte aus 70/85 dB SPL (32 Hz nur 85 dB). Definiert nur von 32 bis 200 Hz.
Zwischen den Stuetzstellen wird linear ueber log(Frequenz) interpoliert (Annahme; das Paper
gibt nur die Stuetzstellen).
"""

from __future__ import annotations

import math

from spatial_analyzer.modal_fit import ModalComponent

SCHWELLEN_S = {
    "musik": ((63.0, 0.51), (125.0, 0.30), (250.0, 0.12)),
    "kuenstlich": ((32.0, 0.9), (63.0, 0.3), (100.0, 0.27), (150.0, 0.18), (200.0, 0.17)),
}

UNTER_SCHWELLE = "unter Schwelle"        # Nachklingen fuer die Mehrheit unhoerbar
UEBER_SCHWELLE = "ueber Schwelle"        # Nachklingen voraussichtlich hoerbar
UNSICHER = "unsicher"                    # Vertrauensintervall schliesst die Schwelle ein
KEINE_SCHWELLE = "keine Schwelle"        # Frequenz ausserhalb des gemessenen Bereichs
NICHT_BEWERTBAR = "nicht bewertbar"      # Mode nicht bestaetigt oder ohne T60


def schwelle_s(freq_hz: float, art: str = "musik") -> float | None:
    """Abklingschwelle in s bei `freq_hz` oder None ausserhalb des gemessenen Bereichs."""
    if not math.isfinite(freq_hz):
        return None
    pts = SCHWELLEN_S[art]
    if art == "musik" and freq_hz <= pts[0][0]:
        art_thr = _interp(SCHWELLEN_S["kuenstlich"], freq_hz)
        return None if art_thr is None else max(pts[0][1], art_thr)
    return _interp(pts, freq_hz)


def _interp(pts, freq_hz: float) -> float | None:
    """Linear ueber log(Frequenz) zwischen den Stuetzstellen, None ausserhalb."""
    if freq_hz < pts[0][0] or freq_hz > pts[-1][0]:
        return None
    for (f0, t0), (f1, t1) in zip(pts, pts[1:]):
        if f0 <= freq_hz <= f1:
            w = math.log(freq_hz / f0) / math.log(f1 / f0)
            return t0 + w * (t1 - t0)
    return None


def einstufen(mode: ModalComponent, art: str = "musik") -> tuple[str, float | None]:
    """(Einstufung, Schwelle in s). Mit Vertrauensintervall: nur eindeutig, wenn es die Schwelle
    nicht einschliesst (fail-closed: sonst UNSICHER)."""
    if not mode.ok or not mode.t60_s:
        return NICHT_BEWERTBAR, None
    thr = schwelle_s(mode.freq_hz, art)
    if thr is None:
        return KEINE_SCHWELLE, None
    lo, hi = mode.t60_ci_s if mode.t60_ci_s else (mode.t60_s, mode.t60_s)
    if hi < thr:
        return UNTER_SCHWELLE, thr
    if lo > thr:
        return UEBER_SCHWELLE, thr
    return UNSICHER, thr

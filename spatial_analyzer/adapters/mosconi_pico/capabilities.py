"""Belegte Geraetegrenzen Mosconi Pico 8/10 (Quelle: AGENTS.md 4.3, docs/SMART453_BASS_SPEC.md).

Nur Grenzen, die in den Projektdokumenten belegt sind. Nicht belegte
Eigenschaften (Kanalzahl, PEQ-Typen ausser PEQ, Frequenz-/Gain-/Q-Bereiche,
max. Delay) werden bewusst NICHT vorausgesetzt oder geprueft.

Verhaeltnis zum SD4-Schreiber (`sd4.py`), Entscheidung 03.12.2026: Diese Werte sind die
PROJEKTGRENZEN der Abbildungs-/Validierungsschicht (`map_channels`/`validate_channel`), nicht die
Dateikapazitaet. Der SD4-Schreiber nutzt bewusst die per GUI belegte Kapazitaet der Datei
(10 PEQ-Baender je Ausgang, Weichen 6-24 dB in vier Charakteristiken, Delay-Schritt 1/192 ms).
Die Abweichung ist gewollt: Ein automatisch erzeugter Vorschlag bleibt konservativ bei 6 PEQs und
12/24-dB-LR, der Schreiber kann trotzdem eine von Hand geplante oder aus REW uebernommene Liste
mit bis zu 10 Baendern schreiben. Ob das Geraet selbst 0,02 ms oder 1/192 ms Delay-Raster hat, ist
nicht hardwaregeprueft.
"""

from __future__ import annotations

DELAY_GRID_MS = 0.02  # Hardware-Granularitaet laut Spezifikation (nicht 0,01 ms); SD4-Datei speichert 1/192 ms
CROSSOVER_SLOPES = ("12dB-LR", "24dB-LR")  # Projektgrenze; SD4-Schreiber: 0/6/12/18/24 dB, 4 Charakteristiken
MAX_PEQ_PER_CHANNEL = 6  # Projektgrenze der Abbildung; SD4-Datei/GUI: 10 Baender je Ausgang (sd4.BANDS_PER_SLOT)
PHASE_OPTIONS_DEG = (0, 180)
TWEETER_MIN_HPF_HZ = 2500.0
CHANNEL_ROLES = ("tweeter", "midrange", "woofer", "subwoofer")

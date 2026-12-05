"""Liest die per GUI-Test belegten Parameter einer Mosconi-PICO-`.SD4`-Datei als Klartext.

Nur lesend. Adressen und Kodierung wie im Schreiber `sd4.py` (Tests T00-T49, GUI V3.51):
Delay, Level, Phase, Hoch-/Tiefpass und PEQ (10 Baender) fuer Ausgang 1-10.
Nicht entschluesselt (wird in der Ausgabe genannt): Q-Faktor-Modus, Steilheit von
Highpass-/Allpass-Baendern, Input-Delay, Mixer, Eingaenge, Presets P2-P4.

Wird die SD4-Entschluesselung erweitert (Gladen Mosconi/SD4_MAPPING.md), neue belegte
Felder HIER ergaenzen und NOT_DECODED kuerzen. Die Session speichert die Dateien im Ordner
`Geraete`, sie lassen sich danach mit dem erweiterten Leser erneut auswerten.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from spatial_analyzer.adapters.mosconi_pico.sd4 import (
    BAND_STRIDE,
    BANDS_PER_SLOT,
    DELAY_BASE,
    DELAY_STEPS_PER_MS,
    FILTER_BASE,
    FILTER_STRIDE,
    LEVEL_BASE,
    PARAM_OFFSET,
    PHASE_BASE,
    PROVEN_CHANNEL_SLOT,
    RECORDS_START,
    SLOT_STRIDE,
    read_sd4,
)

_CHAR = ("Linkwitz", "Bessel", "Butterworth", "Tschebyscheff")
_BAND_TYPES = {127: "Flat", 128: "Highpass", 132: "HighShelf", 133: "LowShelf", 134: "EQ", 136: "Allpass"}
NOT_DECODED = "Nicht entschluesselt: Q-Faktor-Modus, Steilheit Highpass-/Allpass-Band, Input-Delay, Mixer, Eingaenge."


def _byte(v: list[str], a: int) -> int | None:
    return int(v[a]) if v[a] != "" else None


def _u16(v: list[str], a: int) -> int | None:
    hi, lo = _byte(v, a), _byte(v, a + 1)
    return None if hi is None or lo is None else hi * 256 + lo


def _s16(v: list[str], a: int) -> int | None:
    raw = _u16(v, a)
    return None if raw is None else (raw - 0x10000 if raw & 0x8000 else raw)


def _filter(t: int | None, hz: int | None) -> str:
    if t is None or not 0x80 <= t <= 0xBF:
        return f"unbekannt (Typ {t})"
    slope = ((t >> 2) & 7) * 6
    if slope == 0:
        return "aus"
    return f"{_CHAR[t & 3]} {slope} dB/Okt. {hz} Hz"


def channel_lines(lines: list[str]) -> list[str]:
    out: list[str] = []
    for ch, slot in sorted(PROVEN_CHANNEL_SLOT.items()):
        delay = _u16(lines, DELAY_BASE + 2 * slot)
        level = _byte(lines, LEVEL_BASE + slot)
        phase_byte = _byte(lines, PHASE_BASE + slot // 8)
        phase = None if phase_byte is None else (180 if (phase_byte >> (slot % 8)) & 1 else 0)
        base = FILTER_BASE + FILTER_STRIDE * slot
        hp = _filter(_byte(lines, base), _u16(lines, base + 1))
        lp = _filter(_byte(lines, base + 5), _u16(lines, base + 6))
        d = "?" if delay is None else f"{delay / DELAY_STEPS_PER_MS:.3f} ms"
        if level is None:
            lv = "?"
        elif level == 255:
            lv = "Byte 255 (Bedeutung nicht belegt, vermutlich stumm)"
        else:
            lv = f"{(24 - level) * 0.5:+.1f} dB"
        ph = "?" if phase is None else f"{phase} Grad"
        out.append(f"Mosconi CH{ch}: Delay {d}, Level {lv}, Phase {ph}, HP {hp}, TP {lp}")
        bands = []
        for b in range(BANDS_PER_SLOT):
            a = RECORDS_START + SLOT_STRIDE * slot + BAND_STRIDE * b + PARAM_OFFSET
            marker = _byte(lines, a)
            typ = _BAND_TYPES.get(marker, f"?{marker}") if marker is not None else "?"
            if typ == "Flat":
                continue
            f, q, g = _u16(lines, a + 3), _u16(lines, a + 5), _s16(lines, a + 7)
            if typ == "EQ" and g == 0:
                continue  # 0 dB = ohne Wirkung
            if f is None or q is None or g is None:
                bands.append(f"B{b + 1} {typ} (unvollstaendig)")
            else:
                bands.append(f"B{b + 1} {typ} {f} Hz {g / 1024:+.1f} dB Q {q / 1024:.2f}")
        out.append(f"Mosconi CH{ch} PEQ: " + ("; ".join(bands) if bands else "alle Baender Flat"))
    return out


def settings_lines(path: str | Path) -> list[str]:
    """Klartext-Zeilen fuer die REW-Notes (wirft Sd4Error bei ungueltiger Datei)."""
    p = Path(path)
    lines = read_sd4(p)
    sha = hashlib.sha256(p.read_bytes()).hexdigest()[:12]
    return [f"Mosconi-Datei: {p.name} (sha256 {sha})", *channel_lines(lines), NOT_DECODED]

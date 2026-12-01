"""Vorab-Check-Auswertung vor Block 1/2 (raum_akustik.md 16.3, Rev. 14-17).

Nur lesend: holt die Vorab-Check-Messungen per Namensmuster ueber die
REW-API (GET) und rechnet die in 16.3 festgelegten Kriterien. Die
Entscheidung trifft der Nutzer; das Skript schlaegt nur vor. Zugriff auf REW
nur per GET (docs/SPECIFICATION.md Abschnitt 2, wie guided_session).

Namensschema (Startanleitung 5a):
- a) Phasenkorrektur:  VC_PK_EIN_1..3, VC_PK_AUS_1..3            (P01, 180 Grad)
- b) Stufe 1 (P01):    VC_S1_HP<80|90>_LP<60|80|BYP>_<090|135|180>
- b) Stufe 2:          VC_S2_HP.._LP.._<phase>_<P01|P04>
- Kontrollcheck vor Block 3 (P01): KC_HP.._LP.._<phase>

Festlegungen aus 16.3: Std im Band 60-140 Hz auf logarithmischem Gitter mit
1/6-Oktav-Glaettung; ueber P01/P04 Mittelwert; Nebenbedingung Max-Min nicht
schlechter als +1,5 dB gegenueber dem Bestwert; Gleichstand +-0,3 dB -> hoeherer
KEF-HP. Phasenkorrektur EIN, wenn der mittlere Pegel 100-140 Hz um > 2,0 dB und
> 2x Wiederholstreuung ueber AUS liegt.

Annahmen, wo 16.3 offen ist (werden mit ausgegeben):
- Gitter 48 Punkte je Oktave; Glaettung = Leistungsmittel ueber +-1/12 Oktave.
- "Mittlerer Pegel" = arithmetisches Mittel der geglaetteten dB-Werte im Band.
- Wiederholstreuung = groesste Spanne (max-min) der Bandmittel innerhalb
  eines Zustands (EIN bzw. AUS), der groessere der beiden Werte.
- Max-Min ueber P01/P04 = Mittel der beiden Werte (Punkt 45b, Interpretation).
- "Top-3 aus Stufe 1" beruecksichtigt alle Stufe-1-Messungen (auch die beiden
  Phasenvarianten).
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from typing import Any, Callable, Sequence

import numpy as np

STD_BAND_HZ = (60.0, 140.0)
PK_BAND_HZ = (100.0, 140.0)
POINTS_PER_OCTAVE = 48
SMOOTH_HALF_OCT = 1.0 / 12.0
PK_MIN_DIFF_DB = 2.0
MAXMIN_TOLERANCE_DB = 1.5
TIE_DB = 0.3

ASSUMPTIONS: tuple[str, ...] = (
    "Gitter 48 Punkte/Oktave; 1/6-Oktav-Glaettung als Leistungsmittel ueber +-1/12 Oktave.",
    "Mittlerer Pegel = arithmetisches Mittel der geglaetteten dB-Werte im Band.",
    "Wiederholstreuung = groesste Spanne der Bandmittel innerhalb EIN bzw. AUS.",
    "Max-Min ueber P01/P04 = Mittel beider Werte (Punkt 45b, Interpretation).",
    "Top-3 aus Stufe 1 inklusive der beiden Phasenvarianten.",
    "Max-Min-Bestwert = kleinstes Max-Min aller Stufe-2-Kandidaten (nicht das des Std-Besten).",
    "Gleichstand +-0,3 dB bezogen auf die beste ZULAESSIGE Std (nach der Max-Min-Nebenbedingung).",
)

_COMBO = r"HP(?P<hp>\d+)_LP(?P<lp>\d+|BYP)_(?P<phase>\d{2,3})"
RE_PK = re.compile(r"^VC_PK_(?P<state>EIN|AUS)_(?P<rep>\d+)$", re.IGNORECASE)
RE_S1 = re.compile(rf"^VC_S1_{_COMBO}$", re.IGNORECASE)
RE_S2 = re.compile(rf"^VC_S2_{_COMBO}_(?P<pos>P01|P04)$", re.IGNORECASE)
RE_KC = re.compile(rf"^KC_{_COMBO}$", re.IGNORECASE)


class VorabCheckError(ValueError):
    """Eingabe erlaubt keine Auswertung."""


@dataclass(frozen=True)
class Combo:
    hp: int
    lp: str
    phase: int

    @property
    def label(self) -> str:
        return f"KEF HP {self.hp} / Saxx LP {self.lp} / {self.phase} Grad"


def _combo(match: re.Match[str]) -> Combo:
    return Combo(int(match["hp"]), match["lp"].upper(), int(match["phase"]))


def smoothed_band(freq_hz: Sequence[float], spl_db: Sequence[float], band: tuple[float, float]) -> np.ndarray:
    """1/6-Oktav-geglaetteter Pegel (dB) auf einem log. Gitter im Band."""
    f = np.asarray(freq_hz, dtype=np.float64)
    spl = np.asarray(spl_db, dtype=np.float64)
    if f.shape != spl.shape or f.size < 2:
        raise VorabCheckError("Frequenz und Pegel passen nicht zusammen")
    ok = np.isfinite(f) & np.isfinite(spl) & (f > 0)
    f, spl = f[ok], spl[ok]
    if f.size < 2:
        raise VorabCheckError("zu wenige gueltige Messpunkte")
    order = np.argsort(f)
    f, spl = f[order], spl[order]
    lo, hi = band
    if f[0] > lo * 2 ** -SMOOTH_HALF_OCT or f[-1] < hi * 2 ** SMOOTH_HALF_OCT:
        raise VorabCheckError(f"Messung deckt {lo:g}-{hi:g} Hz samt Glaettungsrand nicht ab")
    n = int(round(np.log2(hi / lo) * POINTS_PER_OCTAVE)) + 1
    grid = np.geomspace(lo, hi, n)
    power = 10 ** (spl / 10)
    out = np.empty(n)
    for i, fc in enumerate(grid):
        sel = (f >= fc * 2 ** -SMOOTH_HALF_OCT) & (f <= fc * 2 ** SMOOTH_HALF_OCT)
        if not sel.any():
            raise VorabCheckError(f"keine Messpunkte um {fc:.1f} Hz")
        out[i] = 10 * np.log10(np.mean(power[sel]))
    return out


def band_std(freq_hz, spl_db) -> tuple[float, float]:
    """(Std, Max-Min) im Band 60-140 Hz, je in dB."""
    curve = smoothed_band(freq_hz, spl_db, STD_BAND_HZ)
    return float(np.std(curve)), float(np.max(curve) - np.min(curve))


def band_mean(freq_hz, spl_db, band=PK_BAND_HZ) -> float:
    return float(np.mean(smoothed_band(freq_hz, spl_db, band)))


@dataclass
class PkResult:
    mean_ein: float
    mean_aus: float
    spread_db: float
    choose_ein: bool
    text: str


def evaluate_phase_correction(ein: list[float], aus: list[float]) -> PkResult:
    """16.3 a): Bandmittel 100-140 Hz der Wiederholungen je Zustand."""
    if len(ein) < 2 or len(aus) < 2:
        raise VorabCheckError("Phasenkorrektur: je Zustand mindestens 2 Wiederholungen noetig (Plan: 3)")
    mean_ein, mean_aus = float(np.mean(ein)), float(np.mean(aus))
    spread = max(max(ein) - min(ein), max(aus) - min(aus))
    diff = mean_ein - mean_aus
    choose = diff > PK_MIN_DIFF_DB and diff > 2 * spread
    text = (
        f"EIN {mean_ein:.2f} dB, AUS {mean_aus:.2f} dB, Differenz {diff:+.2f} dB, "
        f"Wiederholstreuung {spread:.2f} dB -> Vorschlag: Phasenkorrektur {'EIN' if choose else 'AUS'}"
    )
    return PkResult(mean_ein, mean_aus, spread, choose, text)


@dataclass
class Candidate:
    combo: Combo
    std_db: float
    maxmin_db: float
    detail: str = ""


def rank_stage1(results: dict[Combo, tuple[float, float]]) -> list[Candidate]:
    """Stufe 1: nach Std an P01 sortiert (kleinste zuerst)."""
    cands = [Candidate(c, s, m) for c, (s, m) in results.items()]
    return sorted(cands, key=lambda c: (c.std_db, -c.combo.hp))


def choose_stage2(p01: dict[Combo, tuple[float, float]], p04: dict[Combo, tuple[float, float]]) -> tuple[list[Candidate], Candidate | None, str]:
    """Stufe 2: Mittel ueber P01/P04, Nebenbedingung Max-Min, Gleichstand -> hoeherer HP."""
    both = sorted(set(p01) & set(p04), key=lambda c: (c.hp, c.lp, c.phase))
    single = sorted(set(p01) ^ set(p04), key=lambda c: (c.hp, c.lp, c.phase))
    if not both:
        raise VorabCheckError("Stufe 2: noch keine Kombination an P01 UND P04 gemessen")
    cands = []
    for c in both:
        std = (p01[c][0] + p04[c][0]) / 2
        mm = (p01[c][1] + p04[c][1]) / 2
        cands.append(Candidate(c, std, mm, f"Std P01 {p01[c][0]:.2f} / P04 {p04[c][0]:.2f}"))
    best_mm = min(c.maxmin_db for c in cands)
    allowed = [c for c in cands if c.maxmin_db <= best_mm + MAXMIN_TOLERANCE_DB + 1e-9]
    best_std = min(c.std_db for c in allowed)
    tied = [c for c in allowed if c.std_db <= best_std + TIE_DB + 1e-9]
    winner = sorted(tied, key=lambda c: (-c.combo.hp, c.std_db))[0]
    note = (
        f"Nebenbedingung: Max-Min <= {best_mm + MAXMIN_TOLERANCE_DB:.2f} dB "
        f"({len(allowed)} von {len(cands)} zulaessig); Gleichstand +-{TIE_DB} dB: {len(tied)} Kandidat(en)"
    )
    if single:
        note += "; nur an einer Position gemessen (nicht gewertet): " + "; ".join(c.label for c in single)
    return sorted(cands, key=lambda c: c.std_db), winner, note


def parsed_key(title: str) -> tuple | None:
    """Normalisierter Schluessel (gleiche Messung trotz 090/90, EIN_01/EIN_1)."""
    if m := RE_PK.match(title):
        return ("PK", m["state"].upper(), int(m["rep"]))
    if m := RE_S1.match(title):
        return ("S1", _combo(m))
    if m := RE_S2.match(title):
        return ("S2", _combo(m), m["pos"].upper())
    if m := RE_KC.match(title):
        return ("KC", _combo(m))
    return None


def _fetch(client: Any, print_fn: Callable[[str], None]) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Titel -> (freq, spl) aller Messungen, deren Titel zum Namensschema passt."""
    data: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    seen: dict[tuple, str] = {}
    for meta in client.list_measurements():
        title = (meta.title or "").strip()
        key = parsed_key(title)
        if key is None:
            if re.match(r"^(VC|KC)[\W_]", title, re.IGNORECASE):
                print_fn(f"WARNUNG: {title!r} passt nicht zum Namensschema und wird ignoriert - umbenennen")
            continue
        if key in seen:
            raise VorabCheckError(
                f"Messung doppelt in REW: {seen[key]!r} und {title!r} - eine davon umbenennen oder loeschen"
            )
        seen[key] = title
        fr = client.get_frequency_response(meta.uuid)
        data[title] = (np.asarray(fr["freq_hz"], float), np.asarray(fr["spl_db"], float))
    print_fn(f"{len(data)} Vorab-Check-Messungen gefunden.")
    return data


def evaluate(data: dict[str, tuple[np.ndarray, np.ndarray]], print_fn: Callable[[str], None] = print) -> dict[str, Any]:
    """Wertet alle vorhandenen Teile aus und gibt Text aus. Rueckgabe fuer Tests."""
    result: dict[str, Any] = {}
    pk: dict[str, list[float]] = {"EIN": [], "AUS": []}
    s1: dict[Combo, tuple[float, float]] = {}
    s2: dict[str, dict[Combo, tuple[float, float]]] = {"P01": {}, "P04": {}}
    kc: dict[Combo, tuple[float, float]] = {}
    for title, (f, spl) in sorted(data.items()):
        if m := RE_PK.match(title):
            pk[m["state"].upper()].append(band_mean(f, spl))
        elif m := RE_S1.match(title):
            s1[_combo(m)] = band_std(f, spl)
        elif m := RE_S2.match(title):
            s2[m["pos"].upper()][_combo(m)] = band_std(f, spl)
        elif m := RE_KC.match(title):
            kc[_combo(m)] = band_std(f, spl)

    print_fn("== a) Phasenkorrektur (100-140 Hz) ==")
    if pk["EIN"] or pk["AUS"]:
        try:
            res = evaluate_phase_correction(pk["EIN"], pk["AUS"])
            result["pk"] = res
            print_fn(res.text)
        except VorabCheckError as exc:
            print_fn(f"unvollstaendig: {exc} (EIN {len(pk['EIN'])}, AUS {len(pk['AUS'])})")
    else:
        print_fn("keine VC_PK_*-Messungen")

    print_fn("== b) Stufe 1 an P01 (Std 60-140 Hz, kleinste zuerst) ==")
    if s1:
        ranked = rank_stage1(s1)
        result["s1"] = ranked
        for c in ranked:
            print_fn(f"  {c.combo.label:40s} Std {c.std_db:5.2f} dB  Max-Min {c.maxmin_db:5.2f} dB")
        at135 = [c for c in ranked if c.combo.phase == 135]
        if at135:
            print_fn(f"Bester bei 135 Grad (danach 90/180 Grad messen): {at135[0].combo.label}")
        print_fn("Top-3 fuer Stufe 2: " + "; ".join(c.combo.label for c in ranked[:3]))
    else:
        print_fn("keine VC_S1_*-Messungen")

    print_fn("== b) Stufe 2, Mittel P01/P04 ==")
    if s2["P01"] or s2["P04"]:
        try:
            cands, winner, note = choose_stage2(s2["P01"], s2["P04"])
            result["s2"] = (cands, winner)
            for c in cands:
                print_fn(f"  {c.combo.label:40s} Std {c.std_db:5.2f} dB  Max-Min {c.maxmin_db:5.2f} dB  ({c.detail})")
            print_fn(note)
            print_fn(f"VORSCHLAG fuer Block 2 und 3: {winner.combo.label}")
        except VorabCheckError as exc:
            print_fn(f"unvollstaendig: {exc}")
        repeat = [(c, s2["P01"][c][0] - s1[c][0]) for c in sorted(s2["P01"], key=lambda c: (c.hp, c.lp, c.phase)) if c in s1]
        if repeat:
            print_fn("Wiederholstreuung P01 (Std Stufe 2 minus Stufe 1): " + "; ".join(
                f"{c.label}: {d:+.2f} dB" for c, d in repeat))
            result["repeat_p01"] = repeat
    else:
        print_fn("keine VC_S2_*-Messungen")

    if kc:
        print_fn("== Kontrollcheck vor Block 3 (nur Notiz, aendert Block 3 nicht) ==")
        ranked_kc = rank_stage1(kc)
        result["kc"] = ranked_kc
        for c in ranked_kc:
            print_fn(f"  {c.combo.label:40s} Std {c.std_db:5.2f} dB")
        print_fn(f"Optimum fuer _port_offen an P01: {ranked_kc[0].combo.label}")

    print_fn("Annahmen (16.3 laesst offen):")
    for a in ASSUMPTIONS:
        print_fn(f"  - {a}")
    print_fn("Entscheidung trifft der Nutzer; Ergebnis ins REW-Notes-Feld/Protokoll uebernehmen.")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="spatial_analyzer.vorab_check",
        description="Vorab-Check 16.3 auswerten (nur GET an REW, schlaegt vor, entscheidet nicht)",
    )
    from spatial_analyzer.rew_client import DEFAULT_BASE_URL, ReadOnlyRewClient, RewApiError

    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="REW-API-Basis-URL")
    args = parser.parse_args(argv)
    try:
        data = _fetch(ReadOnlyRewClient(base_url=args.base_url), print)
        if not data:
            print("Keine Messungen nach dem Namensschema (VC_PK_*, VC_S1_*, VC_S2_*, KC_*) gefunden.")
            return 2
        evaluate(data)
    except (RewApiError, VorabCheckError) as exc:
        print(f"Auswertung nicht moeglich: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

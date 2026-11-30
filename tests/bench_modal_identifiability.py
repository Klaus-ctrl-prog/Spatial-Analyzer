"""Benchmark Paket D: Identifizierbarkeit naher Bassmoden und noetige Positionszahl.

Forschungsfragen Spatial 2 (Trennbarkeit naher Moden bei Rauschen, begrenzter Messdauer,
abgeschnittener IR) und Spatial 4 (wie viele Messpositionen) vom 30.11.2026.

Kein pytest-Test (Laufzeit ~ Minuten), sondern reproduzierbarer Benchmark:
    python -m tests.bench_modal_identifiability [--quick]

Wahrheit: tests/synthetic_rooms.py. Modenformen eines Rechteckraums 5,0 x 4,0 m
(Mode 1 ~ cos(pi x/Lx), Mode 2 ~ cos(pi y/Ly), Mode 3 ~ cos(2 pi x/Lx)), Mikrofonpositionen
zufaellig gleichverteilt im Raum (deterministisch per seed). Bewertung je Lauf:
- KORREKT: jede wahre Mode als "OK" bestaetigt, Frequenz innerhalb Toleranz, T60-Fehler <= 15 %
- FALSCH:  mindestens eine "OK"-Mode ohne passende Wahrheit oder mit T60-Fehler > 15 %
           (gefaehrlich: falsche Bestaetigung)
- VERWORFEN: sonst (fail-closed: nicht alle Moden bestaetigt, aber nichts Falsches)
"""

from __future__ import annotations

import argparse
import itertools
import math
import sys
from collections import defaultdict
from multiprocessing import Pool

import numpy as np

import spatial_analyzer.modal_fit as mf
from spatial_analyzer.modal_fit import fit_modes
from tests.synthetic_rooms import FS, Mode, modal_ir

LX, LY = 5.0, 4.0
F1 = 60.0
T60_RATIO_2 = 0.7  # zweite Mode klingt kuerzer ab (unterscheidbare Wahrheit)
T60_TOL = 0.15
PRE_DELAY_S = 0.1
DIRECT_AMPLITUDE = 2.0  # Direktschall-Impuls wie in echten IRs (setzt argmax = Laufzeit)
_ORIG_PREPARE = mf._prepare


def _prepare_osr(osr: float):
    """Variante von modal_fit._prepare mit Dezimierung auf osr * half_bw statt 8 * half_bw."""
    def prepare(impulse_responses, sample_interval_s, center_hz, half_bandwidth_hz, start_offset_s,
                duration_s, max_order):
        return _prepare_impl(impulse_responses, sample_interval_s, center_hz, half_bandwidth_hz,
                             start_offset_s, duration_s, max_order, osr)
    return prepare


def _prepare_impl(impulse_responses, sample_interval_s, center_hz, half_bandwidth_hz, start_offset_s,
                  duration_s, max_order, osr):
    fs = 1.0 / sample_interval_s
    segments, starts, dt = [], [], None
    for ir in impulse_responses:
        ir = np.asarray(ir, dtype=np.float64)
        y, dt = mf._demodulate(ir, fs, center_hz, half_bandwidth_hz, osr * half_bandwidth_hz)
        segments.append(y)
        starts.append(int(round((np.argmax(np.abs(ir)) * sample_interval_s + start_offset_s) / dt)))
    n = min(int(round(duration_s / dt)), min(y.size - s for y, s in zip(segments, starts)))
    if n < 8 * max_order:
        raise ValueError("Abschnitt zu kurz fuer den Modalfit")
    return [y[s:s + n] for y, s in zip(segments, starts)], dt, n


def _shapes(x: float, y: float) -> list[float]:
    return [math.cos(math.pi * x / LX), math.cos(math.pi * y / LY), math.cos(2 * math.pi * x / LX)]


def run_case(case: dict) -> dict:
    rng = np.random.default_rng(case["seed"])
    k, p, df = case["k"], case["p"], case["df"]
    truth = [Mode(F1 + i * df, case["t60"] * (T60_RATIO_2 ** i)) for i in range(k)]
    noise = 10.0 ** (-case["snr_db"] / 20.0)
    irs = []
    for j in range(p):
        x, y = rng.uniform(0, LX), rng.uniform(0, LY)
        sh = _shapes(x, y)
        modes = [Mode(m.freq_hz, m.t60_s, sh[i], 0.0) for i, m in enumerate(truth)]
        ir = modal_ir(modes, duration_s=PRE_DELAY_S + case["t_obs"] + 0.06,
                      pre_delay_s=PRE_DELAY_S, noise_rms=noise, seed=case["seed"] * 100 + j)
        ir[int(round(PRE_DELAY_S * FS))] += DIRECT_AMPLITUDE
        irs.append(ir)
    center = F1 + (k - 1) * df / 2.0
    mf._prepare = _prepare_osr(case["osr"]) if case.get("osr", 8) != 8 else _ORIG_PREPARE
    try:
        res = fit_modes(irs, 1.0 / FS, center, half_bandwidth_hz=case.get("hb", 6.0))
    except ValueError:
        return {**case, "outcome": "VERWORFEN", "n_ok": 0, "max_t60_err": None}
    finally:
        mf._prepare = _ORIG_PREPARE
    tol = min(0.6, df / 3.0) if k > 1 else 0.6
    ok = list(res.modes)
    false = any(
        not any(abs(c.freq_hz - m.freq_hz) <= tol and abs(c.t60_s - m.t60_s) <= T60_TOL * m.t60_s
                for m in truth)
        for c in ok
    )
    all_found = all(
        any(abs(c.freq_hz - m.freq_hz) <= tol and abs(c.t60_s - m.t60_s) <= T60_TOL * m.t60_s for c in ok)
        for m in truth
    )
    outcome = "FALSCH" if false else ("KORREKT" if all_found else "VERWORFEN")
    errs = [min(abs(c.t60_s - m.t60_s) / m.t60_s for m in truth) for c in ok]
    return {**case, "outcome": outcome, "n_ok": len(ok), "max_t60_err": max(errs) if errs else None}


def grid_a(trials: int) -> list[dict]:
    """Spatial 2: P=7, K=2; Abstand x T60 x SNR x Beobachtungsdauer."""
    out = []
    for df, t60, snr, t_obs, s in itertools.product(
        (0.5, 1.0, 2.0, 3.0, 5.0), (0.3, 0.6, 1.0), (30, 45, 60), (0.25, 0.5, 1.2), range(trials)
    ):
        out.append(dict(exp="A", k=2, p=7, df=df, t60=t60, snr_db=snr, t_obs=t_obs, seed=0))
    return out


def grid_a_variants(trials: int) -> list[dict]:
    """Varianten: breiteres Band (hb=12) fuer kurze T60; hoehere Rate (osr=32) fuer kurze Abschnitte."""
    out = []
    for df, t60, snr, s in itertools.product((0.5, 1.0, 2.0, 3.0, 5.0), (0.3, 0.6), (30, 45, 60), range(trials)):
        out.append(dict(exp="A_hb12", k=2, p=7, df=df, t60=t60, snr_db=snr, t_obs=1.2, hb=12.0, seed=0))
    for df, t60, snr, t_obs, s in itertools.product(
        (0.5, 1.0, 2.0, 3.0, 5.0), (0.3, 0.6, 1.0), (30, 45, 60), (0.25, 0.5), range(trials)
    ):
        out.append(dict(exp="A_osr32", k=2, p=7, df=df, t60=t60, snr_db=snr, t_obs=t_obs, osr=32, seed=0))
    return out


def grid_b(trials: int) -> list[dict]:
    """Spatial 4: Positionszahl x Modenzahl im Band (Abstand 2 Hz, T60 0,6 s, 45 dB, 1,2 s)."""
    out = []
    for p, k, s in itertools.product((3, 4, 5, 6, 7, 9), (1, 2, 3), range(trials)):
        out.append(dict(exp="B", k=k, p=p, df=2.0, t60=0.6, snr_db=45, t_obs=1.2, seed=0))
    return out


def _table(rows, keys):
    agg = defaultdict(lambda: defaultdict(int))
    for r in rows:
        agg[tuple(r[k] for k in keys)][r["outcome"]] += 1
    lines = [" | ".join(keys) + " | n | KORREKT | VERWORFEN | FALSCH"]
    for key in sorted(agg):
        c = agg[key]
        n = sum(c.values())
        lines.append(" | ".join(str(v) for v in key)
                     + f" | {n} | {c['KORREKT'] / n:.0%} | {c['VERWORFEN'] / n:.0%} | {c['FALSCH'] / n:.0%}")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--csv")
    a = ap.parse_args(argv)
    ta, tb = (2, 5) if a.quick else (6, 20)
    cases = grid_a(ta) + grid_a_variants(ta) + grid_b(tb)
    for i, c in enumerate(cases):
        c["seed"] = 1000 + i  # deterministisch, unabhaengig von PYTHONHASHSEED
    with Pool() as pool:
        rows = pool.map(run_case, cases, chunksize=4)
    if a.csv:
        import csv
        with open(a.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=sorted({k for r in rows for k in r}), restval="")
            w.writeheader()
            w.writerows(rows)
    by = defaultdict(list)
    for r in rows:
        by[r["exp"]].append(r)
    print("\n### A (P=7, Band +-6 Hz) nach t_obs\n" + _table(by["A"], ("t_obs",)))
    a_full = [r for r in by["A"] if r["t_obs"] == 1.2]
    for keys in (("df", "t60"), ("t60", "snr_db")):
        print(f"\n### A (t_obs 1,2 s) nach {keys}\n" + _table(a_full, keys))
    print("\n### A_hb12 (Band +-12 Hz) nach (t60, snr_db)\n" + _table(by["A_hb12"], ("t60", "snr_db")))
    print("\n### A_osr32 (Dezimierung 32*hb) nach (t_obs, t60)\n" + _table(by["A_osr32"], ("t_obs", "t60")))
    print("\n### B nach (k, p)\n" + _table(by["B"], ("k", "p")))
    print("\n### C Wohnzimmer 5,72 x 3,72 x 2,40 m, 7 Positionen")
    with Pool() as pool:
        out = pool.map(_room_case, [(b, z, s) for b in ROOM_BANDS for z in ("sofa", "raum")
                                    for s in range(tb // 4 * 3)])
    agg = defaultdict(lambda: [0, 0, 0, 0])
    for band, zone, nt, fd, fa in out:
        a = agg[(band, zone)]
        a[0] += 1
        a[1] += nt
        a[2] += fd
        a[3] += fa
    for (band, zone), (n, nt, fd, fa) in agg.items():
        print(f"{band} Hz | {zone} | Laeufe {n} | wahre Moden {nt} | gefunden {fd / nt:.0%} | Fehlbestaetigungen {fa}")
    return 0


# --- Experiment C: reale Raumgeometrie (raum_akustik.md Abschnitt 1), Sofa-Zone vs. ganzer Raum ---
ROOM = (3.72, 5.72, 2.40)  # Breite x, Laenge y, Hoehe z
ROOM_SRC = (0.3, 0.54, 0.3)  # Sub nahe Ecke, Treiber 0,54 m vor der Wand (Annahme)
ROOM_BANDS = ((28.0, 34.0), (44.0, 50.0), (54.0, 64.0), (88.0, 95.0))
ROOM_T60, ROOM_SNR = 0.5, 45


def _room_modes(fmax: float = 100.0):
    out = []
    for n in itertools.product(range(4), range(5), range(3)):
        if n != (0, 0, 0):
            f = 343.0 / 2 * math.sqrt(sum((ni / li) ** 2 for ni, li in zip(n, ROOM)))
            if f <= fmax:
                out.append((f, n))
    return sorted(out)


def _psi(n, p) -> float:
    return math.prod(math.cos(ni * math.pi * pi / li) for ni, pi, li in zip(n, p, ROOM))


def _room_case(case):
    (lo, hi), zone, seed = case
    rng = np.random.default_rng(5000 + seed)
    truth = [(f, n) for f, n in _room_modes() if lo <= f <= hi]
    irs = []
    for j in range(7):
        if zone == "sofa":  # Annahme Sofa-Zone, bis Koordinaten aus 16.7 vorliegen
            p = (rng.uniform(0.8, 2.9), rng.uniform(4.6, 5.42), rng.uniform(0.95, 1.2))
        else:
            p = (rng.uniform(0.3, 3.4), rng.uniform(0.3, 5.4), rng.uniform(0.95, 1.2))
        ms = [Mode(f, ROOM_T60, _psi(n, ROOM_SRC) * _psi(n, p)) for f, n in truth]
        ir = modal_ir(ms, duration_s=1.4, noise_rms=10 ** (-ROOM_SNR / 20), seed=seed * 10 + j)
        ir[int(round(PRE_DELAY_S * FS))] += DIRECT_AMPLITUDE
        irs.append(ir)
    fc, hb = (lo + hi) / 2, max(6.0, (hi - lo) / 2 + 2)
    res = fit_modes(irs, 1.0 / FS, fc, half_bandwidth_hz=hb)
    tr = [f for f, _ in truth if abs(f - fc) <= 0.8 * hb]

    def match(c, f):
        return abs(c.freq_hz - f) < 0.4 and abs(c.t60_s - ROOM_T60) < T60_TOL * ROOM_T60

    found = sum(any(match(c, f) for c in res.modes) for f in tr)
    false = sum(not any(match(c, f) for f in tr) for c in res.modes)
    return (lo, hi), zone, len(tr), found, false


if __name__ == "__main__":
    sys.exit(main())

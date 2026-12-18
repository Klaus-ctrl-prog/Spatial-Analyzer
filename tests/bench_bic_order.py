"""Benchmark Paket D: Ist die BIC-Ordnungswahl in `modal_fit` durch korrelierte Residuen verzerrt?

Anlass: #56, Punkt 5 (08.12.2026). `_demodulate` filtert (Butterworth 6. Ordnung, Grenze 1,5*hb)
und dezimiert auf 8*hb. Das genutzte komplexe Band belegt nur ~40 % der Abtastrate; die Residuen
sind zeitlich korreliert. `_best_order` rechnet BIC aber mit n_obs = 2*n*p unabhaengigen Werten.

Kein pytest-Test, sondern reproduzierbarer Benchmark (Laufzeit ~1-3 min):
    python -m tests.bench_bic_order [--quick]

Gleiche Pole fuer alle Varianten (ESPRIT je Ordnung k = 1..max_order, unveraendert aus
`modal_fit`); nur das Auswahlkriterium unterscheidet sich:
- A  "heute":       n_obs*ln(RSS/n_obs) + q*ln(n_obs), q = 2k + 2kp   (= `_best_order`)
- B1 "N_eff Kette": wie A, n_obs ersetzt durch N_eff aus der Autokorrelation reinen Rauschens,
                    das durch dieselbe Kette lief (Verarbeitung bekannt, Rauschpegel nicht)
- B2 "N_eff Rest":  wie A, N_eff aus der Autokorrelation der Residuen des Fits mit max_order
                    (rein datengetrieben, praxistauglich)
- C  "Referenz":    bekannte Rauschkovarianz Sigma derselben Kette (Monte Carlo) und bekannter Pegel:
                    Amplituden per GLS, 2*sum_j r_j^H Sigma^+ r_j + q*ln(2*rang*p). Sigma ist
                    bandbegrenzt und fast singulaer; Sigma^+ ist die Pseudoinverse im Rausch-
                    Unterraum (Eigenwerte >= 1e-3 * max). Mit voller Inversen waehlt C fast immer
                    max_order (winzige Restanteile in Null-Richtungen werden riesig gewichtet).

Aufbau-Fallen (behoben): IR muss deutlich vor dem Direktschall beginnen und nach dem Abschnitt
weiterlaufen, sonst liegt das Randeinschwingen von sosfiltfilt im Abschnitt (Rauschen dort nicht
zirkulaer, Pseudo/Kovarianz bis 0,7 statt 0,05).

Wahrheit: k Moden (60 Hz + i*2 Hz, T60 0,6 s * 0,7^i), p = 5 zufaellige Positionen im
Rechteckraum 5 x 4 m (Formen wie bench_modal_identifiability), Direktschallimpuls, weisses Rauschen.
SNR = 20*log10(Modenamplitude 1 / Rauschen-RMS) breitbandig bei 48 kHz; im genutzten Band ist der
Rauschabstand um die Verarbeitungsgewinn hoeher (wird mit ausgegeben).

Bewertung je Lauf und Variante, nur Pole im Kernband (|f - fc| <= 0,8*hb), wie in `_fit`:
- UNTER: mindestens eine wahre Mode ohne Pol innerhalb der Toleranz
- UEBER: mindestens ein Kernband-Pol ohne passende wahre Mode (Scheinmode)
- EXAKT: weder UNTER noch UEBER
UNTER und UEBER koennen gleichzeitig auftreten (dann in beiden gezaehlt).
Die Auswahl ist bewusst VOR den Fail-closed-Pruefungen bewertet: Gemessen wird das Kriterium,
nicht die Pipeline.
"""

from __future__ import annotations

import argparse
import itertools
import math
import sys
from collections import defaultdict
from multiprocessing import Pool

import numpy as np

from spatial_analyzer import modal_fit
from spatial_analyzer.modal_fit import (
    DEFAULT_CORE_FRACTION,
    DEFAULT_DURATION_S,
    DEFAULT_HALF_BANDWIDTH_HZ,
    DEFAULT_MAX_ORDER,
    DEFAULT_START_OFFSET_S,
    _amplitudes,
    _best_order,
    _demodulate,
    _esprit,
    _prepare,
    common_start_s,
    fit_modes,
)
from tests.synthetic_rooms import FS, Mode, modal_ir

LX, LY = 5.0, 4.0
F1 = 60.0
DF = 2.0
T60 = 0.6
T60_RATIO = 0.7
P = 5
PRE_DELAY_S = (
    0.5  # filtfilt-Randeinschwingen am IR-Anfang reicht > 0,15 s in den Abschnitt
)
T_OBS = 1.2
DIRECT_AMPLITUDE = 2.0
TAIL_S = 1.0  # IR deutlich laenger als der Abschnitt: kein filtfilt-Randeffekt im Abschnitt (echte IRs: Sekunden)
FREQ_TOL = min(0.6, DF / 3.0)
N_NOISE = 3000  # Rauschrealisierungen fuer Sigma (Referenz C) und N_eff (B1)
MAX_LAG = 12
EIG_REL_FLOOR = 1e-3  # Referenz C: nur Rausch-Unterraum mit Eigenwert >= 1e-3 * max (Sigma bandbegrenzt, fast singulaer)
VARIANTS = ("A", "B1", "B2", "C")


def _shapes(x: float, y: float) -> list[float]:
    return [
        math.cos(math.pi * x / LX),
        math.cos(math.pi * y / LY),
        math.cos(2 * math.pi * x / LX),
    ]


def _n_eff_factor(seqs: list[np.ndarray], max_lag: int = MAX_LAG) -> float:
    """Bartlett: N_eff/N = 1 / sum_l |rho(l)|^2 (Varianzschaetzung aus korrelierten Werten)."""
    n = seqs[0].size
    acf = np.zeros(max_lag + 1, dtype=np.complex128)
    for s in seqs:
        s = s - s.mean()
        for lag in range(max_lag + 1):
            acf[lag] += np.vdot(s[: n - lag], s[lag:]) / n
    rho = acf / acf[0].real
    denom = 1.0 + 2.0 * float(np.sum(np.abs(rho[1:]) ** 2))
    return 1.0 / denom


_NOISE_CACHE: dict = {}


def _key(ir_len: int, center: float, t0: float, n: int) -> tuple:
    return (ir_len, round(center, 6), round(t0, 6), n)


def _init_cache(cache: dict) -> None:
    _NOISE_CACHE.update(cache)


def _precompute(args: tuple) -> tuple:
    ir_len, center, t0, n = args
    return _key(ir_len, center, t0, n), _noise_model_unit(ir_len, center, t0, n, 7)


def _noise_model(
    ir_len: int, noise_rms: float, center: float, t0: float, n: int, seed: int
):
    """Sigma (komplex, n x n) und N_eff-Faktor reinen Rauschens nach derselben Kette.

    Fuer weisses Rauschen haengt die Form nur von Kette, Laenge und Abschnitt ab; einmal mit
    Einheits-RMS geschaetzt und mit noise_rms^2 skaliert.
    """
    key = _key(ir_len, center, t0, n)
    if key not in _NOISE_CACHE:
        _NOISE_CACHE[key] = _noise_model_unit(ir_len, center, t0, n, seed)
    sigma, neff, pseudo = _NOISE_CACHE[key]
    return sigma * noise_rms**2, neff, pseudo


def _noise_model_unit(ir_len: int, center: float, t0: float, n: int, seed: int):
    noise_rms = 1.0
    rng = np.random.default_rng(seed)
    segs = []
    for _ in range(N_NOISE):
        y, dt = _demodulate(
            rng.normal(0.0, noise_rms, ir_len),
            FS,
            center,
            DEFAULT_HALF_BANDWIDTH_HZ,
            8.0 * DEFAULT_HALF_BANDWIDTH_HZ,
        )
        start = round(t0 / dt)
        segs.append(
            y[start : start + n].copy()
        )  # copy: sonst haelt die Ansicht das volle Array
    x = np.array(segs)  # N_NOISE x n
    sigma = x.T @ x.conj() / N_NOISE  # E[n n^H]
    pseudo = (
        np.abs(x.T @ x / N_NOISE).max() / np.abs(sigma).max()
    )  # Zirkularitaet (klein = gut)
    return sigma, _n_eff_factor(segs), float(pseudo)


def _gls_cost(segments, poles, sigma_inv) -> float:
    n = segments[0].size
    v = np.vander(poles, n, increasing=True).T
    a_mat = v.conj().T @ sigma_inv @ v
    cost = 0.0
    for y in segments:
        a = np.linalg.solve(a_mat, v.conj().T @ sigma_inv @ y)
        r = y - v @ a
        cost += float((r.conj() @ sigma_inv @ r).real)
    return cost


def _in_core(poles, center, dt) -> list[float]:
    freqs = [center + float(np.angle(z)) / (2.0 * np.pi * dt) for z in poles]
    return [
        f
        for f, z in zip(freqs, poles)
        if abs(f - center) <= DEFAULT_CORE_FRACTION * DEFAULT_HALF_BANDWIDTH_HZ
        and abs(z) < 1.0
    ]


def run_case(case: dict) -> dict:
    rng = np.random.default_rng(case["seed"])
    k = case["k"]
    truth = [Mode(F1 + i * DF, T60 * (T60_RATIO**i)) for i in range(k)]
    noise = 10.0 ** (-case["snr_db"] / 20.0)
    irs = []
    for j in range(P):
        sh = _shapes(rng.uniform(0, LX), rng.uniform(0, LY))
        modes = [Mode(m.freq_hz, m.t60_s, sh[i], 0.0) for i, m in enumerate(truth)]
        ir = modal_ir(
            modes,
            duration_s=PRE_DELAY_S + T_OBS + TAIL_S,
            pre_delay_s=PRE_DELAY_S,
            noise_rms=noise,
            seed=case["seed"] * 100 + j,
        )
        if case["direct"]:
            # Direktschall stets deutlich ueber dem Rauschen (setzt argmax = Laufzeit wie in echten IRs)
            ir[round(PRE_DELAY_S * FS)] += max(DIRECT_AMPLITUDE, 20.0 * noise)
        irs.append(ir)
    center = F1 + (k - 1) * DF / 2.0
    if not case["direct"]:
        # Ohne Direktschall: Abschnittsbeginn fest wie mit Direktschall (Modell dann exakt richtig)
        modal_fit.common_start_s = lambda irs_, si_, off=DEFAULT_START_OFFSET_S: (
            PRE_DELAY_S + off
        )
    segments, dt, n = _prepare(
        irs,
        1.0 / FS,
        center,
        DEFAULT_HALF_BANDWIDTH_HZ,
        DEFAULT_START_OFFSET_S,
        DEFAULT_DURATION_S,
        DEFAULT_MAX_ORDER,
    )
    t0 = modal_fit.common_start_s(irs, 1.0 / FS, DEFAULT_START_OFFSET_S)
    modal_fit.common_start_s = common_start_s
    sigma, neff_chain, pseudo = _noise_model(irs[0].size, noise, center, t0, n, 7)
    w, u = np.linalg.eigh(sigma)
    keep = w >= EIG_REL_FLOOR * w.max()
    rank = int(keep.sum())
    sigma_inv = (u[:, keep] / w[keep]) @ u[
        :, keep
    ].conj().T  # Pseudoinverse im Rausch-Unterraum

    n_obs = 2 * n * P
    rows = n // 2
    fits = []
    for order in range(1, DEFAULT_MAX_ORDER + 1):
        poles = _esprit(segments, order, rows)
        _, rss = _amplitudes(segments, poles)
        fits.append((order, poles, rss))
    resid_max = []
    v = np.vander(fits[-1][1], n, increasing=True).T
    for y in segments:
        a = np.linalg.lstsq(v, y, rcond=None)[0]
        resid_max.append(y - v @ a)
    neff_resid = _n_eff_factor(resid_max)

    def bic(n_eff: float, rss: float, q: int) -> float:
        return n_eff * math.log(max(rss, 1e-300) / n_obs) + q * math.log(n_eff)

    crit = {name: [] for name in VARIANTS}
    for order, poles, rss in fits:
        q = 2 * order + 2 * order * P
        crit["A"].append(bic(n_obs, rss, q))
        crit["B1"].append(bic(neff_chain * n_obs, rss, q))
        crit["B2"].append(bic(neff_resid * n_obs, rss, q))
        crit["C"].append(
            2.0 * _gls_cost(segments, poles, sigma_inv) + q * math.log(2 * rank * P)
        )

    # Rauschabstand je Stuetzstelle im genutzten Band (Mode 1, Abschnittsbeginn, gemittelt ueber Positionen)
    sig_pow = float(np.mean([abs(s[0]) ** 2 for s in segments]))
    snr_inband = 10 * math.log10(sig_pow / (np.trace(sigma).real / n))

    out = {
        **case,
        "n": n,
        "rank": rank,
        "neff_chain": neff_chain,
        "neff_resid": neff_resid,
        "pseudo": pseudo,
        "snr_inband_db": snr_inband,
    }
    for name in VARIANTS:
        idx = int(np.argmin(crit[name]))
        order, poles, _ = fits[idx]
        core = _in_core(poles, center, dt)
        under = any(
            not any(abs(f - m.freq_hz) <= FREQ_TOL for f in core) for m in truth
        )
        over = any(not any(abs(f - m.freq_hz) <= FREQ_TOL for m in truth) for f in core)
        out[name] = (order, under, over)
    return out


NEFF_FIXED = 0.38  # N_eff/N der Kette (Median aus Teil 1), fest fuer Teil 2


def _best_order_neff(segments, max_order):
    """Wie `_best_order`, aber BIC mit N_eff = NEFF_FIXED * n_obs (nur fuer diesen Benchmark)."""
    n, p = segments[0].size, len(segments)
    rows = n // 2
    n_eff = NEFF_FIXED * 2 * n * p
    best = None
    for k in range(1, max_order + 1):
        poles = _esprit(segments, k, rows)
        amps, rss = _amplitudes(segments, poles)
        bic = n_eff * math.log(max(rss, 1e-300) / (2 * n * p)) + (
            2 * k + 2 * k * p
        ) * math.log(n_eff)
        if best is None or bic < best[0]:
            best = (bic, k, poles, amps, rss)
    return best[1], best[2], best[3], best[4]


def run_pipeline(case: dict) -> dict:
    """Teil 2: komplette `fit_modes` (mit allen Fail-closed-Pruefungen), BIC heute vs. N_eff."""
    rng = np.random.default_rng(case["seed"])
    k = case["k"]
    truth = [Mode(F1 + i * DF, T60 * (T60_RATIO**i)) for i in range(k)]
    noise = 10.0 ** (-case["snr_db"] / 20.0)
    irs = []
    for j in range(P):
        sh = _shapes(rng.uniform(0, LX), rng.uniform(0, LY))
        modes = [Mode(m.freq_hz, m.t60_s, sh[i], 0.0) for i, m in enumerate(truth)]
        ir = modal_ir(
            modes,
            duration_s=PRE_DELAY_S + T_OBS + TAIL_S,
            pre_delay_s=PRE_DELAY_S,
            noise_rms=noise,
            seed=case["seed"] * 100 + j,
        )
        ir[round(PRE_DELAY_S * FS)] += max(DIRECT_AMPLITUDE, 20.0 * noise)
        irs.append(ir)
    center = F1 + (k - 1) * DF / 2.0
    out = dict(case)
    for name, fn in (("heute", _best_order), ("N_eff", _best_order_neff)):
        modal_fit._best_order = fn
        try:
            res = fit_modes(irs, 1.0 / FS, center)
            ok = list(res.modes)
        except ValueError:
            ok = []
        finally:
            modal_fit._best_order = _best_order
        match = [
            any(
                abs(c.freq_hz - m.freq_hz) <= FREQ_TOL
                and abs(c.t60_s - m.t60_s) <= 0.15 * m.t60_s
                for m in truth
            )
            for c in ok
        ]
        found = all(
            any(
                abs(c.freq_hz - m.freq_hz) <= FREQ_TOL
                and abs(c.t60_s - m.t60_s) <= 0.15 * m.t60_s
                for c in ok
            )
            for m in truth
        )
        out[name] = (
            "FALSCH" if not all(match) else ("KORREKT" if found else "VERWORFEN")
        )
    return out


def _table_pipeline(rows) -> str:
    agg = defaultdict(lambda: defaultdict(list))
    for r in rows:
        for name in ("heute", "N_eff"):
            agg[(r["k"], r["snr_db"])][name].append(r[name])
    lines = [
        "k | SNR breit | n | heute KORREKT/VERWORFEN/FALSCH | N_eff KORREKT/VERWORFEN/FALSCH",
        "---|---|---|---|---",
    ]
    for key in sorted(agg):
        cells = []
        for name in ("heute", "N_eff"):
            v = agg[key][name]
            m = len(v)
            cells.append(
                "/".join(
                    f"{v.count(o) / m:.0%}" for o in ("KORREKT", "VERWORFEN", "FALSCH")
                )
            )
        lines.append(
            f"{key[0]} | {key[1]} dB | {len(agg[key]['heute'])} | " + " | ".join(cells)
        )
    return "\n".join(lines)


def grid(trials: int, snrs=(0, 10, 20, 30, 45), directs=(True,)) -> list[dict]:
    return [
        {"direct": d, "k": k, "snr_db": s, "seed": 1000 * k + 10 * s + t}
        for d, k, s, t in itertools.product(directs, (1, 2, 3), snrs, range(trials))
    ]


def _table(rows) -> str:
    agg = defaultdict(lambda: defaultdict(list))
    for r in rows:
        key = ("mit" if r["direct"] else "ohne", r["k"], r["snr_db"])
        agg[key]["inband"].append(r["snr_inband_db"])
        for name in VARIANTS:
            agg[key][name].append(r[name])
    head = "Direktschall | k | SNR breit | SNR Band (Median) | n | " + " | ".join(
        f"{v} exakt/unter/ueber (Ordnung)" for v in VARIANTS
    )
    lines = [head, "|".join(["---"] * (5 + len(VARIANTS)))]
    for key in sorted(agg):
        a = agg[key]
        cells = []
        for name in VARIANTS:
            res = a[name]
            m = len(res)
            ex = sum(1 for _, u, o in res if not u and not o) / m
            un = sum(1 for _, u, _o in res if u) / m
            ov = sum(1 for _, _u, o in res if o) / m
            mo = float(np.median([o for o, _, _ in res]))
            cells.append(f"{ex:.0%}/{un:.0%}/{ov:.0%} ({mo:g})")
        lines.append(
            f"{key[0]} | {key[1]} | {key[2]} dB | {np.median(a['inband']):.0f} dB | {len(a['A'])} | "
            + " | ".join(cells)
        )
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument(
        "--pipeline",
        action="store_true",
        help="Teil 2: komplette fit_modes, heute vs. N_eff",
    )
    ap.add_argument(
        "--ohne-direkt",
        action="store_true",
        help="zusaetzlich ohne Direktschall (Modell exakt)",
    )
    args = ap.parse_args(argv)
    if args.pipeline:
        cases = grid(3 if args.quick else 20)
        with Pool() as pool:
            rows = pool.map(run_pipeline, cases)
        print(
            f"Teil 2 (fit_modes komplett), Faelle: {len(rows)}, N_eff/N fest = {NEFF_FIXED}"
        )
        print(_table_pipeline(rows))
        return 0
    cases = grid(
        5 if args.quick else 40, directs=(False, True) if args.ohne_direkt else (True,)
    )
    ir_len = round((PRE_DELAY_S + T_OBS + TAIL_S) * FS)
    t0 = (
        PRE_DELAY_S + DEFAULT_START_OFFSET_S
    )  # Direktschall bei PRE_DELAY_S ist stets das Betragsmaximum
    n = round(DEFAULT_DURATION_S / (1.0 / (8.0 * DEFAULT_HALF_BANDWIDTH_HZ)))
    keys = [(ir_len, F1 + (k - 1) * DF / 2.0, t0, n) for k in (1, 2, 3)]
    with Pool() as pool:
        cache = dict(pool.map(_precompute, keys))
    with Pool(initializer=_init_cache, initargs=(cache,)) as pool:
        rows = pool.map(run_case, cases)
    print(
        f"Faelle: {len(rows)}, P = {P}, T60 = {T60} s, Abstand {DF} Hz, Kette hb = "
        f"{DEFAULT_HALF_BANDWIDTH_HZ} Hz"
    )
    print(
        f"N_eff/N Kette: Median {np.median([r['neff_chain'] for r in rows]):.2f}; "
        f"aus Residuen: Median {np.median([r['neff_resid'] for r in rows]):.2f}; "
        f"Zirkularitaet (Pseudo/Kovarianz, max): {max(r['pseudo'] for r in rows):.2f}; "
        f"Rang Sigma (Median): {np.median([r['rank'] for r in rows]):.0f} von n = {rows[0]['n']}"
    )
    print()
    print(_table(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Diagnose Paket D je Mode: Ueberlappung, Formzuordnung, Fehler nach Frequenz (nur lesend, gecachte Fits).

    python -m tests.bench_isobel_diagnose <cache>

Ergebnis 30.11.2026: docs/MODALFIT_KALIBRIERUNG_ERGEBNIS.md, Abschnitt Diagnose.
"""
import sys
import numpy as np

from spatial_analyzer.modal_fit import DEFAULT_DURATION_S, DEFAULT_START_OFFSET_S, LN_1000, common_start_s
from spatial_analyzer import modal_loo as L
from tests.bench_isobel_suite import ROOMS, FS, _plan, _load, _fits, grid_xyz

cache = sys.argv[1]
params = L.LooParams()
si = 1 / FS


def db(a, b):
    return np.abs(10 * np.log10(np.maximum(a, 1e-300) / np.maximum(b, 1e-300)))


for room in ROOMS:
    dims = ROOMS[room]["dims"]
    cand = L.rect_modes(dims, L.F_HI * (1 + params.shape_rel_tol) + 5)
    theo = [f for f, _ in cand if L.F_LO <= f <= L.F_HI]
    rows = []  # freq, t60, shaped, resid, dtheo, err_model, err_base, set
    nmodes = []
    for set_name, positions in _plan(cache)[room].items():
        irs = _load(cache, room, positions)
        pts = [grid_xyz(room, *p) for p in positions]
        fits = _fits(cache, room, set_name, len(positions))
        for i, modes in enumerate(fits.folds):
            train = [ir for j, ir in enumerate(irs) if j != i]
            tpos = [p for j, p in enumerate(pts) if j != i]
            nmodes.append(len(modes))
            if len(modes) < 2:
                continue
            freqs = [m.freq_hz for m in modes]
            info, shaped, amps = [], [], []
            for m in modes:
                # Restabweichung auch ohne Schwelle, fuer die Statistik
                loose = L.assign_shape(m, tpos, dims, cand, L.LooParams(99.0, params.shape_rel_tol, False))
                sh = L.assign_shape(m, tpos, dims, cand, params)
                info.append((m.freq_hz, m.t60_s, sh is not None, loose[2] if loose else np.nan,
                             min(abs(f - m.freq_hz) for f, _ in cand)))
                if sh is not None:
                    shaped.append(m)
                    amps.append(sh[1] * L.mode_shape(sh[0], pts[i], dims))
            t0 = common_start_s(train, si, DEFAULT_START_OFFSET_S)
            dur = min([DEFAULT_DURATION_S] + [len(ir) * si - t0 for ir in irs])
            meas = L.measured_tail_power(irs[i], si, t0, dur, freqs)
            base = np.mean([L.measured_tail_power(ir, si, t0, dur, freqs) for ir in train], axis=0)
            pred = L.predicted_tail_power(shaped, amps, t0, dur, freqs)
            em, eb = db(pred, meas), db(base, meas)
            for k, inf in enumerate(info):
                rows.append(inf + (em[k], eb[k], set_name))
    r = np.array([x[:7] for x in rows], dtype=float)
    f, t60, shp, res, dth, em, eb = r.T
    bw = 2.2 / t60
    print(f"\n=== {room} {dims}  theoretische Moden 30-150 Hz: {len(theo)}, "
          f"gefittet je Durchlauf Median {np.median(nmodes):.0f}")
    print(f"T60 Median {np.median(t60):.2f} s, Halbwertsbreite Median {np.median(bw):.2f} Hz, "
          f"mittlerer theor. Modenabstand {120 / len(theo):.2f} Hz -> Ueberlappung {np.median(bw) / (120 / len(theo)):.2f}")
    print(f"Abstand zur naechsten Theoriemode: Median {np.nanmedian(dth):.2f} Hz")
    print(f"mit Form: {shp.mean():.0%}; Restabweichung Median {np.nanmedian(res):.2f}")
    for lab, sel in (("mit Form", shp == 1), ("ohne Form", shp == 0), ("<40 Hz", f < 40), (">=40 Hz", f >= 40),
                     ("<60 Hz", f < 60), (">=60 Hz", f >= 60)):
        if sel.any():
            print(f"  {lab:10s} n={sel.sum():4d}  Fehler Modell {np.median(em[sel]):5.2f} dB, "
                  f"Basis {np.median(eb[sel]):5.2f} dB")
    for lo, hi in ((0, 0.3), (0.3, 0.5), (0.5, 0.7)):
        sel = (shp == 1) & (res >= lo) & (res < hi)
        if sel.any():
            print(f"  Rest {lo:.1f}-{hi:.1f}  n={sel.sum():4d}  Modell {np.median(em[sel]):5.2f}, "
                  f"Basis {np.median(eb[sel]):5.2f}")

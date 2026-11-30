"""Paket D Prototyp: Leave-One-Out nach Kontrollinstanz K1 (spatial_analyzer/modal_loo.py)."""

import numpy as np
import pytest

from spatial_analyzer.modal_fit import LN_1000, fit_modes
from spatial_analyzer.modal_loo import (
    FoldResult,
    k1_verdict,
    loo_k1,
    measured_tail_power,
    mode_shape,
    predicted_tail_power,
    rect_modes,
)
from tests.synthetic_rooms import FS, Mode, modal_ir

DT = 1.0 / FS
ROOM = (5.0, 4.0, 2.5)
SRC = (0.3, 0.3, 0.3)


def _room_irs(positions, fmin=40.0, fmax=60.0, noise=1e-4):
    modes = [(f, n) for f, n in rect_modes(ROOM, fmax) if fmin <= f <= fmax]
    irs = []
    for j, p in enumerate(positions):
        ir = modal_ir([Mode(f, 0.6, mode_shape(n, SRC, ROOM) * mode_shape(n, p, ROOM)) for f, n in modes],
                      noise_rms=noise, seed=j)
        ir[int(0.1 * FS)] += 2.0
        irs.append(ir)
    return irs


def test_rect_modes_axial_values():
    f = dict((n, f) for f, n in rect_modes(ROOM, 80.0))
    assert f[(1, 0, 0)] == pytest.approx(343.0 / 10.0)
    assert f[(0, 1, 0)] == pytest.approx(343.0 / 8.0)


def test_analytic_amplitudes_reconstruct_tail():
    irs = [modal_ir([Mode(63, 0.8, a, 0.7)], noise_rms=1e-6, seed=i) for i, a in enumerate((1.0, -0.5, 0.3))]
    for ir in irs:
        ir[int(0.1 * FS)] += 2.0
    m = fit_modes(irs, DT, 63.0).modes[0]
    t = np.arange(irs[0].size) / FS - m.t_ref_s
    sel = (t >= 0) & (t < 0.5)
    for p, ir in enumerate(irs):
        rec = np.real(m.analytic_amplitudes[p] * np.exp((-LN_1000 / m.t60_s + 2j * np.pi * m.freq_hz) * t[sel]))
        assert np.linalg.norm(rec - ir[sel]) / np.linalg.norm(ir[sel]) < 1e-3
    assert np.real(m.analytic_amplitudes[1]) < 0 < np.real(m.analytic_amplitudes[0])  # Vorzeichen bleibt


def test_predicted_power_matches_measured_for_exact_model():
    irs = [modal_ir([Mode(63, 0.8, 1.0, 0.7)], noise_rms=1e-7, seed=0) for _ in range(3)]
    for ir in irs:
        ir[int(0.1 * FS)] += 2.0
    m = fit_modes(irs, DT, 63.0).modes[0]
    freqs = [62.0, 63.0, 64.0]
    meas = measured_tail_power(irs[0], DT, m.t_ref_s, 1.0, freqs)
    pred = predicted_tail_power([m], [m.analytic_amplitudes[0]], m.t_ref_s, 1.0, freqs)
    assert 10 * np.log10(pred / meas) == pytest.approx(np.zeros(3), abs=0.1)


def test_loo_passes_k1_in_rectangular_room():
    rng = np.random.default_rng(1)
    pos = [(rng.uniform(0.5, 4.5), rng.uniform(0.5, 3.5), 1.1) for _ in range(7)]
    r = loo_k1(_room_irs(pos), pos, ROOM, DT, [44.0, 50.0, 56.0])
    assert r.verdict == "BESTANDEN"
    assert r.median_model_err_db < 1.0
    assert all(f.n_modes == 2 for f in r.folds)


def test_loo_not_assessable_without_modes():
    irs = [np.random.default_rng(s).normal(0.0, 1e-3, int(2 * FS)) for s in range(4)]
    pos = [(1.0, 1.0, 1.0), (2.0, 1.0, 1.0), (3.0, 2.0, 1.0), (4.0, 3.0, 1.0)]
    assert loo_k1(irs, pos, ROOM, DT, [50.0]).verdict == "NICHT BEWERTBAR"


def test_neighbour_band_duplicates_of_broad_mode_count_once():
    """Breite Mode (T60 0,3 s) erscheint in mehreren Baendern mit leicht verschiedener Frequenz."""
    from spatial_analyzer.modal_loo import fit_all_bands

    irs = [modal_ir([Mode(34.0, 0.3, a)], noise_rms=1e-5, seed=i) for i, a in enumerate((1.0, 0.6, -0.4, 0.8))]
    for ir in irs:
        ir[int(0.1 * FS)] += 2.0
    modes = fit_all_bands(irs, DT, [30.0, 34.0, 38.0])
    assert len([m for m in modes if abs(m.freq_hz - 34.0) < 2.0]) == 1


def test_short_irs_fail_closed():
    pos = [(1.0, 1.0, 1.1), (2.0, 1.5, 1.1), (3.0, 2.0, 1.1), (4.0, 3.0, 1.1)]
    irs = [ir[: int(0.55 * FS)] for ir in _room_irs(pos)]  # Ausklingteil < 0,5 s
    # Der Modalfit verweigert schon den kurzen Abschnitt -> keine Moden -> nicht bewertbar
    assert loo_k1(irs, pos, ROOM, DT, [44.0, 50.0, 56.0]).verdict == "NICHT BEWERTBAR"


def _fold(i, model, base, n=5):
    return FoldResult(i, n, (50.0,), model, base)


def test_k1_verdict_paired_median_rule():
    # Modell nur in 4/7 besser (alte 75-%-Regel: nicht bestanden), Median aber klar besser und <= 3 dB
    folds = [_fold(0, 1.0, 3.0), _fold(1, 1.5, 4.0), _fold(2, 2.0, 5.0), _fold(3, 2.2, 6.0),
             _fold(4, 3.5, 2.0), _fold(5, 4.0, 3.5), _fold(6, 2.5, 1.0)]
    r = k1_verdict(folds)
    assert r.verdict == "BESTANDEN"
    assert r.share_model_better == pytest.approx(4 / 7)
    assert r.median_model_err_db == pytest.approx(2.2) and r.median_baseline_err_db == pytest.approx(3.5)


def test_k1_verdict_fails_above_3db_or_not_better():
    assert k1_verdict([_fold(i, 3.5, 6.0) for i in range(5)]).verdict == "NICHT BESTANDEN"  # > 3 dB
    assert k1_verdict([_fold(i, 2.0, 1.5) for i in range(5)]).verdict == "NICHT BESTANDEN"  # nicht besser


def test_k1_verdict_unpredictable_folds_count_against_model():
    folds = [_fold(0, 1.0, 3.0), _fold(1, 1.0, 3.0)] + [FoldResult(i, 1, (), None, None) for i in range(2, 5)]
    r = k1_verdict(folds)
    assert r.median_model_err_db == float("inf")
    assert r.verdict == "NICHT BESTANDEN"


# --- Aufteilung Fit/Vorhersage, Stellgroessen (Kalibrierprotokoll 30.11.2026) ---


@pytest.fixture(scope="module")
def room_fits():
    from spatial_analyzer.modal_loo import fit_folds

    rng = np.random.default_rng(1)
    pos = [(rng.uniform(0.5, 4.5), rng.uniform(0.5, 3.5), 1.1) for _ in range(5)]
    irs = _room_irs(pos)
    return irs, pos, fit_folds(irs, DT, [44.0, 50.0, 56.0])


def test_fits_roundtrip_through_dict(room_fits):
    from spatial_analyzer.modal_loo import fits_from_dict, fits_to_dict, predict_folds

    irs, pos, fits = room_fits
    again = fits_from_dict(fits_to_dict(fits))
    a = predict_folds(irs, pos, ROOM, DT, fits)
    b = predict_folds(irs, pos, ROOM, DT, again)
    assert a.verdict == b.verdict == "BESTANDEN"
    assert a.median_model_err_db == pytest.approx(b.median_model_err_db)


def test_modes_without_shape_stay_test_points(room_fits):
    """Ohne passende Form (Toleranz praktisch 0) bleiben die Moden Pruefpunkte: ohne Fallback fehlt
    das Modell (unendlich), mit Fallback ist es genau die Basislinie (nicht besser)."""
    from spatial_analyzer.modal_loo import LooParams, predict_folds

    irs, pos, fits = room_fits
    none = predict_folds(irs, pos, ROOM, DT, fits, LooParams(shape_rel_tol=1e-9))
    assert all(len(f.test_freqs_hz) == 2 and f.n_modes == 0 for f in none.folds)
    assert none.median_model_err_db == float("inf") and none.verdict == "NICHT BESTANDEN"
    fb = predict_folds(irs, pos, ROOM, DT, fits, LooParams(shape_rel_tol=1e-9, fallback=True))
    assert all(f.model_err_db == pytest.approx(f.baseline_err_db) for f in fb.folds)
    assert fb.verdict == "NICHT BESTANDEN"

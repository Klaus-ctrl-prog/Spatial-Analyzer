"""Paket D Prototyp: modal_fit gegen synthetische Wahrheit (tests/synthetic_rooms.py)."""

import numpy as np
import pytest

from spatial_analyzer.modal_fit import fit_modes
from tests.synthetic_rooms import FS, Mode, modal_ir

DT = 1.0 / FS


def _irs(modes_per_position, noise=1e-5, seed=0):
    return [modal_ir(m, noise_rms=noise, seed=seed + i) for i, m in enumerate(modes_per_position)]


def _closest(result, freq_hz):
    modes = result.modes
    assert modes, f"keine bestaetigte Mode (Komponenten: {result.components})"
    return min(modes, key=lambda c: abs(c.freq_hz - freq_hz))


def test_single_mode_common_decay_despite_amplitudes():
    res = fit_modes(_irs([[Mode(63, 0.8, a)] for a in (1.0, 0.5, 0.2, 0.8)]), DT, 63.0)
    m = _closest(res, 63.0)
    assert m.freq_hz == pytest.approx(63.0, abs=0.2)
    assert m.t60_s == pytest.approx(0.8, rel=0.03)
    assert m.t60_ci_s[0] <= 0.8 <= m.t60_ci_s[1] * 1.03
    ratios = np.array(m.amplitudes) / max(m.amplitudes)
    assert ratios == pytest.approx([1.0, 0.5, 0.2, 0.8], abs=0.02)


def test_longer_decaying_neighbour_is_resolved():
    """Grenze aus PR #53: Terz- und 2/3-Oktavfilter nehmen hier einen falschen Wert an."""
    irs = _irs([[Mode(63, 0.8, a), Mode(63 * 2 ** 0.2, 1.2, 2 * a, 1.0)] for a in (1.0, 0.6, 0.3)])
    res = fit_modes(irs, DT, 66.0, half_bandwidth_hz=10.0)
    assert _closest(res, 63.0).t60_s == pytest.approx(0.8, rel=0.03)
    assert _closest(res, 72.4).t60_s == pytest.approx(1.2, rel=0.03)


def test_two_close_modes_inside_one_third_octave():
    amps = [(1.0, 0.3), (0.2, 1.0), (0.7, 0.7), (1.0, 1.0)]
    irs = _irs([[Mode(60, 0.6, a, 0.0), Mode(63, 0.3, b, 1.0)] for a, b in amps])
    res = fit_modes(irs, DT, 61.5)
    assert _closest(res, 60.0).t60_s == pytest.approx(0.6, rel=0.03)
    assert _closest(res, 63.0).t60_s == pytest.approx(0.3, rel=0.05)


def test_low_bt_short_decay_is_measured():
    """Grenze aus PR #52: B*T60 = 2,8 (Terzfilter liefert -40 %)."""
    res = fit_modes(_irs([[Mode(40, 0.3, a)] for a in (1.0, 0.6, 0.3)]), DT, 40.0)
    assert _closest(res, 40.0).t60_s == pytest.approx(0.3, rel=0.05)


def test_node_position_detected_and_neighbour_not_misattributed():
    irs = _irs([[Mode(63, 0.8, a), Mode(72, 0.4, 1.0, 1.0)] for a in (1.0, 0.01, 0.5)])
    res = fit_modes(irs, DT, 67.0, half_bandwidth_hz=9.0)
    m63 = _closest(res, 63.0)
    assert m63.t60_s == pytest.approx(0.8, rel=0.03)
    assert m63.node_positions() == [1]
    assert _closest(res, 72.0).t60_s == pytest.approx(0.4, rel=0.05)


@pytest.mark.parametrize("center_hz", [40.0, 50.0, 63.0])
def test_noise_only_gives_no_mode(center_hz):
    irs = [np.random.default_rng(s).normal(0.0, 1.0, int(4 * FS)) for s in range(3)]
    assert fit_modes(irs, DT, center_hz).modes == ()


def test_moderate_noise_still_close():
    res = fit_modes(_irs([[Mode(50, 0.5, a)] for a in (1.0, 0.6, 0.3)], noise=1e-2), DT, 50.0)
    modes = [m for m in res.modes if abs(m.freq_hz - 50.0) < 1.0]
    assert all(abs(m.t60_s - 0.5) / 0.5 <= 0.05 for m in modes)


def test_single_position_has_no_confirmed_mode():
    res = fit_modes(_irs([[Mode(63, 0.8)]]), DT, 63.0)
    assert res.modes == ()
    assert any(c.status == "no_ci" and abs(c.t60_s - 0.8) < 0.03 for c in res.components)


def test_decay_longer_than_segment_is_unobservable():
    irs = _irs([[Mode(63, 8.0, a)] for a in (1.0, 0.5, 0.3)])
    res = fit_modes(irs, DT, 63.0, duration_s=1.0)
    assert res.modes == ()


def test_invalid_inputs_raise():
    with pytest.raises(ValueError):
        fit_modes([], DT, 63.0)
    with pytest.raises(ValueError):
        fit_modes([np.zeros(1000)], DT, 5.0, half_bandwidth_hz=6.0)


@pytest.mark.parametrize("center_hz", [40.0, 63.0, 100.0])
def test_diffuse_decay_without_modes_is_shift_artifact(center_hz):
    """Breitbandig abklingendes Rauschen hat keine Moden; Pole wandern mit der Bandmitte
    (wie die Fensterartefakte bei fc +- 2,33 Hz in REW-Auto-Daten, 30.11.2026)."""
    import math

    irs = []
    for seed in range(4):
        n = int(3 * FS)
        t = np.arange(n) / FS
        x = np.random.default_rng(seed).normal(0.0, 1.0, n) * np.exp(-math.log(1000.0) * t / 0.15)
        x[: int(0.1 * FS)] = 0.0
        x[int(0.1 * FS)] += 5.0
        irs.append(x)
    res = fit_modes(irs, DT, center_hz)
    assert res.modes == ()
    assert any(c.status == "shift_artifact" for c in res.components)


# --- Benchmark-Luecken 30.11.2026 (docs/MODALFIT_IDENTIFIZIERBARKEIT.md) ---


def _truncated(modes_per_position, length_s, noise=1e-5):
    return [modal_ir(m, duration_s=0.1 + length_s, noise_rms=noise, seed=i)
            for i, m in enumerate(modes_per_position)]


def test_half_second_segment_is_fitted():
    """Luecke a: frueher Mindestabschnitt 1,0 s (Dezimierung 8*hb), jetzt 0,5 s."""
    irs = _truncated([[Mode(60, 0.6, a), Mode(62, 0.42, b, 1.0)] for a, b in
                      ((1.0, 0.2), (0.3, 1.0), (0.7, 0.6), (0.1, 0.8))], 0.6)
    res = fit_modes(irs, DT, 61.0)
    assert _closest(res, 60.0).t60_s == pytest.approx(0.6, rel=0.05)
    assert _closest(res, 62.0).t60_s == pytest.approx(0.42, rel=0.05)


def test_segment_below_minimum_fails_closed():
    """Knapp unter MIN_OBSERVED_S: 0,55 s IR nach Vorlauf, Start ~0,15 s -> ~0,495 s auswertbar."""
    irs = _truncated([[Mode(60, 0.6, a)] for a in (1.0, 0.5, 0.3)], 0.55)
    with pytest.raises(ValueError):
        fit_modes(irs, DT, 60.0)


def test_mode_wider_than_band_uses_wider_band():
    """Luecke b: T60 0,21 s (Breite ~10 Hz) passt nicht in +-6 Hz; auto_band verbreitert."""
    irs = _irs([[Mode(60, 0.3, a), Mode(62, 0.21, b, 1.0)] for a, b in
                ((1.0, 0.2), (0.3, 1.0), (0.7, 0.6), (0.1, 0.8))], noise=1e-4)
    res = fit_modes(irs, DT, 61.0)
    assert _closest(res, 60.0).t60_s == pytest.approx(0.3, rel=0.1)
    assert _closest(res, 62.0).t60_s == pytest.approx(0.21, rel=0.1)
    narrow = fit_modes(irs, DT, 61.0, auto_band=False)
    # ohne Verbreiterung darf die zu breite Mode nicht als "OK" erscheinen (fail-closed)
    assert not any(abs(m.freq_hz - 62.0) < 0.5 for m in narrow.modes)


def test_node_position_without_peak_does_not_shorten_all_segments():
    """Luecke d: Knotenposition (nur Rauschen) hat ihr argmax irgendwo; der gemeinsame Start
    (Median) darf dadurch nicht in die IR-Mitte rutschen."""
    irs = _irs([[Mode(60, 0.6, a)] for a in (1.0, 0.7, 0.5, 0.8)])
    node = np.random.default_rng(99).normal(0.0, 1e-5, irs[0].size)  # Knoten, kein Peak
    node[-int(0.3 * FS)] = 1e-3  # spaetes Maximum: alter Start je IR liesse < 0,5 s uebrig
    irs.append(node)
    for ir in irs[:-1]:
        ir[int(0.1 * FS)] += 2.0
    res = fit_modes(irs, DT, 60.0)
    assert _closest(res, 60.0).t60_s == pytest.approx(0.6, rel=0.03)


def test_cross_band_check_rejects_inconsistent_t60(monkeypatch):
    """Luecke c: weicht T60 im 1,5-fach breiteren Band ab (hier erzwungen: Toleranz 0),
    wird die Mode als "band_inconsistent" verworfen statt bestaetigt."""
    import spatial_analyzer.modal_fit as mf

    irs = _irs([[Mode(63, 0.8, a)] for a in (1.0, 0.5, 0.2, 0.8)])
    assert fit_modes(irs, DT, 63.0).modes  # Referenz: normal bestaetigt
    monkeypatch.setattr(mf, "CROSS_T60_TOL", 0.0)
    res = fit_modes(irs, DT, 63.0)
    assert res.modes == ()
    assert any(c.status == "band_inconsistent" and abs(c.freq_hz - 63.0) < 0.3 for c in res.components)

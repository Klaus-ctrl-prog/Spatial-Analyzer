"""#175: komplexe L+R-Summe auf dem nativen REW-Raster statt nach R160-Umrasterung."""

from __future__ import annotations

import numpy as np
import pytest

from spatial_analyzer.complex_response import to_complex
from spatial_analyzer.pipeline import _build_joint_lr_data
from spatial_analyzer.rew_import import _resample_channel


def _h(f: np.ndarray, delay_s: float, refl: tuple[tuple[float, float], ...]) -> np.ndarray:
    """Analytisch, Konvention e^(-j w t): Direktschall + Reflexionen."""
    w = 2 * np.pi * f
    h = np.exp(-1j * w * delay_s)
    for dt, g in refl:
        h = h + g * np.exp(-1j * w * (delay_s + dt))
    return h


def _rew_fr(delay_s: float, refl: tuple[tuple[float, float], ...], ppo: int = 96, f0: float = 10.0) -> dict:
    f = f0 * 2 ** (np.arange(int(np.floor(ppo * np.log2(24000 / f0))) + 1) / ppo)
    h = _h(f, delay_s, refl)
    return {
        "freq_hz": f,
        "spl_db": 20 * np.log10(np.abs(h)),
        "phase_deg": (np.rad2deg(np.angle(h)) + 180) % 360 - 180,
        "smoothing": None,
    }


REFL_L = ((1.2e-3, 0.5), (3.5e-3, 0.3), (7.0e-3, 0.2))
REFL_R = ((1.2e-3, 0.4), (3.5e-3, 0.35), (7.0e-3, 0.15))


def _positions(d_l: float, d_r: float, **kw) -> list[dict]:
    return [{
        "id": "p1",
        "l": _resample_channel(_rew_fr(d_l, REFL_L, **kw), "L", True),
        "r": _resample_channel(_rew_fr(d_r, REFL_R, **kw), "R", True),
    }]


def test_native_grid_sum_is_exact_up_to_20khz_with_delay_and_reflections():
    d_l, d_r = 9e-3, 11e-3
    joint = _build_joint_lr_data(_positions(d_l, d_r))
    assert joint.native_grid is True
    f = joint.freq_hz
    got = to_complex(joint.l_spl_db[0], joint.l_phase_deg[0]) + to_complex(joint.r_spl_db[0], joint.r_phase_deg[0])
    truth = _h(f, d_l, REFL_L) + _h(f, d_r, REFL_R)
    band = (f >= 20) & (f <= 20000) & (np.abs(truth) > 1e-3)
    assert np.max(np.abs(20 * np.log10(np.abs(got[band]) / np.abs(truth[band])))) < 1e-9
    assert np.max(np.abs(np.angle(got[band] / truth[band]))) < 1e-9


def test_resampled_fallback_is_wrong_above_5khz_documents_175():
    """Gegenprobe: ohne natives Raster (alter Pfad) ist die Summe oben falsch."""
    positions = _positions(9e-3, 11e-3)
    for ch in ("l", "r"):
        del positions[0][ch]["native_fr"]
    joint = _build_joint_lr_data(positions)
    assert joint.native_grid is False
    f = joint.freq_hz
    got = to_complex(joint.l_spl_db[0], joint.l_phase_deg[0]) + to_complex(joint.r_spl_db[0], joint.r_phase_deg[0])
    truth = _h(f, 9e-3, REFL_L) + _h(f, 11e-3, REFL_R)
    hi = (f >= 5000) & (f <= 20000)
    assert np.max(np.abs(np.angle(got[hi] / truth[hi]))) > np.deg2rad(20)


def test_different_native_grids_fall_back_to_r160():
    positions = _positions(0.0, 0.0)
    positions[0]["r"] = _resample_channel(_rew_fr(0.0, REFL_R, f0=13.7), "R", True)
    joint = _build_joint_lr_data(positions)
    assert joint.native_grid is False


def test_invalid_native_entry_falls_back_without_error():
    positions = _positions(0.0, 0.0)
    positions[0]["l"]["native_fr"]["phase_deg"] = positions[0]["l"]["native_fr"]["phase_deg"][:-1]
    joint = _build_joint_lr_data(positions)
    assert joint.native_grid is False


def test_native_fr_carries_wrapped_raw_phase():
    fr = _rew_fr(3e-3, REFL_L)
    ch = _resample_channel(fr, "L", True)
    assert np.array_equal(ch["native_fr"]["freq_hz"], fr["freq_hz"])
    assert np.array_equal(ch["native_fr"]["phase_deg"], fr["phase_deg"])
    assert "native_fr" not in _resample_channel(fr, "L", False)


def test_linear_rew_grid_uses_r160_and_is_reliable():
    """REW liefert ohne ppo ein lineares Raster (belegt b154: freqStep 0,366 Hz).
    Kein native_fr (wuerde HF-lastige Mittel geben und die Datei aufblaehen), aber die
    R160-Umrasterung aus dieser dichten Quelle ist verlaesslich - auch bei 25 ms."""
    f = 20.1416015625 + 0.3662109375 * np.arange(60021)
    chans = {}
    for ch, refl, d in (("l", REFL_L, 25e-3), ("r", REFL_R, 27e-3)):
        h = _h(f, d, refl)
        fr = {"freq_hz": f, "spl_db": 20 * np.log10(np.abs(h)), "phase_deg": (np.rad2deg(np.angle(h)) + 180) % 360 - 180, "smoothing": None}
        chans[ch] = _resample_channel(fr, ch.upper(), True)
        assert "native_fr" not in chans[ch]
        assert chans[ch]["source_coarse_phase_fraction"] <= 0.01
    joint = _build_joint_lr_data([{"id": "p1", **chans}])
    assert joint.native_grid is False
    assert joint.resampling_reliable is True
    fg = joint.freq_hz
    got = to_complex(joint.l_spl_db[0], joint.l_phase_deg[0]) + to_complex(joint.r_spl_db[0], joint.r_phase_deg[0])
    truth = _h(fg, 25e-3, REFL_L) + _h(fg, 27e-3, REFL_R)
    band = (fg >= 20) & (fg <= 20000) & (np.abs(truth) > 0.1)
    assert np.max(np.abs(20 * np.log10(np.abs(got[band]) / np.abs(truth[band])))) < 0.05


@pytest.mark.parametrize("relative_ms", [0.35, 1.25])
def test_sparse_linear_input_with_late_echoes_cannot_justify_safe(relative_ms):
    """#183: even below 1% coarse phase energy the L+R error exceeds 0.5 dB."""
    raw = 1.5 * np.arange(2, 13334)

    def transfer(f, side):
        offset = 0.0017 * side
        echoes = ((0.085 + offset, 0.55), (0.132 + offset, -0.35))
        return 10 ** (-3 * side / 20) * _h(f, 0.020 + relative_ms * side / 1000, echoes)

    entries = {}
    for side, label in enumerate(("l", "r")):
        h = transfer(raw, side)
        fr = {"freq_hz": raw, "spl_db": 20 * np.log10(np.abs(h)),
              "phase_deg": np.angle(h, deg=True)}
        entries[label] = _resample_channel(fr, label, True)
        assert entries[label]["source_coarse_phase_fraction"] <= 0.01

    joint = _build_joint_lr_data([{"id": "p1", **entries}])
    f = joint.freq_hz
    truth = transfer(f, 0) + transfer(f, 1)
    actual = (to_complex(joint.l_spl_db[0], joint.l_phase_deg[0])
              + to_complex(joint.r_spl_db[0], joint.r_phase_deg[0]))

    def deviation(center):
        mask = (f >= center * 2 ** (-1 / 12)) & (f <= center * 2 ** (1 / 12))
        return abs(10 * np.log10(np.sum(abs(actual[mask])**2) / np.sum(abs(truth[mask])**2)))

    assert max(deviation(center) for center in f[(f >= 1000) & (f <= 16000)]) > 0.5
    assert not joint.resampling_reliable


def test_coarse_source_without_native_is_flagged_unreliable():
    positions = _positions(9e-3, 11e-3)
    for ch in ("l", "r"):
        del positions[0][ch]["native_fr"]
    joint = _build_joint_lr_data(positions)
    assert joint.native_grid is False
    assert joint.resampling_reliable is False


def test_grid_helpers():
    from spatial_analyzer.grid import coarse_phase_energy_fraction, is_log_equidistant
    assert is_log_equidistant(10 * 2 ** (np.arange(100) / 96))
    assert not is_log_equidistant(np.arange(1.0, 100.0))
    # Sprung 180 Grad bei winzigem Betrag (Nullstelle) zaehlt kaum, bei vollem Betrag voll
    spl = np.array([0.0, 0.0, -80.0, 0.0, 0.0])
    ph = np.array([0.0, 1.0, 181.0, 2.0, 3.0])
    assert coarse_phase_energy_fraction(spl, ph) < 1e-6
    assert coarse_phase_energy_fraction(np.zeros(3), np.array([0.0, 170.0, 340.0])) == pytest.approx(1.0)


def _linear_dense_channel(rng, ch: str, n_refl: int, noise_db: float) -> dict:
    """Echtes REW-Standardraster (linear 0,366 Hz) mit vielen Reflexionen und Rauschen."""
    f = 20.1416015625 + 0.3662109375 * np.arange(60021)
    w = 2 * np.pi * f
    h = np.exp(-1j * w * 4e-3)
    for _ in range(n_refl):
        h = h + rng.uniform(0.1, 0.8) * np.exp(-1j * w * (4e-3 + rng.uniform(6e-3, 50e-3)))
    h = h + 10 ** (noise_db / 20) * (rng.standard_normal(f.size) + 1j * rng.standard_normal(f.size))
    fr = {"freq_hz": f, "spl_db": 20 * np.log10(np.abs(h)), "phase_deg": np.rad2deg(np.angle(h)), "smoothing": None}
    return _resample_channel(fr, ch, True)


@pytest.mark.parametrize("n_refl", [3, 10, 30])
def test_real_like_dense_grid_with_comb_nulls_is_not_false_alarm(n_refl):
    """Review #178 Befund 1: Kammnullstellen/Rauschen duerfen keinen Fehlalarm ausloesen."""
    rng = np.random.default_rng(n_refl)
    pos = [{"id": "p1", "l": _linear_dense_channel(rng, "L", n_refl, -80.0), "r": _linear_dense_channel(rng, "R", n_refl, -80.0)}]
    joint = _build_joint_lr_data(pos)
    assert joint.resampling_reliable is True


def test_entry_without_source_info_and_coarse_grid_is_unknown():
    """Review #178 Befund 3: alte JSONs (R160-verfeinerte Phase, keine Importangabe) -> unzuverlaessig."""
    positions = _positions(9e-3, 11e-3)
    for ch in ("l", "r"):
        del positions[0][ch]["native_fr"]
        del positions[0][ch]["source_coarse_phase_fraction"]
    joint = _build_joint_lr_data(positions)
    assert joint.resampling_reliable is False


def test_mixed_dense_and_coarse_is_unreliable():
    rng = np.random.default_rng(1)
    coarse = _positions(9e-3, 11e-3)[0]["r"]
    del coarse["native_fr"]
    joint = _build_joint_lr_data([{"id": "p1", "l": _linear_dense_channel(rng, "L", 3, -80.0), "r": coarse}])
    assert joint.resampling_reliable is False


def test_native_fr_not_matching_entry_falls_back():
    """Review #176 Befund 2: native_fr muss zum Eintrag passen (Endpunkte)."""
    positions = _positions(0.0, 0.0)
    other = _resample_channel(_rew_fr(0.0, REFL_L, f0=13.7), "L", True)["native_fr"]
    positions[0]["l"]["native_fr"] = other
    positions[0]["r"]["native_fr"] = _resample_channel(_rew_fr(0.0, REFL_R, f0=13.7), "R", True)["native_fr"]
    joint = _build_joint_lr_data(positions)
    assert joint.native_grid is False
    assert "passt nicht" in joint.fallback_reason


def test_row_assignment_multi_position_unsorted_ids():
    """Review #176 Befund 6: Zeile i in L und R gehoert zu position_ids[i]."""
    delays = {"zz": (1e-3, 2e-3), "aa": (6e-3, 4e-3), "mm": (0.0, 9e-3)}
    positions = [
        {"id": pid, "l": _resample_channel(_rew_fr(dl, REFL_L), "L", True), "r": _resample_channel(_rew_fr(dr, REFL_R), "R", True)}
        for pid, (dl, dr) in delays.items()
    ]
    joint = _build_joint_lr_data(positions)
    assert joint.native_grid is True
    assert joint.position_ids == ["aa", "mm", "zz"]
    f = joint.freq_hz
    for i, pid in enumerate(joint.position_ids):
        dl, dr = delays[pid]
        np.testing.assert_allclose(to_complex(joint.l_spl_db[i], joint.l_phase_deg[i]), _h(f, dl, REFL_L), rtol=1e-9, atol=1e-12)
        np.testing.assert_allclose(to_complex(joint.r_spl_db[i], joint.r_phase_deg[i]), _h(f, dr, REFL_R), rtol=1e-9, atol=1e-12)

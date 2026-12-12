"""#175: komplexe L+R-Summe auf dem nativen REW-Raster statt nach R160-Umrasterung."""

from __future__ import annotations

import numpy as np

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

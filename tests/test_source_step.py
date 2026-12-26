"""#183: Quelle vor der Interpolation, inklusive wirksamer Sperre im Export."""
import numpy as np
import pytest

from spatial_analyzer.eq_solver import NoHarmStatus
from spatial_analyzer.exporters import BLOCKED_PROFILE_KEY
from spatial_analyzer.pipeline import _build_joint_lr_data
from spatial_analyzer.rew_import import _resample_channel
from spatial_analyzer.validator import validate_input
from tests.test_g1_freigabe import _data, _run


def _input():
    data = _data(0.0, coarse=False)
    for pos in data["positions"]:
        for k in ("l", "r"):
            pos[k]["source_median_step_hz"] = 0.5
    return data


@pytest.mark.parametrize("step,ok", [
    (0.3662109375, True), (0.5, True), (0.732, True), (0.75, True),
    (0.751, False), (1, False), (1.5, False),
])
def test_original_spacing_before_interpolation(step, ok):
    f = np.arange(2, 1 + int(16000 / step)) * step
    entry = _resample_channel({
        "freq_hz": f, "spl_db": np.zeros_like(f), "phase_deg": np.zeros_like(f),
    }, "l", True)
    assert entry["source_median_step_hz"] == pytest.approx(step, abs=1e-11)
    assert entry["source_coarse_phase_fraction"] == 0
    joint = _build_joint_lr_data([{"id": "p", "l": entry, "r": entry}])
    assert not joint.native_grid and joint.resampling_reliable is ok


@pytest.mark.parametrize("steps,median,ok", [
    ([0.5, 1.5, 0.5, 1.5, 0.5], 0.5, True),
    ([1.0, 0.25, 1.0, 0.25, 1.0], 1.0, False),
    ([0.25, 1.0, 0.5, 2.25], 0.75, True),
])
def test_irregular_source_uses_median_not_mean(steps, median, ok):
    # Mittelwert und Median liegen auf verschiedenen Seiten der Freigabegrenze.
    f = 20.0 + np.cumsum(np.r_[0.0, np.tile(steps, 101)])
    assert bool(np.mean(np.diff(f)) <= 0.75) is not ok
    entry = _resample_channel({
        "freq_hz": f, "spl_db": np.zeros_like(f), "phase_deg": np.zeros_like(f),
    }, "l", True)
    assert entry["source_median_step_hz"] == median
    joint = _build_joint_lr_data([{"id": "p", "l": entry, "r": entry}])
    assert not joint.native_grid and joint.resampling_reliable is ok


@pytest.mark.parametrize("value", [
    None, True, False, 0, -1, "0.5", [], {}, float("inf"), float("nan"), 10**400,
])
def test_malformed_spacing_never_inferred_from_dense_result(value):
    data = _input()
    data["positions"][-1]["r"]["source_median_step_hz"] = value
    assert not _build_joint_lr_data(data["positions"]).resampling_reliable
    assert any(i.path.endswith(".source_median_step_hz") and i.severity == "warning"
               for i in validate_input(data))


@pytest.mark.parametrize("step", ["missing", 0.750001, 1.5, False, None])
def test_even_one_unproved_input_blocks_real_exports(step, tmp_path):
    data = _input()
    channel = data["positions"][-1]["r"]
    if step == "missing":
        del channel["source_median_step_hz"]
    else:
        channel["source_median_step_hz"] = step
    report, profile, rew_l = _run(tmp_path, data)
    assert report.eq_proposals_l
    assert report.do_no_harm.status is NoHarmStatus.INCONCLUSIVE
    assert BLOCKED_PROFILE_KEY in profile
    filters = [s for s in rew_l.splitlines() if s.startswith("Filter")]
    assert filters and all(": OFF " in s for s in filters)
    assert any("neu importieren" in note and "0,75 Hz" in note for note in report.notes)


@pytest.mark.parametrize("missing", [True, False])
def test_fine_spacing_does_not_replace_phase_evidence(missing):
    data = _input()
    channel = data["positions"][0]["l"]
    if missing:
        del channel["source_coarse_phase_fraction"]
    else:
        channel["source_coarse_phase_fraction"] = 0.01000001
    assert not _build_joint_lr_data(data["positions"]).resampling_reliable

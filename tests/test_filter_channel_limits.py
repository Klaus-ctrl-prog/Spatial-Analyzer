"""Counterexamples for channel attribution and frequency boundaries."""

import numpy as np
import pytest

from spatial_analyzer.biquad_preview import PeakingFilter
from spatial_analyzer.eq_solver import validate_no_harm


def _flat_room(left, right):
    freq = np.geomspace(50, 1600, 601)
    response = np.ones((3, len(freq)), dtype=complex)
    return validate_no_harm(
        freq, ["P1", "P2", "P3"], response, response, left, right,
        target_db=np.zeros_like(freq),
    )


def test_out_of_band_filter_only_on_left_cannot_pass():
    result = _flat_room([PeakingFilter("peq", 3000.0, -1.0, 2.0)], [])
    assert result.status.value == "INCONCLUSIVE"


def test_deviation_from_right_only_filter_is_attributed_to_right():
    result = _flat_room([], [PeakingFilter("peq", 500.0, 3.0, 1.0)])
    assert result.max_position_dev_increase_output == "R"


def test_filter_at_nyquist_is_invalid():
    with pytest.raises(ValueError):
        PeakingFilter("peq", 24000.0, -1.0, 2.0).sos(48000.0)

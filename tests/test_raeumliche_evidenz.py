"""Befunde #46-#52 (09.12.2026): raeumliche Evidenz, Peak-/Reflexionszaehlung,
Sub-Optimierung mit zu wenigen Positionen, Phasen-Vorpruefung."""

from __future__ import annotations

import numpy as np
import pytest

from spatial_analyzer.bass_resonance import find_peak_candidates, spatial_consistency
from spatial_analyzer.pipeline import _confirm_mode_candidates
from spatial_analyzer.sub_optimizer import optimize
from spatial_analyzer.validator import validate_input

FREQ = np.geomspace(20.0, 200.0, 400)


def _peak(f0: float, height_db: float = 10.0, width_oct: float = 0.03) -> np.ndarray:
    return height_db * np.exp(-0.5 * (np.log2(FREQ / f0) / width_oct) ** 2)


class TestConfirmUsesPositionIdentity:  # Befund 49
    def test_peak_at_one_position_only_is_not_a_mode(self):
        flat = np.full(FREQ.size, 70.0)
        positions = np.vstack([flat + _peak(60.0)] + [flat] * 6)
        confs = _confirm_mode_candidates(FREQ, flat + _peak(60.0), positions, None, None)
        assert confs and all(c.classification == "comb_filter_candidate" for c in confs)

    def test_modes_present_everywhere_are_not_diluted(self):
        spl = np.full(FREQ.size, 70.0) + _peak(46.0) + _peak(80.0) + _peak(140.0)
        positions = np.vstack([spl] * 7)
        confs = _confirm_mode_candidates(FREQ, spl, positions, None, None)
        assert len(confs) == 3
        assert all(c.classification.startswith("mode_candidate") for c in confs)


class TestSpatialConsistencyClusters:  # Befund 47
    def test_chain_is_not_merged_into_one_cluster(self):
        clusters = spatial_consistency([[60.0], [61.5], [63.0], [64.5]], tolerance_hz=2.0)
        assert len(clusters) == 2

    def test_presence_counts_contributing_positions_once(self):
        clusters = spatial_consistency([[60.0, 60.5], [60.2], [], []], tolerance_hz=2.0)
        assert clusters == [(pytest.approx(60.233, abs=1e-3), 0.5)]


class TestPlateauPeaks:  # Befund 48
    def test_flat_top_counts_once(self):
        spl = np.full(FREQ.size, 70.0)
        i = int(np.argmin(np.abs(FREQ - 60.0)))
        spl[i - 3:i + 3] = 80.0
        assert len(find_peak_candidates(FREQ, spl)) == 1


class TestSubOptimizerNeedsTwoPositions:  # Befund 51
    def test_single_position_raises_instead_of_default_result(self):
        f = np.linspace(20.0, 200.0, 100)
        h = np.ones((1, f.size), dtype=np.complex128)
        with pytest.raises(ValueError, match="mindestens 2 Positionen"):
            optimize(f, h, h, np.full(f.size, 80.0))


class TestPhasePrecheck:  # Befund 46
    @pytest.mark.parametrize("bad", ["0", None, True])
    def test_non_numeric_phase_is_error(self, bad):
        entry = {"freq_hz": [20.0, 40.0, 80.0], "spl_db": [70.0, 70.0, 70.0], "phase_deg": [0.0, bad, 0.0]}
        issues = validate_input({"positions": [{"id": "sofa_mitte", "l": entry, "r": entry}]})
        assert any(i.path.endswith("phase_deg") and "nicht-numerisch" in i.message for i in issues)

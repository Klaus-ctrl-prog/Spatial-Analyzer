"""Befunde B1-B4 aus den externen Testdaten (Stichprobe 1, 09.12.2026), rein synthetisch."""

from __future__ import annotations

import numpy as np
import pytest

from spatial_analyzer.bass_resonance import find_peak_candidates
from spatial_analyzer.biquad_preview import PeakingFilter
from spatial_analyzer.eq_solver import (
    DEFAULT_MAX_BOOST_FC_HZ,
    MIN_POSITIONS_FOR_NO_HARM,
    NoHarmStatus,
    propose_broadband_correction,
    validate_no_harm,
)
from spatial_analyzer.etc import MIN_POSITIONS_FOR_SPATIAL_CLASSIFICATION, classify_bass_dip


class TestB1MinimumPositions:
    def test_same_minimum_as_no_harm(self):
        assert MIN_POSITIONS_FOR_SPATIAL_CLASSIFICATION == MIN_POSITIONS_FOR_NO_HARM

    @pytest.mark.parametrize("n", [1, 2])
    def test_too_few_positions_give_no_spatial_statement(self, n):
        assert classify_bass_dip(60.0, [60.0] * n, [60.0], n_positions=n) == "unclassified"

    def test_three_positions_classify(self):
        assert classify_bass_dip(60.0, [60.0] * 3, [60.0], n_positions=3) == "mode_candidate"


def _cut(fc=100.0, gain=-6.0, q=2.0):
    return [PeakingFilter("peq", fc, gain, q)]


def _flat(n_pos, levels_db):
    freq = np.geomspace(40.0, 250.0, 200)
    mags = 10 ** (np.asarray(levels_db, dtype=float) / 20.0)
    c = np.ones((n_pos, freq.size), dtype=np.complex128) * mags[:, None]
    return freq, c


class TestB2PositionCriterion:
    """B2 (09.12.2026), seit #142 nach Kontrollinstanz 10.2/K3: JEDE Position zaehlt, kein Anteil
    wird toleriert, und die Referenzposition ist nicht mehr gesondert (sie ist eine von allen)."""

    def test_common_cut_that_drops_reference_below_target_is_unsafe(self):
        # Hauptplatz 6 dB unter dem Ziel, die anderen darauf. L und R gleich:
        # die Streuung bleibt exakt gleich, das Positionskriterium muss greifen.
        ids = ["sofa_mitte", "p2", "p3", "p4", "p5"]
        freq, c = _flat(5, [0.0, 6.0, 6.0, 6.0, 6.0])
        res = validate_no_harm(freq, ids, c, c, _cut(), _cut(), target_db=np.full(freq.size, 6.0))
        assert res.spread_before_db == pytest.approx(res.spread_after_db)
        assert res.status is NoHarmStatus.UNSAFE
        assert "Position " in res.reason

    def test_harm_at_many_positions_is_unsafe(self):
        ids = ["sofa_mitte", "p2", "p3", "p4", "p5"]
        freq, c = _flat(5, [6.0, 0.0, 0.0, 6.0, 6.0])  # 2 von 5 schon auf dem Ziel
        res = validate_no_harm(freq, ids, c, c, _cut(), _cut(), target_db=np.full(freq.size, 0.0))
        assert res.status is NoHarmStatus.UNSAFE
        assert res.max_position_dev_increase_id in ("p2", "p3")

    def test_harm_at_a_single_position_is_unsafe(self):
        # Bis #142 wurden bis zu 30 % verschlechterte Positionen toleriert. K3 (Entscheidung
        # 10.12.2026): keine Position darf sich um mehr als die Grenze verschlechtern.
        ids = ["sofa_mitte"] + [f"p{i}" for i in range(2, 11)]
        levels = [6.0] * 9 + [0.0]  # nur p10 wird schlechter
        freq, c = _flat(10, levels)
        res = validate_no_harm(freq, ids, c, c, _cut(), _cut(), target_db=np.full(freq.size, 0.0))
        assert res.status is NoHarmStatus.UNSAFE
        assert res.max_position_dev_increase_id == "p10"
        assert res.max_position_dev_increase_db > 1.0

    def test_cut_that_helps_everywhere_is_safe(self):
        ids = ["sofa_mitte", "p2", "p3", "p4", "p5"]
        freq, c = _flat(5, [6.0, 6.0, 6.0, 6.0, 6.0])
        res = validate_no_harm(freq, ids, c, c, _cut(), _cut(), target_db=np.full(freq.size, 0.0))
        assert res.status is NoHarmStatus.SAFE, res.reason
        assert res.max_position_dev_increase_db <= 0.0


class TestB3NoHighBoost:
    def test_no_boost_above_limit_but_cut_allowed(self):
        freq = np.geomspace(200.0, 20000.0, 400)
        target = np.zeros(freq.size)
        spl = np.zeros(freq.size)
        spl[freq > 10000] = -8.0                       # HF-Abfall -> wuerde Boost verlangen
        spl[(freq > 7000) & (freq < 8000)] = 6.0      # Peak -> Cut erlaubt
        props = propose_broadband_correction(freq, spl, target)
        boosts = [p.filter for p in props if p.filter.gain_db > 0]
        cuts = [p.filter for p in props if p.filter.gain_db < 0]
        assert all(f.fc <= DEFAULT_MAX_BOOST_FC_HZ for f in boosts)
        assert any(f.fc > DEFAULT_MAX_BOOST_FC_HZ for f in cuts)

    def test_skipped_candidates_do_not_consume_filter_budget(self):
        freq = np.geomspace(200.0, 20000.0, 400)
        target = np.zeros(freq.size)
        spl = np.zeros(freq.size)
        spl[freq > 6000] = -10.0  # grosse, aber verbotene Boost-Kandidaten
        for f0 in (300.0, 600.0, 1200.0):
            spl[np.abs(np.log2(freq / f0)) < 0.05] = 4.0
        props = propose_broadband_correction(freq, spl, target, max_filters=3)
        assert len(props) == 3


class TestB4QWithinOneOctave:
    def test_very_broad_peak_has_no_q(self):
        freq = np.geomspace(20.0, 20000.0, 2000)
        spl = 10.0 - 2.0 * np.abs(np.log2(freq / 60.0))  # -3 dB erst 1,5 Oktaven daneben
        cands = find_peak_candidates(freq, spl, band_hz=(20.0, 200.0), prominence_db=0.5)
        assert cands and all(c.q_factor is None for c in cands)

    def test_normal_resonance_keeps_q(self):
        freq = np.geomspace(20.0, 200.0, 2000)
        spl = 10.0 * np.exp(-0.5 * (np.log2(freq / 60.0) / 0.05) ** 2)
        cands = find_peak_candidates(freq, spl)
        assert len(cands) == 1 and cands[0].q_factor is not None and cands[0].q_factor > 2


class TestB8ChanceLevel:
    def test_chance_presence_is_covered_share_of_band(self):
        from spatial_analyzer.etc import chance_presence

        # 4 Hz Fenster um einen Peak in 100 Hz Band = 4 %; zwei Positionen: 4 % und 0 %
        assert chance_presence([[50.0], []], (0.0, 100.0), 2.0) == pytest.approx(0.02)

    def test_overlapping_windows_are_not_counted_twice(self):
        from spatial_analyzer.etc import chance_presence

        assert chance_presence([[50.0, 51.0]], (0.0, 100.0), 2.0) == pytest.approx(0.05)

    def test_dense_peaks_make_consistency_unclassified(self):
        # 7 von 7 Positionen treffen, aber Zufall traefe 87 %: P(7/7) = 0,38 > 0,05
        res = classify_bass_dip(60.0, [60.0] * 7, [], n_positions=7, chance_presence_fraction=0.87)
        assert res == "unclassified"

    def test_sparse_peaks_keep_mode_candidate(self):
        res = classify_bass_dip(60.0, [60.0] * 6, [60.0], n_positions=7, chance_presence_fraction=0.2)
        assert res == "mode_candidate"

    def test_without_chance_level_behaviour_unchanged(self):
        assert classify_bass_dip(60.0, [60.0] * 7, [60.0], n_positions=7) == "mode_candidate"

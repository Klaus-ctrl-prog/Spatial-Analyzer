"""Paket A: narrowband_decay_time gegen synthetische Wahrheit (tests/synthetic_rooms.py).

Stand 30.11.2026, vermessen ueber 32-160 Hz, T60 0,15-1,5 s, je 4 Phasen
(Terzfilter, Default-Fitbereich -5..-25 dB):
- B*T60 >= 8: max. Fehler 5,4 %; B*T60 >= 10: max. 2 %.
- 5 <= B*T60 < 8: max. Fehler 10 %.
- B*T60 < 5: Fehler 36-380 %, trotzdem wird ein Wert geliefert (BEFUND 1).
  Beispiel: 40 Hz, T60 0,3 s (typischer Wohnraum) -> B*T60 2,8.

Die als `xfail(strict=True)` markierten Tests beschreiben das gewuenschte
fail-closed-Verhalten. Sie schlagen um, sobald ein Fix das Verhalten
aendert, und muessen dann bewusst angepasst werden. Ein Fix ist ein eigenes
Paket mit eigener Freigabe.
"""

import math

import numpy as np
import pytest

from spatial_analyzer.bass_resonance import narrowband_decay_time
from tests.synthetic_rooms import FS, Mode, axial_mode_amplitude, bt_product, modal_ir

DT = 1.0 / FS
PHASES = (0.0, 0.7, 1.6, 2.5)


def _rel_errors(freq_hz, t60_s, **kwargs):
    errors = []
    for ph in PHASES:
        est = narrowband_decay_time(modal_ir([Mode(freq_hz, t60_s, phase_rad=ph)], **kwargs), DT, freq_hz)
        errors.append(abs(est - t60_s) / t60_s)
    return errors


class TestSingleModeValidRegion:
    @pytest.mark.parametrize(
        "freq_hz,t60_s",
        [(32, 1.5), (40, 1.0), (50, 0.8), (63, 0.6), (80, 0.45), (100, 0.45), (125, 0.3), (160, 0.3)],
    )
    def test_bt_at_least_8_within_6_percent(self, freq_hz, t60_s):
        assert bt_product(freq_hz, t60_s) >= 8.0
        assert max(_rel_errors(freq_hz, t60_s)) <= 0.06

    @pytest.mark.parametrize("freq_hz,t60_s", [(50, 0.45), (40, 0.6), (32, 0.8), (63, 0.45), (100, 0.3)])
    def test_bt_5_to_8_within_10_percent(self, freq_hz, t60_s):
        assert 5.0 <= bt_product(freq_hz, t60_s) < 8.0
        assert max(_rel_errors(freq_hz, t60_s)) <= 0.10

    def test_moderate_broadband_noise_does_not_bias(self):
        assert max(_rel_errors(63, 0.8, noise_rms=0.1, seed=3)) <= 0.06


class TestNegativeControls:
    """Ohne beobachtbaren Abklingvorgang darf kein Wert entstehen."""

    @pytest.mark.parametrize("seed", range(4))
    def test_noise_only_gives_nan(self, seed):
        ir = np.random.default_rng(seed).normal(0.0, 1.0, int(3 * FS))
        assert math.isnan(narrowband_decay_time(ir, DT, 63.0))

    def test_ir_shorter_than_decay_gives_nan(self):
        ir = modal_ir([Mode(63, 1.0)], duration_s=0.4)
        assert math.isnan(narrowband_decay_time(ir, DT, 63.0))


class TestTwoCloseModes:
    def test_unresolved_pair_lies_between_the_two_decays(self):
        # 60/63 Hz, Abstand 3 Hz < Halbwertsbreite 2,2/0,3 s: nicht trennbar.
        # Das Ergebnis ist eine Mischung, keine Eigenschaft einer einzelnen Mode.
        ir = modal_ir([Mode(60, 0.6), Mode(63, 0.3)])
        est = narrowband_decay_time(ir, DT, 61.5)
        assert 0.3 <= est <= 0.6 * 1.1


class TestCommonDecayAcrossPositions:
    """Grundlage fuer Paket D: gleiche Mode, positionsabhaengige Amplitude."""

    def test_same_mode_same_decay_despite_amplitude(self):
        length = 5.72
        estimates = []
        for x in (0.5, 1.2, 4.0, 5.3):  # weit weg vom Knoten (L/2); hinten zusaetzlich -12 dB
            amp = abs(axial_mode_amplitude(1, x, length)) * 10 ** (-12 / 20 * (x > 3))
            ir = modal_ir([Mode(30.0, 1.5, amplitude=amp)], noise_rms=1e-7)
            estimates.append(narrowband_decay_time(ir, DT, 30.0))
        assert max(estimates) / min(estimates) - 1.0 <= 0.03
        assert all(abs(e - 1.5) / 1.5 <= 0.05 for e in estimates)


class TestKnownFindings:
    @pytest.mark.xfail(strict=True, reason="BEFUND 1: B*T60 < 5 liefert verzerrte Werte statt NaN")
    @pytest.mark.parametrize("freq_hz,t60_s", [(40, 0.3), (63, 0.2), (32, 0.45)])
    def test_low_bt_is_fail_closed(self, freq_hz, t60_s):
        assert bt_product(freq_hz, t60_s) < 5.0
        for ph in PHASES:
            est = narrowband_decay_time(modal_ir([Mode(freq_hz, t60_s, phase_rad=ph)]), DT, freq_hz)
            assert math.isnan(est) or abs(est - t60_s) / t60_s <= 0.10

    @pytest.mark.xfail(strict=True, reason="BEFUND 2: im Druckknoten wird die Nachbarmode gemessen")
    def test_node_position_is_fail_closed(self):
        # Zielmode 63 Hz (T60 0,8 s) fast ausgeloescht, Nachbarmode 72 Hz (T60 0,4 s) stark.
        ir = modal_ir([Mode(63, 0.8, amplitude=0.01), Mode(72, 0.4, phase_rad=1.0)])
        est = narrowband_decay_time(ir, DT, 63.0)
        assert math.isnan(est) or abs(est - 0.8) / 0.8 <= 0.10

    @pytest.mark.xfail(strict=True, reason="BEFUND 3: Schwebung mit Nachbarmode verfaelscht ohne Warnung")
    def test_beating_with_neighbour_is_fail_closed(self):
        ir = modal_ir([Mode(63, 0.8, amplitude=0.3), Mode(72, 0.4, phase_rad=1.0)])
        est = narrowband_decay_time(ir, DT, 63.0)
        assert math.isnan(est) or abs(est - 0.8) / 0.8 <= 0.10

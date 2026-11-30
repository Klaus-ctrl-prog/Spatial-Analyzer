"""Paket A: narrowband_decay_time gegen synthetische Wahrheit (tests/synthetic_rooms.py).

Stand 30.11.2026, dicht vermessen (B*T60 4,8-14 in Schritten von 0,1;
32/50/63/100/160 Hz; je 4 Phasen; Terzfilter, Fitbereich -5..-25 dB).
Maximaler relativer Fehler ab der jeweiligen Grenze:
- B*T60 >= 10: 2,0 %   (Testtoleranz 3 %)
- B*T60 >= 8:  6,5 %   (Testtoleranz 8 %)
- B*T60 >= 5,2: 9,9 %  (Testtoleranz 12 %)
- B*T60 = 5,0: 12,8 %; darunter springt der Fehler auf rund -40 %.

BEFUND 1 (B*T60 < 5): Der Schaetzer liefert trotzdem einen Wert. Der Fehler
wechselt das Vorzeichen: Bei B*T60 3-5 wird um rund 40 % UNTERschaetzt (Fit
in der Hauptkeule des nullphasigen sosfiltfilt-Kerns), bei B*T60 < 2 um bis
zu 380 % UEBERschaetzt (es wird das Filter selbst gemessen; Dirac-Boden z. B.
0,79 s bei 32 Hz, 0,40 s bei 63 Hz). Typischer Wohnraum: 40 Hz, T60 0,3 s
-> B*T60 2,8. Ein Fix muss beide Richtungen abdecken.

Die als `xfail(strict=True)` markierten Tests dokumentieren die Grenzen der
ROHEN Terzschaetzung `narrowband_decay_time` (unveraendert). Der Fix ist
`validated_decay_time` (Terz/2/3-Oktav-Abgleich + Mindest-B*T60 der Schaetzung),
die die Pipeline seit 30.11.2026 nutzt; siehe TestValidatedDecayTime unten.
"""

import math

import numpy as np
import pytest

from spatial_analyzer.bass_resonance import narrowband_decay_time, validated_decay_time
from tests.synthetic_rooms import FS, Mode, axial_mode_amplitude, bt_product, modal_ir, third_octave_bandwidth_hz

DT = 1.0 / FS
PHASES = (0.0, 0.7, 1.6, 2.5)


def _t60_for_bt(freq_hz, bt):
    return bt / third_octave_bandwidth_hz(freq_hz)


def _max_rel_error(freq_hz, t60_s, **kwargs):
    errors = []
    for ph in PHASES:
        est = narrowband_decay_time(modal_ir([Mode(freq_hz, t60_s, phase_rad=ph)], **kwargs), DT, freq_hz)
        errors.append(abs(est - t60_s) / t60_s)
    return max(errors)


def _noise_estimate(freq_hz, seed):
    ir = np.random.default_rng(seed).normal(0.0, 1.0, int(3 * FS))
    return narrowband_decay_time(ir, DT, freq_hz)


class TestSingleModeValidRegion:
    """Stuetzpunkte direkt an den Bandgrenzen, nicht nur bequeme Werte."""

    @pytest.mark.parametrize("freq_hz", [32, 63, 160])
    @pytest.mark.parametrize("bt", [10.0, 12.0])
    def test_bt_at_least_10_within_3_percent(self, freq_hz, bt):
        assert _max_rel_error(freq_hz, _t60_for_bt(freq_hz, bt)) <= 0.03

    @pytest.mark.parametrize("freq_hz", [32, 63, 100])
    @pytest.mark.parametrize("bt", [8.0, 9.0])
    def test_bt_at_least_8_within_8_percent(self, freq_hz, bt):
        assert _max_rel_error(freq_hz, _t60_for_bt(freq_hz, bt)) <= 0.08

    @pytest.mark.parametrize("freq_hz", [40, 63, 100])
    @pytest.mark.parametrize("bt", [5.2, 5.5, 6.5, 7.5])
    def test_bt_at_least_5_2_within_12_percent(self, freq_hz, bt):
        assert _max_rel_error(freq_hz, _t60_for_bt(freq_hz, bt)) <= 0.12

    def test_moderate_broadband_noise_does_not_bias(self):
        assert _max_rel_error(63, 0.8, noise_rms=0.1, seed=3) <= 0.06


class TestNegativeControls:
    """Ohne beobachtbaren Abklingvorgang darf kein Wert entstehen."""

    @pytest.mark.parametrize("freq_hz", [63, 100])
    def test_noise_only_gives_nan_in_50_seeds(self, freq_hz):
        assert all(math.isnan(_noise_estimate(freq_hz, s)) for s in range(50))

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
    @pytest.mark.xfail(strict=True, reason="BEFUND 1: B*T60 < 5 liefert verzerrte Werte (-40 %/+380 %) statt NaN")
    @pytest.mark.parametrize("freq_hz,t60_s", [(40, 0.3), (63, 0.2), (32, 0.45), (32, 0.15)])
    def test_low_bt_is_fail_closed(self, freq_hz, t60_s):
        assert bt_product(freq_hz, t60_s) < 5.0
        for ph in PHASES:
            est = narrowband_decay_time(modal_ir([Mode(freq_hz, t60_s, phase_rad=ph)]), DT, freq_hz)
            assert math.isnan(est) or abs(est - t60_s) / t60_s <= 0.10

    @pytest.mark.xfail(
        strict=True,
        reason="BEFUND 2 (neue Anforderung): bei ausgeloeschter Zielmode wird die Abklingzeit "
        "der Nachbarmode als Bandwert geliefert; die Funktion verspricht heute nur einen Bandwert",
    )
    def test_node_position_is_fail_closed(self):
        # Zielmode 63 Hz (T60 0,8 s) fast ausgeloescht, Nachbarmode 72 Hz (T60 0,4 s) stark.
        ir = modal_ir([Mode(63, 0.8, amplitude=0.01), Mode(72, 0.4, phase_rad=1.0)])
        est = narrowband_decay_time(ir, DT, 63.0)
        assert math.isnan(est) or abs(est - 0.8) / 0.8 <= 0.10

    @pytest.mark.xfail(
        strict=True,
        reason="BEFUND 3: Schwebung mit Nachbarmode verfaelscht ohne Warnung "
        "(Amplitude 0,3: +50 %, 0,1: -21 %)",
    )
    def test_beating_with_neighbour_is_fail_closed(self):
        ir = modal_ir([Mode(63, 0.8, amplitude=0.3), Mode(72, 0.4, phase_rad=1.0)])
        est = narrowband_decay_time(ir, DT, 63.0)
        assert math.isnan(est) or abs(est - 0.8) / 0.8 <= 0.10

    @pytest.mark.xfail(
        strict=True,
        reason="BEFUND 4: reines Rauschen ergibt bei 32-50 Hz in ca. 4 % der Faelle eine "
        "Schein-Abklingzeit (~0,2 s, unter dem Filterboden)",
    )
    @pytest.mark.parametrize("freq_hz,seed", [(32, 6), (32, 15), (40, 2), (50, 1)])
    def test_noise_false_alarm_low_bass(self, freq_hz, seed):
        assert math.isnan(_noise_estimate(freq_hz, seed))


class TestValidatedDecayTime:
    """Fix der Befunde 1-4: angenommene Werte sind genau, alles andere ist NaN."""

    @staticmethod
    def _accepted_error(freq_hz, t60_s, phase):
        est = validated_decay_time(modal_ir([Mode(freq_hz, t60_s, phase_rad=phase)]), DT, freq_hz)
        return None if math.isnan(est) else abs(est - t60_s) / t60_s

    @pytest.mark.parametrize("freq_hz", [32, 40, 63, 100, 160])
    def test_dense_sweep_accepted_values_within_10_percent(self, freq_hz):
        for bt in np.arange(1.0, 14.01, 0.2):
            for ph in (0.0, 1.6):
                err = self._accepted_error(freq_hz, _t60_for_bt(freq_hz, bt), ph)
                assert err is None or err <= 0.10, f"B*T60 {bt:.1f}: {err:.1%}"

    @pytest.mark.parametrize("freq_hz", [32, 63, 160])
    @pytest.mark.parametrize("bt", [5.2, 5.5, 6.5, 8.0, 10.0])
    def test_valid_region_is_not_rejected(self, freq_hz, bt):
        for ph in PHASES:
            assert self._accepted_error(freq_hz, _t60_for_bt(freq_hz, bt), ph) is not None

    @pytest.mark.parametrize("freq_hz,t60_s", [(40, 0.3), (63, 0.2), (32, 0.45), (32, 0.15)])
    def test_finding_1_low_bt_rejected(self, freq_hz, t60_s):
        for ph in PHASES:
            est = validated_decay_time(modal_ir([Mode(freq_hz, t60_s, phase_rad=ph)]), DT, freq_hz)
            assert math.isnan(est) or abs(est - t60_s) / t60_s <= 0.10

    @pytest.mark.parametrize("amplitude", [0.01, 0.03, 0.1, 0.3])
    def test_findings_2_3_node_and_beating_rejected(self, amplitude):
        ir = modal_ir([Mode(63, 0.8, amplitude=amplitude), Mode(72, 0.4, phase_rad=1.0)])
        est = validated_decay_time(ir, DT, 63.0)
        assert math.isnan(est) or abs(est - 0.8) / 0.8 <= 0.10

    @pytest.mark.parametrize("freq_hz", [32, 40, 50, 63, 100])
    def test_finding_4_noise_never_gives_value(self, freq_hz):
        for seed in range(50):
            ir = np.random.default_rng(seed).normal(0.0, 1.0, int(3 * FS))
            assert math.isnan(validated_decay_time(ir, DT, freq_hz))

    @pytest.mark.parametrize("neighbour_hz", [75, 80, 85])
    def test_neighbour_outside_third_does_not_reject_correct_value(self, neighbour_hz):
        ir = modal_ir([Mode(63, 0.8), Mode(neighbour_hz, 0.4, phase_rad=1.0)])
        est = validated_decay_time(ir, DT, 63.0)
        assert abs(est - 0.8) / 0.8 <= 0.05

    @pytest.mark.xfail(
        strict=True,
        reason="GRENZE (Review PR #53): laenger abklingende Nachbarmode knapp ausserhalb der Terz "
        "dominiert Terz- und 2/3-Oktav-Filter gleich; falscher Wert (bis ueber +100 %) wird angenommen",
    )
    @pytest.mark.parametrize(
        "freq_hz,t60_s,neighbour_hz,amplitude",
        [(63, 0.8, 63 * 2 ** 0.2, 2.0), (40, 0.6, 34.8, 1.0)],
    )
    def test_longer_decaying_neighbour_is_fail_closed(self, freq_hz, t60_s, neighbour_hz, amplitude):
        ir = modal_ir([Mode(freq_hz, t60_s), Mode(neighbour_hz, 1.2, amplitude=amplitude, phase_rad=1.0)])
        est = validated_decay_time(ir, DT, float(freq_hz))
        assert math.isnan(est) or abs(est - t60_s) / t60_s <= 0.10

    def test_common_decay_across_positions_still_found(self):
        for x in (0.5, 1.2, 4.0, 5.3):
            amp = abs(axial_mode_amplitude(1, x, 5.72))
            est = validated_decay_time(modal_ir([Mode(30.0, 1.5, amplitude=amp)], noise_rms=1e-7), DT, 30.0)
            assert abs(est - 1.5) / 1.5 <= 0.05

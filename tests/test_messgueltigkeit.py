"""Messgueltigkeit an den Grenzen REW-Abruf / Validierung / QC (Review 09.12.2026)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from spatial_analyzer.guided_session import QcThresholds, check_pretrigger_noise
from spatial_analyzer.models import ImpulseResponseData
from spatial_analyzer.rew_client import RewApiError, decode_frequency_response, decode_impulse_response
from spatial_analyzer.rew_import import RewImportError, _resample_channel
from spatial_analyzer.validator import has_errors, validate_input
from tests.test_guided_session import _QcClient, _run_two_steps
from tests.test_rew_client import _b64
from tests.test_validator import _good_positions


def _ir_payload(**overrides):
    payload = {"startTime": -0.01, "sampleInterval": 1 / 48000, "sampleRate": 48000.0, "data": _b64(0.1, 1.0, -0.5)}
    payload.update(overrides)
    return payload


class TestRewDecoding:
    def test_ir_with_nan_sample_is_rejected(self):  # Befund 30
        with pytest.raises(RewApiError, match="NaN/Inf"):
            decode_impulse_response(_ir_payload(data=_b64(0.1, math.nan, 0.2)))

    def test_ir_with_inf_sample_is_rejected(self):
        with pytest.raises(RewApiError, match="NaN/Inf"):
            decode_impulse_response(_ir_payload(data=_b64(0.1, math.inf, 0.2)))

    def test_inconsistent_time_base_is_rejected(self):  # Befund 40
        with pytest.raises(RewApiError, match="passen nicht zusammen"):
            decode_impulse_response(_ir_payload(sampleRate=44100.0))

    def test_consistent_time_base_passes(self):
        assert decode_impulse_response(_ir_payload())["sample_rate_hz"] == 48000.0

    def test_magnitude_with_nan_is_rejected(self):  # Befund 38
        with pytest.raises(RewApiError, match="NaN/Inf"):
            decode_frequency_response({"startFreq": 20.0, "ppo": 96, "magnitude": _b64(70.0, math.nan)})


class TestImportPhase:
    def test_nan_phase_blocks_import_when_phase_is_used(self):  # Befund 38
        fr = {
            "freq_hz": np.array([20.0, 40.0, 80.0]),
            "spl_db": np.array([70.0, 71.0, 72.0]),
            "phase_deg": np.array([0.0, math.nan, 10.0]),
            "smoothing": None,
        }
        with pytest.raises(RewImportError, match="Phase enthaelt NaN/Inf"):
            _resample_channel(fr, "P01_L", with_phase=True)


class TestValidator:
    @pytest.mark.parametrize("bad", [math.nan, math.inf])
    def test_room_dimensions_non_finite_is_error(self, bad):  # Befund 37
        issues = validate_input({"room_dimensions_m": [5.72, bad, 2.40], "positions": _good_positions(n_wander=8)})
        assert any(i.path == "room_dimensions_m" and "NaN/Inf" in i.message for i in issues)

    def _first_channel(self, data):
        position = data["positions"][0]
        key = next(k for k, v in position.items() if isinstance(v, dict) and "freq_hz" in v)
        return position[key]

    def test_ir_samples_non_finite_is_error(self):  # Befund 30
        data = {"room_dimensions_m": [5.72, 3.72, 2.40], "positions": _good_positions(n_wander=8)}
        self._first_channel(data)["impulse_response"] = {"samples": [0.0, 1.0, math.nan], "sample_interval_s": 1e-4}
        issues = validate_input(data)
        assert has_errors(issues)
        assert any(i.path.endswith("impulse_response.samples") and "NaN/Inf" in i.message for i in issues)

    def test_phase_non_finite_is_error(self):  # Befund 38
        data = {"room_dimensions_m": [5.72, 3.72, 2.40], "positions": _good_positions(n_wander=8)}
        channel = self._first_channel(data)
        channel["phase_deg"] = [0.0] * len(channel["freq_hz"])
        channel["phase_deg"][1] = math.nan
        issues = validate_input(data)
        assert any(i.path.endswith("phase_deg") and "NaN/Inf" in i.message for i in issues)

    def test_model_rejects_non_finite_ir(self):  # Befund 30
        with pytest.raises(ValueError, match="NaN/Inf"):
            ImpulseResponseData(samples=np.array([0.0, math.nan]), sample_interval_s=1e-4)


class TestSessionQc:
    def test_exact_zero_pretrigger_is_warning(self):  # Befund 22
        samples = np.zeros(1000)
        samples[500] = 1.0
        finding = check_pretrigger_noise(samples, QcThresholds())
        assert finding.severity == "warning"
        assert "exakt 0" in finding.message

    @pytest.mark.real_discard_prompt
    @pytest.mark.parametrize("method", ["get_frequency_response", "get_impulse_response"])
    def test_fetch_error_asks_instead_of_silently_completing(self, tmp_path, method):  # Befund 23/26
        client = _QcClient()

        def fail(uuid):
            raise RewApiError("Timeout")

        setattr(client, method, fail)
        manifest, out = _run_two_steps(tmp_path, client, iter(["", "w", "q"]))
        assert manifest.entries == []
        assert any("nicht abrufbar (Timeout)" in line for line in out)
        assert any("Messung verworfen" in line for line in out)

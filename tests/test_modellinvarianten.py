"""Befunde #42-#45 (09.12.2026): Invarianten im Modell und im REW-Decoder selbst,
nicht nur im JSON-Validator davor."""

from __future__ import annotations

import base64

import numpy as np
import pytest

from spatial_analyzer.models import FrequencyGrid, Measurement, RoomModel
from spatial_analyzer.rew_client import RewApiError, decode_frequency_response
from spatial_analyzer.rew_import import RewImportError, build_pipeline_input
from tests.test_messbedingungen import _WindowClient
from tests.test_rew_import import _lr_entries, _manifest

BAD = [float("nan"), float("inf"), float("-inf")]


def _b64(values) -> str:
    return base64.b64encode(np.asarray(values, dtype=">f4").tobytes()).decode("ascii")


class TestWindowSignatureRequired:  # Befund 43
    @pytest.mark.parametrize("missing", ["leftWindowType", "rightWindowWidthms"])
    def test_incomplete_window_provenance_blocks(self, missing):
        class _Incomplete(_WindowClient):
            def get_ir_windows(self, uuid):
                out = super().get_ir_windows(uuid)
                del out["raw"][missing]
                return out

        with pytest.raises(RewImportError, match="Fensterung unvollstaendig"):
            build_pipeline_input(_manifest(_lr_entries()), _Incomplete({}))


def _grid(n: int = 4) -> FrequencyGrid:
    return FrequencyGrid(np.array([20.0, 40.0, 80.0, 160.0][:n]))


class TestMeasurementFinite:  # Befund 44
    @pytest.mark.parametrize("bad", BAD)
    def test_spl_rejected(self, bad):
        with pytest.raises(ValueError, match="spl_db enthaelt NaN/Inf"):
            Measurement("u", "l", "P01", _grid(), np.array([80.0, bad, 80.0, 80.0]))

    @pytest.mark.parametrize("field", ["phase_deg", "unwrapped_phase_deg", "group_delay_s"])
    def test_optional_arrays_rejected(self, field):
        arr = np.array([0.0, 1.0, float("nan"), 0.0])
        with pytest.raises(ValueError, match=f"{field} enthaelt NaN/Inf"):
            Measurement("u", "l", "P01", _grid(), np.full(4, 80.0), **{field: arr})

    def test_finite_values_accepted(self):
        m = Measurement("u", "l", "P01", _grid(), np.full(4, 80.0), phase_deg=np.zeros(4))
        assert m.phase_deg is not None


class TestRoomModelFinite:  # Befund 45
    @pytest.mark.parametrize("bad", BAD + [0.0, -1.0])
    @pytest.mark.parametrize("field", ["length_m", "width_m", "height_m", "speed_of_sound_m_s"])
    def test_invalid_values_rejected(self, field, bad):
        kwargs = {"length_m": 5.0, "width_m": 4.0, "height_m": 2.5, field: bad}
        with pytest.raises(ValueError, match=field):
            RoomModel(**kwargs)

    def test_default_speed_accepted(self):
        assert RoomModel(5.0, 4.0, 2.5).axial_mode_candidates(1)["length_1"] > 0


class TestDecoderPhaseFinite:  # Befund 42
    def _payload(self, phase):
        return {"magnitude": _b64([80.0, 80.0, 80.0]), "phase": _b64(phase), "startFreq": 20.0, "ppo": 48}

    @pytest.mark.parametrize("bad", BAD)
    def test_non_finite_phase_rejected(self, bad):
        with pytest.raises(RewApiError, match="'phase' enthaelt NaN/Inf"):
            decode_frequency_response(self._payload([0.0, bad, 0.0]))

    def test_finite_phase_accepted(self):
        out = decode_frequency_response(self._payload([0.0, 90.0, -90.0]))
        assert out["phase_deg"] is not None and len(out["phase_deg"]) == 3

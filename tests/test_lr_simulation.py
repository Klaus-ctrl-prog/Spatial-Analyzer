"""Simulierte Block-3-Messungen (Rev. 49, Issue #147): Import B_L/B_R/B_LR ->
Pipeline -> Summenpruefung -> Bericht, ohne Hardware.

Die Faelle setzen `timing_qc.status = "OK"` kuenstlich im Manifest. Das ersetzt
KEINE reale Timing-Freigabe: `determine_timing_qc` liefert fuer echte Manifeste
weiterhin INCONCLUSIVE, bis ein Beleg vorliegt (timing_probe).
"""

import json

import numpy as np
import pytest

from spatial_analyzer.pipeline import run_pipeline
from spatial_analyzer.rew_import import RewImportError, build_pipeline_input, import_from_manifest
from tests.test_rew_import import TIMING_OK, FakeRewClient, _manifest

POSITIONS = ("P01", "P02", "P03", "P04")
T_E0_DB = 0.5  # Arbeitswert nur fuer die Simulation


def _aba_entry(position, state, channel):
    return {
        "measurement_name": f"ABA_{state}_{channel}_{position}",
        "position_id": position,
        "channel": channel,
        "aba_state": state,
        "uuid": f"{state}-{channel}-{position}",
        "status": "completed",
        "notes_text": f"Block: 3\nKanal: {channel}",
    }


def _block3_entries():
    entries = []
    for p in POSITIONS:
        entries.append(_aba_entry(p, "A1", "L"))
        entries.append(_aba_entry(p, "B", "L"))
        entries.append(_aba_entry(p, "B", "R"))
        if p == "P01":
            entries.append(_aba_entry(p, "B", "LR"))
        entries.append(_aba_entry(p, "A2", "L"))
    return entries


class Block3Client(FakeRewClient):
    """L und R mit verschiedenen Pegeln und Laufzeiten; B_LR als komplexe Summe.

    `lr_level_db` verstimmt den Pegel von B_LR (z. B. Limiter), `lr_extra_delay_s`
    verschiebt R in der Summe (z. B. Timing-/Phasenfehler)."""

    DELAY = {"L": 2.0e-3, "R": 2.6e-3}

    def __init__(self, lr_level_db=0.0, lr_extra_delay_s=0.0):
        super().__init__()
        self.lr_level_db = lr_level_db
        self.lr_extra_delay_s = lr_extra_delay_s

    def _channel(self, freq, channel, position, extra_delay=0.0):
        seed = sum(map(ord, position)) + (0 if channel == "L" else 7)
        spl = 75.0 + 3.0 * np.sin(freq / 37.0 + seed) + 6.0 * np.exp(-(((freq - 46.0) / 4.0) ** 2))
        if channel == "R":
            spl = spl - 1.5
        amp = 10 ** (spl / 20.0)
        return amp * np.exp(-2j * np.pi * freq * (self.DELAY[channel] + extra_delay))

    def get_frequency_response(self, uuid):
        _state, channel, position = uuid.split("-")
        freq = self.start_hz + np.arange(8000) * 0.5
        if channel == "LR":
            h = self._channel(freq, "L", position) + self._channel(freq, "R", position, self.lr_extra_delay_s)
            h = h * 10 ** (self.lr_level_db / 20.0)
        else:
            h = self._channel(freq, channel, position)
        spl = 20.0 * np.log10(np.abs(h))
        phase = np.degrees(np.angle(h))
        return {"freq_hz": freq, "spl_db": spl, "phase_deg": phase, "smoothing": "None", "unit": "SPL"}


def _run(tmp_path, client, timing_ok=True, t_e0=T_E0_DB):
    manifest = _manifest(_block3_entries(), **(TIMING_OK if timing_ok else {}))
    mpath = tmp_path / "session_manifest.json"
    mpath.write_text(json.dumps(manifest), encoding="utf-8")
    inp = tmp_path / "input.json"
    data = import_from_manifest(mpath, inp, client, (5.72, 3.72, 2.40), aba_state="B", t_e0_db=t_e0)
    report = run_pipeline(inp, tmp_path / "out")
    return data, report


def test_mapping_b_channels_and_lr_only_at_reference(tmp_path):
    data, _ = _run(tmp_path, Block3Client())
    ref = data["positions"][0]
    assert ref["id"] == "sofa_mitte" and set(ref) >= {"l", "r", "lr"}
    assert all("lr" not in p for p in data["positions"][1:])
    assert len(data["positions"]) == len(POSITIONS)
    used = {m["uuid"] for m in data["provenance"]["measurements"]}
    assert not any(u.startswith(("A1-", "A2-")) for u in used)  # A1/A2 nur fuer Drift
    assert data["provenance"]["aba_state"] == "B"


def test_case1_consistent_data_passes(tmp_path):
    _, report = _run(tmp_path, Block3Client())
    check = report.lr_sum_check
    assert check["status"] == "BESTANDEN", check
    assert check["band_hz"] == [30.0, 150.0]
    assert check["max_abs_diff_db"] < 0.1
    html = (tmp_path / "out" / "report.html").read_text(encoding="utf-8")
    assert "Status: BESTANDEN" in html


@pytest.mark.parametrize(
    "kwargs",
    [
        {"lr_level_db": -2.0},  # z. B. Limiter greift nur bei L+R
        {"lr_extra_delay_s": 1.0e-3},  # Phasen-/Timingfehler zwischen L und R
    ],
    ids=["pegel", "phase"],
)
def test_case2_level_or_phase_deviation_fails(tmp_path, kwargs):
    _, report = _run(tmp_path, Block3Client(**kwargs))
    check = report.lr_sum_check
    assert check["status"] == "NICHT_BESTANDEN", check
    assert check["max_abs_diff_db"] > T_E0_DB
    assert "NICHT BEWERTBAR" in check["grund"]
    report_json = json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8"))
    assert report_json["konsistenzpruefung"]["lr_summe"]["status"] == "NICHT_BESTANDEN"


def test_case3_without_timing_proof_check_is_skipped(tmp_path):
    data, report = _run(tmp_path, Block3Client(lr_level_db=-2.0), timing_ok=False)
    assert data["provenance"]["phase_imported"] is False
    check = report.lr_sum_check
    assert check["status"] == "UEBERSPRUNGEN"
    assert "NICHT BEWERTBAR" in check["grund"]
    html = (tmp_path / "out" / "report.html").read_text(encoding="utf-8")
    assert "Status: UEBERSPRUNGEN" in html


def test_without_t_e0_no_verdict(tmp_path):
    _, report = _run(tmp_path, Block3Client(lr_level_db=-2.0), t_e0=None)
    assert report.lr_sum_check["status"] == "OFFEN"


def test_lr_outside_reference_is_rejected():
    entries = _block3_entries() + [_aba_entry("P02", "B", "LR")]
    with pytest.raises(RewImportError, match="nur an P01"):
        build_pipeline_input(_manifest(entries, **TIMING_OK), Block3Client(), aba_state="B")


def test_default_import_still_ignores_block3(tmp_path):
    with pytest.raises(RewImportError, match="nur A-B-A"):
        build_pipeline_input(_manifest(_block3_entries(), **TIMING_OK), Block3Client())


@pytest.mark.parametrize("bad", [True, float("inf"), "0.5", -1.0, 0.0])
def test_invalid_t_e0_never_passes_even_without_validator(bad):
    from spatial_analyzer.pipeline import _lr_verdict

    assert _lr_verdict(0.0, bad)[0] == "OFFEN"


@pytest.mark.parametrize("bad", [True, "x", -0.5, 0, float("nan")])
def test_validator_rejects_invalid_t_e0(bad):
    from spatial_analyzer.validator import validate_input

    issues = validate_input({"positions": [], "lr_check_t_e0_db": bad})
    assert any(i.severity == "error" and i.path == "lr_check_t_e0_db" for i in issues)


def _ref_with_lr(lr_start_hz=15.0, nan_at_hz=None):
    import tempfile
    from pathlib import Path

    tmp = Path(tempfile.mkdtemp())
    data, _ = _run(tmp, Block3Client())
    ref = data["positions"][0]
    lr = ref["lr"]
    freq = np.asarray(lr["freq_hz"])
    spl = np.asarray(lr["spl_db"], dtype=float)
    keep = freq >= lr_start_hz
    if nan_at_hz is not None:
        spl[np.argmin(np.abs(freq - nan_at_hz))] = np.nan
    ref["lr"] = {"freq_hz": freq[keep].tolist(), "spl_db": spl[keep].tolist()}
    return data["positions"]


def test_incomplete_band_coverage_is_skipped():
    from spatial_analyzer.pipeline import _lr_sum_consistency

    with pytest.raises(ValueError, match="deckt das Pruefband"):
        _lr_sum_consistency(_ref_with_lr(lr_start_hz=80.0), T_E0_DB)


def test_nan_in_band_is_skipped_not_passed():
    from spatial_analyzer.pipeline import _lr_sum_consistency

    # NaN in der Quelle lehnt schon interpolate_to_grid ab; beides endet als UEBERSPRUNGEN.
    with pytest.raises(ValueError, match="Luecke|NaN"):
        _lr_sum_consistency(_ref_with_lr(nan_at_hz=60.0), T_E0_DB)

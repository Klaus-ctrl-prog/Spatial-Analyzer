"""The table explains the gate, including gaps and losses below its threshold."""

import json

import numpy as np
import pytest

from spatial_analyzer.biquad_preview import PeakingFilter
from spatial_analyzer.eq_solver import (
    POSITION_CHECK_BANDS_HZ, NoHarmStatus, validate_no_harm,
)
from spatial_analyzer.pipeline import run_pipeline
from spatial_analyzer.position_report import position_html, position_report
from tests.test_pipeline import _write_synthetic_input


def _flat(gain=3.0):
    freq = np.geomspace(20, 20000, 1700)
    responses = np.broadcast_to(10.0 ** (np.array([1., 0., -2.])[:, None] / 20), (3, len(freq)))
    ids = ["c", "a", "b"]
    result = validate_no_harm(
        freq, ids, responses, responses, [],
        [PeakingFilter(type="peq", fc=1000., gain_db=gain, q=0.7)],
        target_db=np.zeros_like(freq),
    )
    return result, [{"id": pid, "l": {}, "r": {}} for pid in reversed(ids)]


@pytest.mark.parametrize("gain, status", [(0.1, NoHarmStatus.SAFE), (3., NoHarmStatus.UNSAFE)])
def test_flat_reference_and_worst_location_match_gate(gain, status):
    result, inputs = _flat(gain)
    assert result.status is status
    actual = position_report(inputs, result)
    all_rows = [(r["delta_db"], p["position_id"], r["output"], r["band"])
                for p in actual for r in p["rows"]]
    assert len(all_rows) == len(set(all_rows)) == 9 * len(POSITION_CHECK_BANDS_HZ)
    assert max(all_rows)[0] == result.max_position_dev_increase_db
    assert (result.max_position_dev_increase_db, result.max_position_dev_increase_id,
            result.max_position_dev_increase_output, result.max_position_dev_increase_band) in all_rows
    for p, expected in zip(actual, (2., 0., 1.), strict=True):
        for row in p["rows"]:
            assert row["before_db"] == pytest.approx(expected, abs=1e-10)
            assert row["points"] > 0 and row["first_hz"] <= row["last_hz"]
            assert row["delta_db"] == row["after_db"] - row["before_db"]
            if row["output"] == "L":
                assert row["after_db"] == pytest.approx(expected, abs=1e-10)
    assert "Anstieg" in actual[1]["summary"]


def test_sum_withheld_missing_data_and_html_escaped():
    result, inputs = _flat()
    inputs.append({"id": "<leer>", "r": {}})
    places = position_report(inputs, result, "Zeitbezug <offen>", ("a", "HO1", "HO1"))
    for row in places[0]["rows"]:
        assert (row["before_db"] is None) == (row["output"] == "L+R")
    assert "bereits" in places[1]["summary"] and places[1]["role"] == "Entwurf"
    assert "fehlt L" in places[3]["summary"]
    assert len(places) == 5 and not places[4]["rows"]
    assert places[4]["role"] == "Kontrolle"
    rendered = position_html(places)
    assert "&lt;leer&gt;" in rendered and "<leer>" not in rendered
    assert "Zeitbezug &lt;offen&gt;" in rendered and "Keine Aussage möglich" in rendered
    assert "unter 0,01 dB" in rendered


def test_no_values_are_invented_on_skipped_preview(tmp_path):
    path = tmp_path / "input.json"
    _write_synthetic_input(path)
    data = json.loads(path.read_bytes())
    del data["positions"][0]["l"]["phase_deg"]
    path.write_text(json.dumps(data), encoding="utf-8")
    out = tmp_path / "out"
    report = run_pipeline(path, out, expected_controls=("HO1",))
    rows = json.loads((out / "report.json").read_bytes())["modellannahmen"]["platzvorschau"]
    assert rows == report.position_preview
    assert len(rows) == 5 and "Phase" in rows[0]["summary"]
    assert all(r["delta_db"] is None and r["reason"] for p in rows for r in p["rows"])
    assert "HO1" in (out / "report.html").read_text(encoding="utf-8")
    assert report.do_no_harm.status is NoHarmStatus.INCONCLUSIVE


def test_partial_coverage_never_fills_unchecked_bands():
    freq = np.geomspace(800, 1200, 80)
    channels = np.ones((3, len(freq)))
    ids = ["1", "2", "3"]
    result = validate_no_harm(
        freq, ids, channels, channels, [],
        [PeakingFilter(type="peq", fc=1000., gain_db=0.1, q=1.)],
        target_db=np.zeros_like(freq),
    )
    rows = position_report([{"id": pid, "l": {}, "r": {}} for pid in ids], result)[0]["rows"]
    known = [r for r in rows if r["delta_db"] is not None]
    assert len(known) == 3
    for r in known:
        assert r["band"] == "707-1414 Hz"
        assert (r["first_hz"], r["last_hz"]) == pytest.approx((800., 1200.))
    assert all("Gitterpunkte" in r["reason"] for r in rows if r["delta_db"] is None)

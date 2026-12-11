"""#155: Warnung bei unzureichender raeumlicher Abdeckung (nur Kennzeichnung)."""

import dataclasses
import json
import math

import pytest

from spatial_analyzer import spatial_coverage as sc
from spatial_analyzer.pipeline import run_pipeline
from spatial_analyzer.rew_import import RewImportError, apply_coordinates
from spatial_analyzer.validator import validate_input
from tests.test_pipeline import _synthetic_position


def _positions(coords):
    out = [_synthetic_position("sofa_mitte", with_ir=True)] + [
        _synthetic_position(f"p{i}") for i in range(len(coords) - 1)
    ]
    for p, c in zip(out, coords):
        if c is not None:
            p["position_m"] = c
    return out


def test_grenzfrequenz_ist_c_durch_2d():
    pos = [
        {"id": "a", "position_m": [0, 0, 1]},
        {"id": "b", "position_m": [1.2, 0, 1]},
        {"id": "c", "position_m": [0.5, 0.5, 1]},
    ]
    cov = sc.coverage(["a", "b", "c"], pos)
    assert cov["status"] == "GEPRUEFT"
    assert cov["ausdehnung_m"] == pytest.approx(1.2)
    assert cov["f_grenze_hz"] == pytest.approx(343.0 / 2.4)
    assert sc.finding_status(100.0, cov) == sc.STATUS_UNTER
    assert sc.finding_status(150.0, cov) == sc.STATUS_UEBER


def test_ohne_koordinaten_nicht_pruefbar():
    pos = [{"id": "a", "position_m": [0, 0, 1]}, {"id": "b"}]
    cov = sc.coverage(["a", "b"], pos)
    assert cov["status"] == sc.STATUS_NICHT_PRUEFBAR
    assert sc.finding_status(50.0, cov) == sc.STATUS_NICHT_PRUEFBAR


def test_identische_positionen_alles_unter_grenze():
    pos = [{"id": "a", "position_m": [1, 1, 1]}, {"id": "b", "position_m": [1, 1, 1]}]
    cov = sc.coverage(["a", "b"], pos)
    assert cov["f_grenze_hz"] is None
    assert sc.finding_status(190.0, cov) == sc.STATUS_UNTER


@pytest.mark.parametrize(
    "bad", [[0, 0], [0, 0, math.nan], [0, "1", 2], [True, 0, 0], "0,0,0", None]
)
def test_validator_lehnt_ungueltige_koordinaten_ab(bad):
    data = {"positions": _positions([[0, 0, 1], [1, 0, 1]])}
    data["positions"][1]["position_m"] = bad
    issues = validate_input(json.loads(json.dumps(data, allow_nan=True)))
    assert any(i.severity == "error" and i.path.endswith("position_m") for i in issues)


def _run(tmp_path, coords):
    tmp_path.mkdir(parents=True, exist_ok=True)
    inp = tmp_path / "in.json"
    inp.write_text(
        json.dumps({"room_dimensions_m": [5.72, 3.72, 2.40], "positions": _positions(coords)}),
        encoding="utf-8",
    )
    return run_pipeline(inp, tmp_path / "out")


def test_haufen_warnt_verteilt_nicht(tmp_path):
    # 60-Hz-Peak (synthetisch, an allen Positionen). Haufen D = 0.6 m -> f_D = 286 Hz.
    haufen = _run(tmp_path / "h", [[0, 0, 1], [0.3, 0, 1], [0, 0.3, 1], [0.6, 0, 1]])
    assert haufen.bass_findings_l and all(
        f.abdeckung == sc.STATUS_UNTER for f in haufen.bass_findings_l
    )
    assert any("Raeumliche Abdeckung (#155)" in n for n in haufen.notes)
    # Verteilt D = 4.3 m -> f_D = 40 Hz, Peak bei 60 Hz liegt darueber.
    verteilt = _run(tmp_path / "v", [[0, 0, 1], [3, 0, 1], [0, 3, 1], [3, 3, 1]])
    assert verteilt.bass_findings_l and all(
        f.abdeckung == sc.STATUS_UEBER for f in verteilt.bass_findings_l
    )


def test_befunde_bleiben_unveraendert(tmp_path):
    ohne = _run(tmp_path / "o", [None, None, None, None])
    mit = _run(tmp_path / "m", [[0, 0, 1], [0.3, 0, 1], [0, 0.3, 1], [0.6, 0, 1]])
    strip = lambda fs: [dataclasses.replace(f, abdeckung=None) for f in fs]  # noqa: E731
    assert strip(ohne.bass_findings_l) == strip(mit.bass_findings_l)
    assert strip(ohne.bass_findings_r) == strip(mit.bass_findings_r)
    assert all(f.abdeckung == sc.STATUS_NICHT_PRUEFBAR for f in ohne.bass_findings_l)
    d = json.loads((tmp_path / "m" / "out" / "report.json").read_text(encoding="utf-8"))
    assert d["diagnose_bass"]["raeumliche_abdeckung"]["l"]["status"] == "GEPRUEFT"
    assert d["diagnose_bass"]["befunde_l"][0]["abdeckung"] == sc.STATUS_UNTER


def _result():
    return {"positions": [{"id": "sofa_mitte"}, {"id": "P02"}], "provenance": {}}


def test_koordinaten_import_alias_und_fehlende():
    r = _result()
    apply_coordinates(r, {"P01": [0, 0, 1]})
    assert r["positions"][0]["position_m"] == [0.0, 0.0, 1.0]
    assert r["provenance"]["koordinaten_fehlen"] == ["P02"]


@pytest.mark.parametrize(
    "coords", [{"P99": [0, 0, 1]}, {"P02": [0, 0]}, {"P02": [0, 0, math.inf]}, [[0, 0, 1]]]
)
def test_koordinaten_import_sperrt_bei_fehlern(coords):
    with pytest.raises(RewImportError):
        apply_coordinates(_result(), coords)

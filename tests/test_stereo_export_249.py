"""#249: gleiche Kanalbalance und dieselben Filter bis zur Datei."""
import json

import pytest

from spatial_analyzer import pipeline
from spatial_analyzer.apo_export import build_apo_text
from spatial_analyzer.biquad_preview import PeakingFilter
from spatial_analyzer.eq_solver import EqProposal
from spatial_analyzer.exporters import BLOCKED_PROFILE_KEY, auto_preamp_db
from spatial_analyzer.filter_digest import filters_digest
from tests.release_fixture import valid_provenance
from tests.test_g1_freigabe import _data, _run


@pytest.mark.parametrize("side, blocked", [("R", False), ("L", False), ("R", True)])
def test_stereo_export_uses_checked_filters_and_common_preamp(tmp_path, monkeypatch, side, blocked):
    data = _data(0.0, coarse=False)
    for pos in data["positions"]:
        channel = pos[side.lower()]
        channel["spl_db"] = [150 - level for level in channel["spl_db"]]
    data["provenance"] = valid_provenance(data["positions"])
    if blocked:
        del data["provenance"]

    raw = PeakingFilter("peq", 700.1234, 1.9539, 1.23456)
    rounded = PeakingFilter("peq", 700.12, 1.95, 1.235)
    proposals = iter([[EqProposal(raw, "Test")] if ch == side else [] for ch in "LR"])
    monkeypatch.setattr(pipeline, "propose_consensus_broadband_correction", lambda *a, **k: next(proposals))
    report, profile, rew_l = _run(tmp_path, data)
    out = tmp_path / "out"
    rew_r = (out / "rew_eq_R.txt").read_text(encoding="utf-8")
    doc = json.loads((out / "filter_export_kef.json").read_bytes())
    apo = build_apo_text(doc, allow_unreleased=blocked)

    assert (BLOCKED_PROFILE_KEY in profile) == blocked
    preamp = auto_preamp_db([rounded], [])
    assert preamp < 0 and preamp != auto_preamp_db([raw], [])
    assert profile["preamp_db"] == preamp
    for text in (rew_l, rew_r, apo):
        active = [line for line in text.splitlines() if line.startswith("Preamp:")]
        assert active == [f"Preamp: {0.0 if blocked else preamp:.2f} dB"]
        if blocked:
            assert f"# berechneter Preamp (nicht aktiv): {preamp:.2f} dB" in text
    state = "OFF" if blocked else "ON"
    line = f"Filter 1: {state} PK Fc 700.12 Hz Gain 1.95 dB Q 1.235"
    assert line in apo.splitlines()
    for ch, text in zip("LR", (rew_l, rew_r)):
        assert [s for s in text.splitlines() if s.startswith("Filter ")] == ([line] if ch == side else [])
        filters = profile["channels"][ch]["filters"]
        assert filters == ([dict(type="peq", fc=700.12, gain_db=1.95, q=1.235)] if ch == side else [])
    if not blocked:
        assert report.do_no_harm.checked_filters_sha256 == filters_digest(doc["filters"])
        assert doc["filters"]["eq_proposals_" + side.lower()][0]["fc_hz"] == 700.12

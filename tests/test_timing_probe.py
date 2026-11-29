"""Tests fuer den Belegsammler Timing-Referenz (timing_probe)."""

from __future__ import annotations

import json

from spatial_analyzer import cli, rew_client
from spatial_analyzer.rew_client import RewApiError, RewMeasurementMeta
from spatial_analyzer.timing_probe import build_report, collect_api


class FakeClient:
    def __init__(self, metas, broken=()):
        self.metas = metas  # uuid -> (title, meta-dict)
        self.broken = set(broken)
        self.ir_calls = []

    def list_measurements(self):
        return [RewMeasurementMeta(uuid=u, title=t, is_sweep=True, raw={}) for u, (t, _) in self.metas.items()]

    def get_measurement_meta(self, uuid):
        if uuid in self.broken:
            raise RewApiError("HTTP 500")
        return self.metas[uuid][1]

    def get_impulse_response(self, uuid):
        self.ir_calls.append(uuid)
        return {"timing_reference": "aus IR"}


def test_collect_api_reads_meta_and_falls_back_to_ir():
    client = FakeClient(
        {
            "a": ("P01", {"timingReference": "Keine Timing-Referenz", "timeOfIRStartSeconds": -0.1, "notes": "x"}),
            "b": ("P02", {"cumulativeIRShiftSeconds": 0.0}),
            "c": ("P03", {}),
        },
        broken={"c"},
    )
    rows = collect_api(client)
    assert rows[0]["timing_reference"] == "Keine Timing-Referenz"
    assert rows[0]["api_timing_fields"] == {"timingReference": "Keine Timing-Referenz", "timeOfIRStartSeconds": -0.1}
    assert rows[1]["timing_reference"] == "aus IR" and client.ir_calls == ["b"]
    assert "error" in rows[2]


def _api(uuid, text):
    return {"uuid": uuid, "title": uuid, "timing_reference": text}


def test_report_belegt_when_text_maps_to_true():
    report = build_report(
        [_api("a", "Keine Timing-Referenz"), _api("b", "Akustisch"), _api("c", "Akustisch")],
        {
            "a": {"file": "f", "used_timing_reference": False},
            "b": {"file": "f", "used_timing_reference": True},
            "c": {"file": "f", "used_timing_reference": True},
            "z": {"file": "f", "used_timing_reference": True},
        },
    )
    assert report["verdict"] == "BELEGT"
    assert report["mapping"] == {"Akustisch": [True], "Keine Timing-Referenz": [False]}
    assert report["mdat_without_api"] == ["z"]


def test_report_nicht_belegt_without_true_or_without_mdat():
    assert build_report([_api("a", "Keine")], {"a": {"file": "f", "used_timing_reference": False}})["verdict"] == "NICHT_BELEGT"
    report = build_report([_api("a", "Akustisch")], {})
    assert report["verdict"] == "NICHT_BELEGT"
    assert report["rows"][0]["mdat_used_timing_reference"] is None


def test_report_widerspruch_and_none_flag_ignored():
    report = build_report(
        [_api("a", "X"), _api("b", "X"), _api("c", "Y")],
        {
            "a": {"file": "f", "used_timing_reference": True},
            "b": {"file": "f", "used_timing_reference": False},
            "c": {"file": "f", "used_timing_reference": None},
        },
    )
    assert report["verdict"] == "WIDERSPRUCH"
    assert "Y" not in report["mapping"]


def test_cli_timing_probe_writes_beleg(tmp_path, monkeypatch, capsys):
    fake = FakeClient({"a": ("P01", {"timingReference": "Keine Timing-Referenz"})})
    monkeypatch.setattr(rew_client, "ReadOnlyRewClient", lambda **kwargs: fake)
    out = tmp_path / "beleg.json"
    bad = tmp_path / "kaputt.mdat"
    bad.write_bytes(b"nope")
    assert cli.main(["timing-probe", "--mdat", str(bad), "--out", str(out)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["verdict"] == "NICHT_BELEGT"
    assert len(data["mdat_errors"]) == 1
    assert "NICHT_BELEGT" in capsys.readouterr().out

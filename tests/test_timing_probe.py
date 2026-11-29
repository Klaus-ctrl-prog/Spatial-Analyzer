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


def test_report_unvollstaendig_without_gegenprobe():
    # Befund 1: nur true-Zeilen -> kein BELEGT, auch nicht fuer "Keine ..."
    report = build_report(
        [_api("a", "Keine Timing-Referenz")],
        {"a": {"file": "f", "used_timing_reference": True}},
    )
    assert report["verdict"] == "UNVOLLSTAENDIG"


def test_uuid_matching_is_case_and_brace_insensitive():
    uid = "12345678-1234-5678-1234-567812345678"
    report = build_report(
        [_api("{" + uid.upper() + "}", "An"), _api("b", "Aus")],
        {uid: {"file": "f", "used_timing_reference": True}, "b": {"file": "f", "used_timing_reference": False}},
    )
    assert report["verdict"] == "BELEGT"
    assert report["mdat_without_api"] == []


def test_collect_api_non_dict_meta_and_bad_uuid_do_not_abort():
    class Odd(FakeClient):
        def get_measurement_meta(self, uuid):
            if uuid == "x":
                return ["kein", "dict"]
            if uuid == "y":
                raise ValueError("ungueltige UUID")
            return {"timingReference": "Keine"}

    rows = collect_api(Odd({"x": ("A", None), "y": ("B", None), "z": ("C", None)}))
    assert rows[0]["error"].startswith("TypeError")
    assert rows[1]["error"].startswith("ValueError")
    assert rows[2]["timing_reference"] == "Keine"


def _fake_record(uuid, title, flag):
    from types import SimpleNamespace

    return SimpleNamespace(
        unknown_fields={"rew_measurement": {"uuid": uuid, "title": title, "used_timing_reference": flag}}
    )


def test_collect_mdat_success_skipped_and_duplicate_conflict(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from spatial_analyzer import mdat as mdat_mod
    from spatial_analyzer.timing_probe import collect_mdat

    uid = "12345678-1234-5678-1234-567812345678"
    results = {
        "eins.mdat": SimpleNamespace(
            records=[_fake_record(uid.upper(), "TREF_an", True), _fake_record("ab", "TREF_aus", False)],
            skipped=[("RTA", "keine IR")],
        ),
        "zwei.mdat": SimpleNamespace(records=[_fake_record(uid, "TREF_an", False)], skipped=[]),
    }
    for name in results:
        (tmp_path / name).write_bytes(name.encode())
    monkeypatch.setattr(
        mdat_mod.MdatParser, "parse_bytes_all", lambda self, raw: results[raw.decode()]
    )
    by_uuid, errors = collect_mdat([tmp_path / "eins.mdat"])
    assert by_uuid[uid]["used_timing_reference"] is True
    assert any("uebersprungen" in e and "keine IR" in e for e in errors)

    by_uuid, errors = collect_mdat([tmp_path / "eins.mdat", tmp_path / "zwei.mdat"])
    assert by_uuid[uid]["used_timing_reference"] is None
    assert any("widerspruechlich" in e for e in errors)

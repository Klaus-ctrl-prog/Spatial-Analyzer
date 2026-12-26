"""Check only local integrity evidence. No change to REW requests."""

import json

import pytest

from spatial_analyzer import guided_session as g
from spatial_analyzer import rew_import as ri
from spatial_analyzer.session_integrity import stage
from tests.test_import_153 import (
    SERIAL, _client, _manifest, _proven_entries, _with_identity, _write,
)


@pytest.mark.parametrize("first", [True, False])
def test_pending_import_stays_restricted(tmp_path, first):
    cal_path = tmp_path / "7029991_90deg.txt"
    cal_path.write_text('"Sens Factor =-1.627dB, SERNO: 7029991"\n10.0\t-5.4\n', encoding="utf-8")
    client = _client(cal_path)
    doc = _with_identity(_manifest(_proven_entries(), run_id="r1"), client)
    path = tmp_path / "session_manifest.json"
    side = g.integrity_sidecar_path(path)
    old = {}
    if not first:
        _write(tmp_path, doc)
        old = json.loads(side.read_bytes())
    doc["setup_notes"] = "new"
    raw = json.dumps(doc).encode()
    stage(path, side, old, raw, doc["run_id"], len(doc["entries"]))
    if not first:
        assert ri.manifest_integrity(path, json.loads(path.read_bytes()))["status"] == "UNVERAENDERT"
    path.write_bytes(raw)
    before = side.read_bytes()
    result = ri.import_from_manifest(path, tmp_path / "out.json", client, expected_mic_serial=SERIAL)
    provenance = result["provenance"]
    assert side.read_bytes() == before and path.read_bytes() == raw
    assert provenance["import_status"] == "EINGESCHRAENKT"
    for row in provenance["measurements"]:
        assert row["import_status"] == "EINGESCHRAENKT"
        assert any("unterbrochen" in reason for reason in row["import_gruende"])
    assert provenance["manifest_integritaet"]["status"] == "NICHT_NACHWEISBAR"
    assert "erneut importieren" in provenance["manifest_integritaet"]["grund"]


@pytest.mark.parametrize("key,value", [
    ("run_id", "another"), ("manifest_name", "other"), ("sha256", "wrong"),
    ("n_entries", 1), ("n_entries", False), ("n_entries", 0.0),
])
def test_incomplete_or_foreign_pending_does_not_explain_changes(tmp_path, key, value):
    doc = {"entries": [], "run_id": "r1"}
    path = _write(tmp_path, doc)
    side = g.integrity_sidecar_path(path)
    old = json.loads(side.read_bytes())
    doc["new"] = True
    raw = json.dumps(doc).encode()
    stage(path, side, old, raw, doc["run_id"], 0)
    path.write_bytes(raw)
    record = json.loads(side.read_bytes())
    record["pending"][key] = value
    side.write_text(json.dumps(record), encoding="utf-8")
    result = ri.manifest_integrity(path, doc)
    assert result["status"] == "VERAENDERT"
    assert "unterbrochen" not in result["grund"]


def test_sidecar_cannot_prove_integrity_with_boolean_entry_count(tmp_path):
    doc = {"entries": [], "run_id": "r1"}
    path = _write(tmp_path, doc)
    side = g.integrity_sidecar_path(path)
    record = json.loads(side.read_bytes())
    record["n_entries"] = False
    side.write_text(json.dumps(record), encoding="utf-8")
    assert ri.manifest_integrity(path, doc)["status"] != "UNVERAENDERT"
    side.write_bytes(b"\xff\xff")
    assert ri.manifest_integrity(path, doc)["status"] == "NICHT_NACHWEISBAR"

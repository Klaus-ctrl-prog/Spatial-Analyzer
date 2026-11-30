"""Herkunftsangaben (provenance.py) in import-rew und report.json."""

import hashlib
import json

from spatial_analyzer.pipeline import run_pipeline
from spatial_analyzer.provenance import analyzer_build_info, file_sha256, measurement_provenance
from spatial_analyzer.rew_client import RewApiError
from spatial_analyzer.rew_import import build_pipeline_input, import_from_manifest
from spatial_analyzer.validator import has_errors, validate_file
from tests.test_rew_import import FakeRewClient, _lr_entries, _manifest


class TestMeasurementProvenance:
    def test_maps_rew_fields_and_hashes_readable_cal_file(self, tmp_path):
        cal = tmp_path / "7029991_90deg.txt"
        cal.write_text("20 0.0\n", encoding="utf-8")
        result = measurement_provenance(
            {"rewVersion": "5.40", "sampleRate": 48000, "micCalPath": str(cal), "soundcardCalPath": ""},
            {"leftWindowType": "Tukey"},
        )
        assert result["rew_version"] == "5.40"
        assert result["sample_rate_hz"] == 48000
        assert result["mic_cal_sha256"] == hashlib.sha256(cal.read_bytes()).hexdigest()
        assert result["ir_windows"] == {"leftWindowType": "Tukey"}

    def test_missing_or_invalid_values_become_none_never_guessed(self):
        result = measurement_provenance({"rewVersion": True, "micCalPath": "C:/gibt/es/nicht.txt"}, None)
        assert result["rew_version"] is None
        assert result["sample_rate_hz"] is None
        assert result["mic_cal_path"] == "C:/gibt/es/nicht.txt"
        assert result["mic_cal_sha256"] is None
        assert result["ir_windows"] is None
        assert measurement_provenance(None, None)["rew_version"] is None

    def test_file_sha256_unreadable_is_none(self, tmp_path):
        assert file_sha256(None) is None
        assert file_sha256(tmp_path / "fehlt.json") is None

    def test_build_info_has_version(self):
        info = analyzer_build_info()
        assert info["analyzer_version"]
        assert set(info) == {"analyzer_version", "git_commit", "git_dirty", "python_version"}


class TestImportProvenance:
    def test_one_row_per_imported_measurement(self):
        result = build_pipeline_input(_manifest(_lr_entries()), FakeRewClient())
        prov = result["provenance"]
        assert prov["phase_imported"] is False
        rows = prov["measurements"]
        assert len(rows) == 6
        assert {(r["position_id"], r["channel"]) for r in rows} == {
            (p, c) for p in ("sofa_mitte", "P02", "P03") for c in ("l", "r")
        }
        assert all(r["rew_version"] == "5.40" and r["sample_rate_hz"] == 48000 for r in rows)
        assert all(r["ir_windows"] == {"addFDW": False} for r in rows)

    def test_meta_error_does_not_abort_import(self):
        client = FakeRewClient()
        client.meta_error = RewApiError("REW nicht erreichbar")
        result = build_pipeline_input(_manifest(_lr_entries()), client)
        assert len(result["positions"]) == 3
        assert all(r["rew_version"] is None for r in result["provenance"]["measurements"])

    def test_manifest_hash_written_and_input_still_valid(self, tmp_path):
        manifest_path = tmp_path / "session_manifest.json"
        manifest_path.write_text(json.dumps(_manifest(_lr_entries())), encoding="utf-8")
        out = tmp_path / "input.json"
        import_from_manifest(manifest_path, out, FakeRewClient())
        written = json.loads(out.read_text(encoding="utf-8"))
        assert written["provenance"]["manifest_sha256"] == hashlib.sha256(manifest_path.read_bytes()).hexdigest()
        assert not has_errors(validate_file(out))


class TestReportProvenance:
    def test_report_json_carries_input_hash_and_import_provenance(self, tmp_path):
        manifest_path = tmp_path / "session_manifest.json"
        manifest_path.write_text(json.dumps(_manifest(_lr_entries())), encoding="utf-8")
        input_path = tmp_path / "input.json"
        import_from_manifest(manifest_path, input_path, FakeRewClient(), (5.72, 3.72, 2.40))

        run_pipeline(input_path, tmp_path / "out")
        report = json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8"))
        prov = report["provenance"]
        assert prov["input_file"] == "input.json"
        assert prov["input_sha256"] == hashlib.sha256(input_path.read_bytes()).hexdigest()
        assert prov["analyzer_version"]
        assert prov["input_provenance"]["measurements"][0]["rew_version"] == "5.40"

    def test_input_without_provenance_gives_none(self, tmp_path):
        input_path = tmp_path / "input.json"
        data = build_pipeline_input(_manifest(_lr_entries()), FakeRewClient(), (5.72, 3.72, 2.40))
        del data["provenance"]
        input_path.write_text(json.dumps(data), encoding="utf-8")
        run_pipeline(input_path, tmp_path / "out")
        report = json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8"))
        assert report["provenance"]["input_provenance"] is None

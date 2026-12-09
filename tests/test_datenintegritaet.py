"""Datenintegritaet beim Schreiben (Befunde #19, #28, #33, #35, #36; 09.12.2026)."""

from __future__ import annotations

import hashlib
import json
import os

import pytest

from spatial_analyzer import atomic_io
from spatial_analyzer.atomic_io import atomic_write_text
from spatial_analyzer.guided_session import write_notes_sidecar


class TestAtomicWrite:
    def test_writes_text_and_leaves_no_temp_file(self, tmp_path):
        target = atomic_write_text(tmp_path / "sub" / "a.txt", "Grüße\n")
        assert target.read_text(encoding="utf-8") == "Grüße\n"
        assert [p.name for p in target.parent.iterdir()] == ["a.txt"]

    def test_failed_write_keeps_old_file_and_removes_temp(self, tmp_path, monkeypatch):
        target = tmp_path / "a.txt"
        target.write_text("alt", encoding="utf-8")

        def broken_replace(src, dst):
            raise OSError("Abbruch beim Ersetzen")

        monkeypatch.setattr(atomic_io.os, "replace", broken_replace)
        with pytest.raises(OSError):
            atomic_write_text(target, "neu")
        assert target.read_text(encoding="utf-8") == "alt"
        assert [p.name for p in tmp_path.iterdir()] == ["a.txt"]

    def test_newline_is_kept_when_requested(self, tmp_path):
        target = atomic_write_text(tmp_path / "t.csv", "a,b\r\n1,2\r\n", newline="")
        assert target.read_bytes() == b"a,b\r\n1,2\r\n"


class TestNotesSidecar:  # Befund 28
    def test_sidecar_is_written_atomically(self, tmp_path, monkeypatch):
        calls = []
        original = atomic_io.os.replace

        def spy(src, dst):
            calls.append(os.fspath(dst))
            return original(src, dst)

        monkeypatch.setattr(atomic_io.os, "replace", spy)
        path = write_notes_sidecar(tmp_path / "notes", "P01_L", "Notiz")
        assert path.read_text(encoding="utf-8") == "Notiz"
        assert calls == [os.fspath(path)]


class TestPipelineRunFiles:  # Befunde 35/36
    @pytest.fixture
    def run(self, tmp_path):
        from spatial_analyzer.pipeline import RUN_FILES_NAME, run_pipeline
        from tests.test_rew_import import FakeRewClient, _lr_entries, _manifest
        from spatial_analyzer.rew_import import build_pipeline_input

        data = build_pipeline_input(_manifest(_lr_entries()), FakeRewClient())

        def _run(name, room=None):
            if room is not None:
                data["room_dimensions_m"] = list(room)
            else:
                data.pop("room_dimensions_m", None)
            inp = tmp_path / f"{name}.json"
            inp.write_text(json.dumps(data), encoding="utf-8")
            out = tmp_path / "out"
            report = run_pipeline(inp, out)
            return report, out, json.loads((out / RUN_FILES_NAME).read_text(encoding="utf-8"))

        return _run

    def test_run_files_lists_every_output_with_hash(self, run):
        report, out, listing = run("a")
        assert {"report.json", "report.html", "frequency_table_l.csv", "rew_eq_L.txt"} <= set(listing["files"])
        for name, digest in listing["files"].items():
            assert hashlib.sha256((out / name).read_bytes()).hexdigest() == digest
        assert listing["input_sha256"] == report.provenance["input_sha256"]

    def test_warning_file_exists_exactly_when_not_released(self, run, tmp_path):
        # Veralteter Hinweis aus einem frueheren Lauf liegt schon im Ordner.
        (tmp_path / "out").mkdir()
        (tmp_path / "out" / "NICHT_FREIGEGEBEN.txt").write_text("alt", encoding="utf-8")
        report, out, listing = run("a")
        warning = out / "NICHT_FREIGEGEBEN.txt"
        assert warning.exists() == (not report.do_no_harm.is_released)
        assert ("NICHT_FREIGEGEBEN.txt" in listing["files"]) == warning.exists()
        if warning.exists():
            assert warning.read_text(encoding="utf-8") != "alt"  # in diesem Lauf neu geschrieben

    def test_missing_room_dimensions_is_marked_as_limited(self, run):
        report, _, _ = run("ohne_raum")
        assert any("Eingeschraenkte Analyse" in n for n in report.notes)
        report, _, _ = run("mit_raum", room=(5.72, 3.72, 2.40))
        assert not any("Eingeschraenkte Analyse" in n for n in report.notes)


class TestChainFetchFailures:  # Befund 29
    def test_failed_fetches_are_listed_separately_from_null_values(self, monkeypatch):
        from spatial_analyzer.rew_client import CHAIN_SETTINGS_PATHS, ReadOnlyRewClient, RewApiError

        client = ReadOnlyRewClient()

        def fake_request(path, raw=False):
            if path == CHAIN_SETTINGS_PATHS["asio_device"]:
                raise RewApiError("HTTP 400")
            if path == CHAIN_SETTINGS_PATHS["output_cal"]:
                return None  # REW liefert ausdruecklich keinen Wert
            return "x"

        monkeypatch.setattr(client, "_request", fake_request)
        chain = client.get_chain_settings()
        assert chain["asio_device"] is None and chain["output_cal"] is None
        assert chain["nicht_abrufbar"] == ["asio_device"]

"""Zusaetzliche REW-Lesefelder (API-Recherche 09.12.2026, nur GET)."""

from __future__ import annotations

import pytest

from spatial_analyzer.guided_session import (
    chain_changes,
    chain_notes_lines,
    new_rew_message_findings,
    read_rew_message_keys,
)
from spatial_analyzer.rew_client import CHAIN_SETTINGS_PATHS, ReadOnlyRewClient, RewApiError, RewMeasurementMeta
from tests.test_guided_session import _QcClient, _run_two_steps
from tests.test_rew_client import _b64


def _client_with(monkeypatch, answers):
    client = ReadOnlyRewClient()
    calls = []

    def fake_request(path, raw=False):
        calls.append(path)
        return answers[path]

    monkeypatch.setattr(client, "_request", fake_request)
    return client, calls


class TestClient:
    def test_impulse_response_sends_normalisation_explicitly(self, monkeypatch):
        payload = {"startTime": -0.01, "sampleInterval": 1 / 48000, "sampleRate": 48000.0, "data": _b64(0.5, 1.0)}
        client, calls = _client_with(monkeypatch, {"/measurements/u/impulse-response?normalised=false": payload})
        result = client.get_impulse_response("u", normalised=False)
        assert calls == ["/measurements/u/impulse-response?normalised=false"]
        assert result["normalised"] is False

    def test_default_is_explicitly_normalised(self, monkeypatch):
        payload = {"startTime": -0.01, "sampleInterval": 1 / 48000, "data": _b64(1.0)}
        client, _ = _client_with(monkeypatch, {"/measurements/u/impulse-response?normalised=true": payload})
        assert client.get_impulse_response("u")["normalised"] is True

    def test_rew_messages(self, monkeypatch):
        warning = {"time": "t1", "title": "Input clipped", "message": "x"}
        client, _ = _client_with(monkeypatch, {"/application/warnings": [warning], "/application/errors": []})
        assert client.get_rew_messages() == {"warnings": [warning], "errors": []}

    def test_rew_messages_not_a_list_raises(self, monkeypatch):
        client, _ = _client_with(monkeypatch, {"/application/warnings": {}, "/application/errors": []})
        with pytest.raises(RewApiError):
            client.get_rew_messages()

    def test_selected_uuid(self, monkeypatch):
        client, _ = _client_with(monkeypatch, {"/measurements/selected-uuid": "abc"})
        assert client.get_selected_uuid() == "abc"

    def test_measurement_eq_keeps_only_used_filters(self, monkeypatch):
        filters = [{"index": 1, "type": "None"}, {"index": 2, "type": "PK", "frequency": 28.0}]
        client, _ = _client_with(
            monkeypatch,
            {"/measurements/u/equaliser": {"manufacturer": "Generic", "model": "Generic"},
             "/measurements/u/filters": filters},
        )
        eq = client.get_measurement_eq("u")
        assert eq["equaliser"]["model"] == "Generic"
        assert eq["filters"] == [filters[1]]


class TestChain:
    def test_new_chain_paths(self):
        assert CHAIN_SETTINGS_PATHS["sweep_repetitions"] == "/measure/sweep/repetitions"
        assert CHAIN_SETTINGS_PATHS["timing_tzero_without_reference"] == "/measure/timing/reference/none/tzero"
        assert CHAIN_SETTINGS_PATHS["timing_loopback_cal_merge"] == "/measure/timing/reference/looback-cal/merge"

    def test_repetitions_change_is_reported(self):
        assert chain_changes({"sweep_repetitions": 1}, {"sweep_repetitions": 4}) == ["sweep_repetitions"]

    def test_notes_show_repetitions_and_tzero(self):
        lines = chain_notes_lines({"sweep_repetitions": 1, "timing_tzero_without_reference": "IR Peak"}, None)
        assert "  Wiederholungen: 1, t=0 ohne Referenz: IR Peak" in lines


class _Messages:
    def __init__(self):
        self.warnings = []

    def get_rew_messages(self):
        return {"warnings": list(self.warnings), "errors": []}


class TestMessages:
    def test_only_new_messages_become_findings_once(self):
        client = _Messages()
        client.warnings.append({"time": "t0", "title": "alt", "message": "vorher"})
        seen = read_rew_message_keys(client)
        assert new_rew_message_findings(client, seen) == []
        client.warnings.append({"time": "t1", "title": "Clipping", "message": "Input clipped"})
        findings = new_rew_message_findings(client, seen)
        assert [(f.severity, f.check) for f in findings] == [("warning", "rew_meldung")]
        assert "Clipping - Input clipped" in findings[0].message
        assert new_rew_message_findings(client, seen) == []


class _TwoNewClient(_QcClient):
    """Erster Sweep: zwei neue Messungen (u0, u1); danach je eine weitere."""

    def __init__(self, selected="u1"):
        super().__init__()
        self.selected = selected

    def list_measurements(self):
        self.calls += 1
        n = 0 if self.calls == 1 else self.calls
        return [RewMeasurementMeta(uuid=f"u{i}", title="", is_sweep=True, raw=dict(self.meta)) for i in range(n)]

    def get_selected_uuid(self):
        return self.selected


class TestSession:
    def test_multiple_new_measurements_resolved_by_selection_in_rew(self, tmp_path):
        manifest, out = _run_two_steps(tmp_path, _TwoNewClient(), iter(["", "", "", "q"]))
        first = manifest.entries[0]
        assert first.uuid == "u1"
        assert any(f["check"] == "id_assignment" and "u1" in f["message"] for f in first.qc_findings)

    def test_selection_outside_new_measurements_asks_again(self, tmp_path):
        client = _TwoNewClient(selected="fremd")
        answers = iter(["", "", "w", "q"])
        manifest, out = _run_two_steps(tmp_path, client, answers)
        assert manifest.entries == []
        assert any("gehoert nicht zu den neuen Messungen" in line for line in out)
        assert any("Messung verworfen" in line for line in out)

    @pytest.mark.real_discard_prompt
    def test_new_rew_warning_asks_and_can_discard(self, tmp_path):
        class _WarnClient(_QcClient):
            def get_rew_messages(self):
                # Vor dem ersten Sweep leer, danach meldet REW eine Uebersteuerung.
                warnings = [{"time": "t1", "title": "Clipping", "message": "Input clipped"}] if self.calls > 1 else []
                return {"warnings": warnings, "errors": []}

        manifest, out = _run_two_steps(tmp_path, _WarnClient(), iter(["", "w", "q"]))
        assert manifest.entries == []
        assert any("REW-Warnung: Clipping - Input clipped" in line for line in out)

    def test_rew_eq_lands_in_provenance(self, tmp_path):
        class _EqClient(_QcClient):
            def get_measurement_eq(self, uuid):
                return {"equaliser": {"model": "Generic"}, "filters": []}

        manifest, _ = _run_two_steps(tmp_path, _EqClient(), iter(["", "q"]))
        assert manifest.entries[0].rew_provenance["rew_eq"] == {"equaliser": {"model": "Generic"}, "filters": []}

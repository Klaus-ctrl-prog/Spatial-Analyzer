"""G1 (#233): Gegenproben ohne Verbindung zu REW."""
from types import SimpleNamespace

import pytest

from spatial_analyzer import rew_client as rc
from spatial_analyzer.rew_workspace import RewStepError, RewWorkspace, http_transport
from tests.test_rew_workspace import FakeRew, H, _testprofil

UID = "00000000-0000-4000-8000-000000000001"
TARGET = "/measurements/" + UID
PROCESS = "/measurements/process-measurements"


class Http:
    version = "5.40 Beta 154 API 0.9.9"

    def __init__(self):
        self.calls = []

    def request(self, method, url, allow_redirects, **kwargs):
        assert not allow_redirects
        self.calls.append((method, url))
        data = {"message": self.version} if url.endswith("/version") else []
        return SimpleNamespace(status_code=200, content=b"json", json=lambda: data)


@pytest.fixture
def http(monkeypatch):
    fake = Http()
    monkeypatch.setattr(rc, "local_http_session", lambda: fake)
    return fake


@pytest.mark.parametrize("method,path,body", [
    ("POST", PROCESS, {"processName": "RMS average", "measurementUUIDs": [UID]}),
    ("PUT", TARGET, {"title": "T"}), ("DELETE", TARGET, None),
    ("POST", "/audio/samplerate", 48000), ("GET", "/version", {"command": "x"}),
    ("POST", "/measure/command", {"command": "Start"}),
])
def test_raw_transport_has_no_write_access(http, method, path, body):
    with pytest.raises(rc.RewApiError):
        http_transport(rc.DEFAULT_BASE_URL)(method, path, body)
    assert not http.calls


def test_reads_require_profile_and_version(http):
    client = rc.ReadOnlyRewClient()
    for path in ["/unknown", TARGET + "/rt60", TARGET + "/frequency-response?ppo=96"]:
        with pytest.raises(rc.RewApiError):
            client._request(path)
    assert all(url.endswith("/version") for _, url in http.calls)
    assert client._request("/application/errors") == []
    http.version = "andere Version"
    with pytest.raises(rc.RewApiError, match="Version"):
        client._request("/application/errors")
    assert sum(url.endswith("/application/errors") for _, url in http.calls) == 1


@pytest.mark.parametrize("method,path,body", [
    ("POST", TARGET + "/command", {"command": "Match target"}),
    ("POST", TARGET + "/eq/command", {"command": "Smooth"}),
    ("PUT", TARGET + "/command", {"command": "Smooth"}),
    ("POST", TARGET + "/command", {"command": "Delete"}),
    ("POST", TARGET + "/command", {"command": "Smooth", "parameters": {"measurementIndices": [1]}}),
    ("DELETE", TARGET + "2", None),
])
def test_wrong_combination_blocked(method, path, body):
    grant = rc._Release(rc._Level.S2, UID)
    with pytest.raises(rc.RewApiError):
        rc._permission(method, path, body, grant)
    assert rc._permission("POST", TARGET + "/command", {"command": "Smooth"}, grant) == "uuid:mcmd:Smooth"


@pytest.mark.parametrize("key,ids", [("measurementIndices", [1]), ("measurementUUIDs", ["1"]),
                                      ("measurementUUIDs", ["-1"]), ("measurementUUIDs", [1]),
                                      ("measurementUUIDs", ["../version"])])
def test_process_uuids_only(http, key, ids):
    ws = RewWorkspace(http_transport(rc.DEFAULT_BASE_URL))
    with pytest.raises((ValueError, rc.RewApiError)):
        ws._schreibe(rc._Level.S1, "POST", PROCESS, {"processName": "RMS average", key: ids})
    assert not http.calls
    ws._schreibe(rc._Level.S1, "POST", PROCESS, {"processName": "RMS average", "measurementUUIDs": [UID]})
    assert http.calls[-1] == ("POST", rc.DEFAULT_BASE_URL + PROCESS)


def test_self_issued_grant_never_reaches_http(http):
    with pytest.raises(rc.RewApiError, match="aktive Freigabe"):
        rc._send(http, rc.DEFAULT_BASE_URL, 1, "DELETE", TARGET, None, rc._Release(rc._Level.S2, UID))
    assert not http.calls


def test_s3_denied_even_with_explicit_level(http):
    with pytest.raises(rc.RewApiError, match="S3"):
        rc._send(http, rc.DEFAULT_BASE_URL, 1, "POST", "/measure/command",
                 {"command": "Start"}, rc._Release(rc._Level.S3))
    assert not http.calls


def test_workspace_protects_original_even_with_explicit_s2():
    fake = FakeRew()
    with RewWorkspace(fake, profil=_testprofil()) as ws:
        with pytest.raises(RewStepError):
            ws._schreibe(rc._Level.S2, "DELETE", "/measurements/fremd-1", None, ziel="fremd-1")
        own = ws.import_ir("Sonde", H, 48000)
        ws.loesche(own)
    assert ("DELETE", "/measurements/fremd-1") not in fake.aufrufe
    assert ("DELETE", "/measurements/" + own) in fake.aufrufe


def test_central_denial_prevents_real_http_write(http, monkeypatch):
    transport = http_transport(rc.DEFAULT_BASE_URL)
    ws = RewWorkspace(transport)
    ws._gesichert["/audio/samplerate"] = 44100
    ws._schreibe(rc._Level.S2, "POST", "/audio/samplerate", 48000)
    assert http.calls[-1][0] == "POST"
    http.calls.clear()
    monkeypatch.setattr(rc, "_permission", deny)
    with pytest.raises(rc.RewApiError, match="gesperrt"):
        ws._schreibe(rc._Level.S2, "POST", "/audio/samplerate", 48000)
    assert not http.calls


def deny(*args):
    raise rc.RewApiError("gesperrt")

@pytest.mark.parametrize("alias", ["selected-uuid", "process-result", "process-measurements"])
def test_reserved_endpoints_are_not_measurement_ids(http, alias):
    with pytest.raises(ValueError, match="UUID"):
        rc.ReadOnlyRewClient().get_measurement_meta(alias)
    assert not http.calls


def test_campaign_requires_unique_new_uuid():
    fake = FakeRew()
    with RewWorkspace(fake) as ws:
        fake.messungen["2"] = {"uuid": "later", "title": "foreign"}
        with pytest.raises(RewStepError):
            ws.benenne_kampagnenmessung("later", "Pos1")
        ws.kampagnenbestand()
        with pytest.raises(RewStepError):
            ws.benenne_kampagnenmessung("later", "Pos1")
        ws.kampagnenbestand()
        fake.messungen["3"] = {"uuid": "new", "title": "sweep"}
        ws.benenne_kampagnenmessung("new", "Pos1")
        assert ("PUT", "/measurements/later") not in fake.aufrufe
        assert ("PUT", "/measurements/new") in fake.aufrufe

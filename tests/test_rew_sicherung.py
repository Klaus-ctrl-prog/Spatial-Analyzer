"""G2. Echte b156-Antworten aus den Belegen, Dateiinhalte aus dem synthetischen MDAT-Test."""

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from spatial_analyzer import rew_client as rc
from spatial_analyzer import rew_sicherung as rs
from spatial_analyzer.rew_schnittstelle import BEFEHLSLISTEN
from spatial_analyzer.rew_workspace import RewStepError, RewWorkspace, http_transport
from tests.test_mdat_bytes import _file

BELEGE = Path(__file__).parents[1] / "docs" / "belege"
LIVE = json.loads((BELEGE / "rew_rohdaten_b156_20261219.json").read_bytes())
DATEI = LIVE["sicherung_mdat"]
UID = DATEI["doppelladen"]["nach_load_1"]["1"][1]
BASE = "http://127.0.0.1:4735"


@pytest.fixture
def setup(monkeypatch, tmp_path):
    # b156 ist laut LIVE["schnittstelle"] identisch zu diesem Mitschnitt.
    referenz = json.loads((BELEGE / "rew_schnittstelle_b154_voll_20261219.json").read_bytes())
    monkeypatch.setattr(rs, "ordner", lambda: tmp_path)
    zustand = SimpleNamespace(liste={}, posts=[], ref=referenz, antwort=DATEI["save"])
    daten = {UID: {"ir": rs.ir_digest(np.array([0, .1, 1, -.3, .05], np.float32) * np.float32(100)),
                   "rate": 48000, "start": -.001}}
    zustand.daten = daten

    def request(method, url, **kw):
        pfad = url.removeprefix(BASE)
        code = 200
        if method == "POST":
            assert pfad == "/measurements/command"
            body = kw["json"]
            zustand.posts.append(body["command"])
            if body["command"] == "Save all":
                Path(body["parameters"][0]).write_bytes(_file({"uuid2": UID}))
            else:
                assert body["command"] == "Load"
                zustand.liste = {"1": {"uuid": UID, "title": "OPUS-S1"}}
            code, text = zustand.antwort
            data = json.loads(text)
        elif pfad == "/version":
            data = {"message": LIVE["rew_version"]}
        elif pfad == "/doc.json":
            data = referenz["doc_json"]
        elif pfad in BEFEHLSLISTEN:
            data = referenz["befehlslisten"][pfad]
        elif pfad == "/measurements":
            data = zustand.liste
        elif pfad in ("/application/errors", "/application/warnings"):
            data = []
        else:
            raise rc.RewApiError("Ausfall der ungenutzten Voreinstellung")
        return SimpleNamespace(status_code=code, content=b"json", json=lambda: data)

    t = http_transport(BASE)
    t.session = SimpleNamespace(request=request)
    ws = RewWorkspace(t, max_warten_s=0)
    monkeypatch.setattr(ws, "_fingerabdruecke", lambda: zustand.daten if zustand.liste else {})
    zustand.ws = ws
    return zustand


@pytest.mark.parametrize("pfad", ["/doc.json", *BEFEHLSLISTEN])
def test_stiller_wechsel_verhindert_start(setup, pfad):
    if pfad == "/doc.json":
        del setup.ref["doc_json"]["paths"]["/measurements/command"]
    else:
        setup.ref["befehlslisten"][pfad] = []
    with pytest.raises(RewStepError, match="Schnittstelle"):
        with setup.ws:
            pytest.fail("Start trotz Aenderung")
    assert not setup.posts


def test_leerstand_ohne_save_und_instanzwechsel(setup):
    with pytest.raises(RewStepError, match="Instanz"), setup.ws as ws:
        assert json.loads(ws.sichern().read_bytes())["messungen"] == {}
        ws._t.base = "http://127.0.0.1:4736"
        try:
            with pytest.raises(RewStepError, match="Instanz"):
                ws.sichern()
        finally:
            ws._t.base = BASE
            # Die Sperre gilt weiter, auch wenn die URL wieder passt.
            with pytest.raises(RewStepError, match="Instanz"):
                ws.sichern()
    assert not setup.posts


def test_sicherung_und_laden_nur_leer_mit_gepruefter_datei(setup):
    with setup.ws as ws:
        setup.liste = {"1": {"uuid": UID, "title": "OPUS-S1"}}
        ws.registriere_nutzermessungen([UID], "Messfenster")
        beleg = ws.sichern()
        sha = json.loads(beleg.read_bytes())["sha256"]
        with pytest.raises(RewStepError, match="leere"):
            ws.wiederherstellen(beleg, sha)
        setup.liste.clear()
        with pytest.raises(RewStepError, match="veraendert"):
            ws.wiederherstellen(beleg, "0" * 64)
        with pytest.raises(RewStepError, match="Eigentum"):
            ws.wiederherstellen(beleg, sha, eigene_fortsetzen=True)
        assert setup.posts == ["Save all"]
        setup.antwort = DATEI["load"]
        ws.wiederherstellen(beleg, sha)
        assert UID in ws.anwender and not ws.eigene
    assert setup.posts == ["Save all", "Load"]


@pytest.mark.parametrize("aenderung", ["ir", "rate", "start", "uuid"])
def test_mdat_inhalt_gegen_api_geprueft(setup, tmp_path, aenderung):
    pfad = tmp_path / "test.mdat"
    pfad.write_bytes(_file({"uuid2": UID}))
    assert rs.pruefe_datei(pfad, setup.daten)
    if aenderung == "uuid":
        setup.daten["andere"] = setup.daten.pop(UID)
    else:
        setup.daten[UID][aenderung] = 42
    with pytest.raises(rc.RewApiError):
        rs.pruefe_datei(pfad, setup.daten)


def test_falscher_save_status_sperrt_eigentliches_schreiben(setup):
    setup.liste = {"1": {"uuid": UID, "title": "OPUS-S1"}}
    setup.antwort = [202, DATEI["save"][1]]
    with pytest.raises(RewStepError, match="Status"):
        with setup.ws as ws:
            ws.import_ir("Sonde", np.ones(32), 48000)
    assert setup.posts == ["Save all"]


def test_keine_dateifreigabe_durch_allgemeinen_schreibweg(setup, tmp_path):
    with setup.ws as ws:
        with pytest.raises(RewStepError):
            ws._schreibe(rc._Level.S2, "POST", "/measurements/command",
                          {"command": "Load", "parameters": [str(tmp_path / "sicherung.mdat")]})
    assert not setup.posts

def test_fremde_messung_verhindert_sicherung_und_folgezugriff(setup):
    with pytest.raises(RewStepError, match="ausserhalb"):
        with setup.ws as ws:
            setup.liste = {"1": {"uuid": UID, "title": "OPUS-S1"}}
            ws.import_ir("Sonde", np.ones(32), 48000)
    assert setup.posts == [] and setup.liste["1"]["uuid"] == UID


def test_fremde_aenderung_gleicher_uuid_stoppt(setup):
    setup.liste = {"1": {"uuid": UID, "title": "OPUS-S1"}}
    with pytest.raises(RewStepError, match="Anwendermessung"):
        with setup.ws as ws:
            setup.daten = {UID: {**setup.daten[UID], "ir": "andere IR"}}
            ws.sichern()
    assert not setup.posts


def test_notes_bei_sicherungsfehler_ohne_put(monkeypatch):
    from spatial_analyzer.rew_notes_writer import RewNotesWriter
    from tests.test_rew_notes_writer import _new, _Reader, _Session

    session = _Session()
    reader = _Reader()
    reader._session = session
    writer = RewNotesWriter(reader=reader)
    _new(writer, UID)

    def fehler(ids):
        raise rc.RewApiError("keine Sicherung")

    monkeypatch.setattr(writer, "_sichere", fehler)
    result = writer.write_title_and_notes(UID, "test", "test")
    assert not result.ok and "keine Sicherung" in result.message and not session.calls

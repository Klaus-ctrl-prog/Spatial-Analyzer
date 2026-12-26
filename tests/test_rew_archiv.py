"""Offline-Dateitests. Keine nachgebauten REW-Antworten. Rundreise siehe docs/REW_ARCHIV.md."""
import hashlib
import json

import pytest

from spatial_analyzer import cli, rew_archiv as a
from spatial_analyzer import rew_client as rc

U = "8830a505-1871-40ce-aa24-a950680475aa"
M = {"dry_run": False, "entries": [
    {"status": "completed", "uuid": U, "channel": "L", "measurement_name": "Test", "position_id": "P01"},
    {"status": "skipped"},
]}


def test_profil_erlaubt_nur_bekannte_get_wege():
    version = "5.40 Beta 156 API 0.9.9"
    profil = rc.profil_fuer_version(version, lader=rc.load_profile)
    for pfad in ["/measurements/" + U + s for s in a.PFADE.values()] + [
        "/measurements", "/doc.json", "/application/errors", "/application/warnings",
        *a.BEFEHLSLISTEN, *a.VOREINSTELLUNGEN,
    ]:
        key = rc._permission("GET", pfad, None, None)
        _, treffer = rc._profil_treffer(profil, "GET", key)
        assert treffer, pfad
        for name in treffer:
            profil.require(name, version)
    assert a.PFADE["fr"] == "/frequency-response?smoothing=None"
    assert a.PFADE["ir_roh"].endswith("normalised=false")
    assert a.PFADE["ir"].endswith("normalised=true")


def test_auftrag():
    assert list(a._auftraege(M)) == [U]
    assert a._auftraege({"dry_run": False, "entries": [dict(M["entries"][0], channel=None)]})
    with pytest.raises(ValueError, match="Doppelte"):
        a._auftraege({"dry_run": False, "entries": M["entries"] * 2})


@pytest.mark.parametrize("daten", [
    {}, dict(M, dry_run=True), dict(M, entries=[]), dict(M, entries=[M["entries"][1]]),
    *[dict(M, entries=[{**M["entries"][0], k: v}])
      for k, v in [("uuid", "1"), ("uuid", "../x"), ("status", "falsch"), ("channel", 1)]],
])
def test_ungueltige_quellen_vor_zugriff(tmp_path, daten):
    p = tmp_path / "m.json"
    p.write_text(json.dumps(daten))
    assert cli.main(["archive-rew", str(p), str(tmp_path / "neu")]) == 1
    assert not (tmp_path / "neu").exists()


def test_ordner_nie_wiederverwenden(tmp_path):
    p = tmp_path / "m.json"
    p.write_text(json.dumps(M))
    assert cli.main(["archive-rew", str(p), str(tmp_path)]) == 1
    assert list(tmp_path.iterdir()) == [p] and json.loads(p.read_text()) == M


def test_antwortbytes():
    # Beliebige JSON-Werte als Test der Verpackung. Kein REW-Format simuliert.
    teil = b' \n {"foo" : 1.0000e-7, "zeichen": "\\u00e4"}\n'
    pakete = dict.fromkeys(a.PFADE, teil)
    b = a._paket(M["entries"][0], pakete)
    assert b.count(teil) == len(pakete)
    assert a._objekt(b)["kanal"] == "L"
    for ungueltig in (b'{"x":1,"x":2}', b'1,"y":2', b'NaN', b'1e999', b''):
        with pytest.raises(ValueError):
            a._paket(M["entries"][0], dict(pakete, meta=ungueltig))


@pytest.mark.parametrize("abbruch", [0, 1, 2, 3])
def test_abbruch_jederzeit(tmp_path, abbruch):
    aufrufe = iter(range(4))

    def holen(key):
        if next(aufrufe) == abbruch:
            raise KeyboardInterrupt
        return key.encode()

    with pytest.raises(KeyboardInterrupt):
        a._zwei_lauefe(tmp_path, ["A", "B"], holen)
    assert not (tmp_path / "Archiv.json").exists()


def test_geaendert_und_verschwunden(tmp_path):
    for fehler in ("anders", "fehlt"):
        ziel = tmp_path / fehler
        ziel.mkdir()
        inhalt = iter([b"A", b"B", b"A"])

        def holen(key):
            wert = next(inhalt, None)
            if wert is None and fehler == "fehlt":
                raise FileNotFoundError
            return wert or b"C"

        with pytest.raises(FileNotFoundError if fehler == "fehlt" else ValueError):
            a._zwei_lauefe(ziel, ["A", "B"], holen)
        assert not (ziel / "Archiv.json").exists()


def test_abschluss_exklusiv_und_fingerabdruck(tmp_path):
    daten = a._zwei_lauefe(tmp_path, ["A", "B"], lambda key: key.encode())
    sha = a._abschluss(tmp_path, {"daten": daten})
    p = tmp_path / "Archiv.json"
    assert hashlib.sha256(p.read_bytes()).hexdigest() == sha
    assert json.loads(p.read_bytes()) == {"daten": daten, "fertig": True}
    with pytest.raises(FileExistsError):
        a._abschluss(tmp_path, {})
    assert a._lesen(p, sha)
    p.write_bytes(b"{}")
    with pytest.raises(ValueError, match="Prüfsumme"):
        a.Archiv(tmp_path, sha)


def test_kein_abschluss_bei_fehler(tmp_path, monkeypatch):
    def fehler(*args):
        raise OSError("Abbruch")
    monkeypatch.setattr(a, "_publizieren", fehler)
    with pytest.raises(OSError):
        a._abschluss(tmp_path, {})
    assert not (tmp_path / "Archiv.json").exists()


@pytest.mark.parametrize("name", ["../a", "..", "/abs", "D:txt", "x:y", "a\\b", "nul", "a."])
def test_unsichere_namen(name):
    with pytest.raises(ValueError):
        a._name(name)


def test_kein_live_fallback(tmp_path, monkeypatch):
    def verboten(*args, **kwargs):
        pytest.fail("Netzwerk-Client angelegt")
    monkeypatch.setattr(rc, "ReadOnlyRewClient", verboten)
    aus = tmp_path / "test"
    p = tmp_path / "Archiv.json"
    sha = a._schreiben(p, b'{"fertig":false}')
    for option in ([], ["--archiv-sha256", sha], ["--archiv-sha256", ""]):
        assert cli.main(["import-rew", str(tmp_path), str(aus), *option]) == 1
        assert not aus.exists()
    with pytest.raises(SystemExit):
        cli.main(["import-rew", str(tmp_path), str(aus), "--archiv-sha256", sha,
                  "--base-url", "http://localhost:4735"])

import numpy as np
import pytest

from spatial_analyzer.rew_workspace import RewStepError, RewWorkspace
from spatial_analyzer.tool_profile import ToolProfileError


class FakeRew:
    def __init__(self, version="5.40 Beta 154 API 0.9.9"):
        self.version = version
        self.messungen = {"1": {"uuid": "fremd-1", "title": "Nutzer"}}
        self.settings = {
            "/eq/match-target-settings": {"startFrequency": 20},
            "/eq/configurable-equaliser": {"filters": 10},
            "/eq/default-equaliser": {"model": "Generic"},
            "/eq/default-target-settings": {"shape": "Driver"},
            "/eq/default-target-level": 75,
        }
        self.result = {}
        self.warnings, self.errors = [], []
        self.n = 1
        self.verfaelsche = False
        self.aufrufe = []

    def __call__(self, method, path, body):
        self.aufrufe.append((method, path))
        if path == "/version":
            return {"message": self.version}
        if path == "/application/warnings":
            return list(self.warnings)
        if path == "/application/errors":
            return list(self.errors)
        if path == "/measurements" and method == "GET":
            return dict(self.messungen)
        if method == "PUT" and path.startswith("/measurements/"):
            uuid = path.rsplit("/", 1)[1]
            for m in self.messungen.values():
                if m["uuid"] == uuid:
                    m["title"] = body["title"]
            return None
        if path == "/measurements/process-result":
            return self.result
        if method == "GET" and path.startswith("/measurements/") and path.count("/") == 2:
            uuid = path.rsplit("/", 1)[1]
            return next(m for m in self.messungen.values() if m["uuid"] == uuid)
        if path == "/import/impulse-response-data":
            self.n += 1
            self.messungen[str(self.n)] = {"uuid": f"u{self.n}", "title": body["identifier"]}
            return None
        if method == "DELETE":
            uuid = path.rsplit("/", 1)[1]
            self.messungen = {k: v for k, v in self.messungen.items() if v["uuid"] != uuid}
            return None
        if path == "/measurements/process-measurements":
            self.n += 1
            self.messungen[str(self.n)] = {"uuid": f"u{self.n}", "title": body["processName"]}
            self.result = {"processName": f"{body['processName']} ID 17", "message": "Completed",
                           "results": {str(self.n): {}}}
            return {"message": "Started ID 17"}
        if method == "POST" and path.endswith("/command") and "/measurements/" in path:
            if body["command"] == "Fehler":
                self.errors.append({"title": "x", "message": "kaputt"})
            return None
        if method == "POST":
            wert = body
            if self.verfaelsche and isinstance(body, dict):
                wert = {**body, "extra": 1, **{k: "falsch" for k in list(body)[:1]}}
            self.settings[path] = wert
            return None
        if method == "GET":
            return self.settings.get(path)
        raise AssertionError((method, path))


H = np.r_[np.zeros(10), 1.0, 0.5, np.zeros(100)]


def test_import_eigene_messung_und_aufraeumen():
    rew = FakeRew()
    with RewWorkspace(rew, warte_s=0) as ws:
        u = ws.import_ir("Sonde", H, 48000)
        assert u in ws.eigene
        assert rew.settings["/measurements/2/ir-windows"]["leftWindowType"] == "Rectangular"
    assert set(rew.messungen) == {"1"}  # eigene geloescht, fremde unberuehrt


def test_globale_einstellung_wird_wiederhergestellt():
    rew = FakeRew()
    with RewWorkspace(rew, warte_s=0) as ws:
        ws.setze("/eq/match-target-settings", {"startFrequency": 41}, "eq_einstellungen")
        assert rew.settings["/eq/match-target-settings"] == {"startFrequency": 41}
    assert rew.settings["/eq/match-target-settings"] == {"startFrequency": 20}
    assert any(p["schritt"] == "wiederhergestellt" and p["ok"] for p in ws.protokoll)


def test_ruecklesen_weicht_ab():
    rew = FakeRew()
    with pytest.raises(RewStepError, match="Ruecklesen"):
        with RewWorkspace(rew, warte_s=0) as ws:
            rew.verfaelsche = True
            ws.setze("/eq/match-target-settings", {"startFrequency": 41}, "eq_einstellungen")


def test_neuer_rew_fehler_macht_schritt_ungueltig():
    rew = FakeRew()
    ws = RewWorkspace(rew, warte_s=0)
    ws.profil.funktionen["minimum_phase_version"]["status"] = "belegt"  # nur fuer diesen Test
    ws.profil.funktionen["minimum_phase_version"]["kennungen"] = ["mcmd:Fehler"]
    with pytest.raises(RewStepError, match="REW meldet Fehler"):
        with ws:
            u = ws.import_ir("Sonde", H, 48000)
            ws.messungsbefehl(u, "Fehler")


def test_unbelegte_funktion_abgelehnt():
    with RewWorkspace(FakeRew(), warte_s=0) as ws:
        with pytest.raises(ToolProfileError, match="unbelegt"):
            ws.setze("/roomsim/room-size", {"length": 3.72}, "roomsim_einstellen")


def test_fremde_messung_nicht_anfassen():
    with RewWorkspace(FakeRew(), warte_s=0) as ws:
        with pytest.raises(RewStepError, match="nicht von dieser Arbeitsumgebung"):
            ws.messungsbefehl("fremd-1", "Smooth", {"smoothing": "1/6"})
        with pytest.raises(RewStepError, match="nicht von dieser Arbeitsumgebung"):
            ws.setze("/measurements/1/target-level", -8.0, "messung_zielwerte")
        with pytest.raises(RewStepError):
            ws.loesche("fremd-1")


def test_andere_rew_version_sperrt_alles():
    with RewWorkspace(FakeRew(version="5.40 Beta 155 API 0.9.9"), warte_s=0) as ws:
        with pytest.raises(ToolProfileError, match="Version"):
            ws.import_ir("Sonde", H, 48000)


def test_befehl_ohne_profileintrag_abgelehnt():
    rew = FakeRew()
    with RewWorkspace(rew, warte_s=0) as ws:
        u = ws.import_ir("Sonde", H, 48000)
        with pytest.raises(ToolProfileError, match="keinen Profileintrag"):
            ws.messungsbefehl(u, "Generate waterfall")


def test_fremde_messung_als_eingang_fuer_rms_mittel_erlaubt():
    rew = FakeRew()
    with RewWorkspace(rew, warte_s=0) as ws:
        u = ws.import_ir("Sonde", H, 48000)
        m = ws.prozess(["fremd-1", u], "RMS average")
        assert m in ws.eigene
        assert any(p["schritt"] == "fremde_eingabe" for p in ws.protokoll)
    assert set(rew.messungen) == {"1"}  # Nutzermessung bleibt, eigene weg


def test_fremde_messung_nicht_als_eingang_wenn_profil_es_nicht_belegt():
    rew = FakeRew()
    ws = RewWorkspace(rew, warte_s=0)
    ws.profil.funktionen["rms_average"]["eingang_unveraendert"] = False
    with ws:
        with pytest.raises(RewStepError, match="nicht von dieser Arbeitsumgebung"):
            ws.prozess(["fremd-1"], "RMS average")


def test_eigene_messungen_tragen_kennung_auch_abgeleitete():
    rew = FakeRew()
    with RewWorkspace(rew, warte_s=0, lauf="T1") as ws:
        u = ws.import_ir("Sonde", H, 48000)
        m = ws.prozess([u], "RMS average")
        titel = {x["uuid"]: x["title"] for x in rew.messungen.values()}
        assert titel[u] == "[SPATIAL T1] Sonde"
        assert titel[m] == "[SPATIAL T1] RMS average"
        assert titel["fremd-1"] == "Nutzer"


def test_reste_frueherer_laeufe_werden_gemeldet_und_nicht_angefasst():
    rew = FakeRew()
    rew.messungen["5"] = {"uuid": "alt", "title": "[SPATIAL 20261201-1200] Rest"}
    with RewWorkspace(rew, warte_s=0) as ws:
        assert "alt" in ws.reste and "alt" not in ws.anwender
        with pytest.raises(RewStepError):
            ws.loesche("alt")
    assert "5" in rew.messungen


def test_veraenderte_anwendermessung_wird_erkannt():
    rew = FakeRew()
    with pytest.raises(RewStepError, match="Anwendermessungen"):
        with RewWorkspace(rew, warte_s=0):
            rew.messungen["1"]["title"] = "von aussen geaendert"


def test_kopie_gesperrt_solange_unbelegt():
    with RewWorkspace(FakeRew(), warte_s=0) as ws:
        with pytest.raises(ToolProfileError, match="unbelegt"):
            ws.kopie("fremd-1")


def test_unerklaerte_aenderung_globaler_voreinstellung_wird_gemeldet_nicht_zurueckgesetzt():
    rew = FakeRew()
    rew.settings["/eq/default-room-curve-settings"] = {"addRoomCurve": False}
    with pytest.raises(RewStepError, match="globale Voreinstellungen"):
        with RewWorkspace(rew, warte_s=0):
            rew.settings["/eq/default-room-curve-settings"] = {"addRoomCurve": True}  # z. B. durch .mdat-Laden
    assert rew.settings["/eq/default-room-curve-settings"] == {"addRoomCurve": True}


def test_eigene_gesicherte_aenderung_ist_keine_fremde():
    rew = FakeRew()
    with RewWorkspace(rew, warte_s=0) as ws:
        ws.setze("/eq/match-target-settings", {"startFrequency": 30}, "eq_einstellungen")
    assert rew.settings["/eq/match-target-settings"] == {"startFrequency": 20}


@pytest.mark.parametrize("pfad,methode", [
    ("/measure/level", "POST"), ("/eq/default-target-level", "PUT"),
    ("/eq/default-target-level", "DELETE"),
])
def test_freigabe_passt_nicht_zum_zugriff(pfad, methode):
    rew = FakeRew()
    with RewWorkspace(rew) as ws:
        with pytest.raises(ToolProfileError):
            ws.setze(pfad, 1, "eq_einstellungen", methode)
    assert all(m == "GET" for m, _ in rew.aufrufe)


def test_eq_unvollstaendig_kein_schreiben():
    rew = FakeRew()
    del rew.settings["/eq/configurable-equaliser"]
    with pytest.raises(RewStepError, match="EQ-Sicherung"):
        with RewWorkspace(rew) as ws:
            ws.setze("/eq/default-target-level", 10, "eq_einstellungen")
    assert all(m == "GET" for m, _ in rew.aufrufe)


@pytest.mark.parametrize("beim_aufraeumen", [False, True])
def test_eq_gekoppelte_werte(beim_aufraeumen):
    rew = FakeRew()
    vorher = rew.settings.copy()

    def transport(m, p, v):
        result = rew(m, p, v)
        if m == "POST" and p == "/eq/match-target-settings":
            if (v == vorher[p]) == beim_aufraeumen:
                rew.settings["/eq/default-target-level"] = 13
        return result

    def lauf():
        with RewWorkspace(transport) as ws:
            ws.setze("/eq/match-target-settings", {"startFrequency": 41}, "eq_einstellungen")

    if beim_aufraeumen:
        with pytest.raises(RewStepError, match="EQ-Endvergleich"):
            lauf()
    else:
        lauf()
        assert rew.settings == vorher


def test_fremde_messung_waehrend_import():
    rew = FakeRew()

    def transport(m, p, v):
        if p == "/import/impulse-response-data":
            rew.messungen["2"] = {"uuid": "fremd-2", "title": "Nutzer"}
            return None
        return rew(m, p, v)

    with pytest.raises(RewStepError, match="Eigentum"):
        with RewWorkspace(transport) as ws:
            ws.import_ir("Sonde", H, 48000)
    assert rew.messungen["2"]["title"] == "Nutzer"
    assert all(m not in ("PUT", "DELETE") for m, _ in rew.aufrufe)


@pytest.mark.parametrize("abweichung", ["alt", "falsch", "mehrere", "ohne_id", "fremder_prozess"])
def test_ableitung_ohne_eindeutige_zuordnung(abweichung):
    rew = FakeRew()

    def transport(m, p, v):
        antwort = rew(m, p, v)
        if p == "/measurements/process-measurements":
            if abweichung == "ohne_id":
                return {}
            if abweichung == "alt":
                rew.result["processName"] = "RMS average ID 16"
            elif abweichung == "fremder_prozess":
                rew.result["processName"] = "Anderer Prozess ID 17"
            elif abweichung == "mehrere":
                rew.result["results"]["3"] = {}
            else:
                rew.result["results"] = {"1": {}}
        return antwort

    with pytest.raises(RewStepError):
        with RewWorkspace(transport, max_warten_s=0.01) as ws:
            ws.prozess(["fremd-1"], "RMS average")
    assert all(m not in ("PUT", "DELETE") for m, _ in rew.aufrufe)


def test_rew_fehler_vor_schritt_verhindert_schreiben():
    rew = FakeRew()
    with pytest.raises(RewStepError, match="vor setze"):
        with RewWorkspace(rew) as ws:
            rew.errors.append({"message": "Fehler zwischen Schritten"})
            ws.setze("/eq/default-target-level", 10, "eq_einstellungen")
    assert all(m == "GET" for m, _ in rew.aufrufe)


def test_meldungen_beim_aufraeumen_stoppen_ruecksetzen_nicht():
    rew = FakeRew()
    vorher = rew.settings.copy()

    def transport(m, p, v):
        if m == "POST" and p == "/eq/default-target-level" and v == 75:
            rew.errors.append({"message": "Fehler beim Aufraeumen"})
        return rew(m, p, v)

    with pytest.raises(RewStepError, match="Fehler beim Aufraeumen"):
        with RewWorkspace(transport) as ws:
            rew.warnings.append({"message": "Hinweis"})
            ws.setze("/eq/match-target-settings", {"startFrequency": 41}, "eq_einstellungen")
    assert rew.settings == vorher
    assert any(e.get("art") == "warnung" and "vor setze" in e["bei"] for e in ws.protokoll)
    assert ws.protokoll[-1]["fehler"]


@pytest.mark.parametrize("antwort", [None, {}, ["kaputt"]])
def test_meldungsliste_fehlt_am_ende(antwort):
    rew = FakeRew()
    kaputt = False

    def transport(m, p, v):
        if kaputt and p == "/application/errors":
            return antwort
        return rew(m, p, v)

    with pytest.raises(RewStepError, match="Meldungsliste"):
        with RewWorkspace(transport) as ws:
            kaputt = True
    assert ws.protokoll[-1]["fehler"]


@pytest.mark.parametrize("version", ["Beta 155", None])
def test_versionswechsel_am_ende(version):
    rew = FakeRew()
    with pytest.raises(RewStepError, match="REW-Version"):
        with RewWorkspace(rew) as ws:
            rew.version = version
    assert ws.protokoll[-1]["fehler"]


def test_urspruenglicher_fehler_und_abschlussfehler():
    rew = FakeRew()
    with pytest.raises(ValueError, match="ursache") as exc:
        with RewWorkspace(rew, max_warten_s=0) as ws:
            ws.setze("/eq/default-equaliser", {"model": "anderes"}, "eq_einstellungen")
            rew.verfaelsche = True
            raise ValueError("ursache")
    assert "wiederherstellen" in exc.value.__notes__[0]
    assert not ws.protokoll[-1]["voreinstellungen_unveraendert"]
    assert ws.protokoll[-1]["fehler"]


def test_abschluss_ohne_messungsliste():
    rew = FakeRew()
    with pytest.raises(RewStepError, match="Messungsliste"):
        with RewWorkspace(rew) as ws:
            rew.messungen = None
    assert ws.protokoll[-1]["schritt"] == "ende"
    assert not ws.protokoll[-1]["anwender_unveraendert"]


def test_referenzlauf_erfordert_leere_sitzung():
    rew = FakeRew()
    with RewWorkspace(rew) as ws:
        with pytest.raises(RewStepError, match="leere REW-Sitzung"):
            ws.pruefe_leeren_start()
    assert all(m == "GET" for m, _ in rew.aufrufe)
    rew.messungen.clear()
    with RewWorkspace(rew) as ws:
        ws.pruefe_leeren_start()


def test_minimalphase_erkennt_abgeleiteten_lauftitel():
    rew = FakeRew()

    def transport(m, p, v):
        if p == "/measurements/2/command":
            rew.messungen["3"] = {"uuid": "u3", "title": rew.messungen["2"]["title"] + "-MP"}
        return rew(m, p, v)

    with RewWorkspace(transport) as ws:
        u = ws.import_ir("Sonde", H, 48000)
        parameter = dict.fromkeys(("append lf tail", "append hf tail", "include cal", "replicate data"), False)
        assert ws.messungsbefehl(u, "Minimum phase version", parameter, erzeugt_messung=True) == "u3"
    assert set(rew.messungen) == {"1"}

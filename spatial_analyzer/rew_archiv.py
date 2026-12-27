"""REW-Archiv-1. Unveränderte Antwortkörper, keine REW-Schreiboperationen.

Zugriff und Sperre nach docs/SPECIFICATION.md Abschnitt 3.H, Dateiformat
und Abnahme in docs/REW_ARCHIV.md.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
from contextlib import contextmanager
from pathlib import Path, PureWindowsPath
from typing import Any, Callable, Iterator

from . import rew_client as rc
from . import rew_import as imp
from . import rew_konventionen as rk
from .guided_session import integrity_sidecar_path
from .rew_schnittstelle import BEFEHLSLISTEN, pruefe_stand, stand_fuer_version
from .rew_workspace import VOREINSTELLUNGEN
from .rew_sperre import Schreibsperre

FORMAT = "REW-Archiv-1"
PFADE = {
    "meta": "", "fr": rk.FR_LINEAR, "ir": rk.IR_NORMIERT, "ir_roh": rk.IR_ROH,
    "windows": "/ir-windows", "filters": "/filters", "equaliser": "/equaliser",
}


def _fordere(ok: object, grund: str) -> None:
    if not ok:
        raise imp.RewImportError(grund)


def _hash(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _paare(paare: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(paare)
    _fordere(len(obj) == len(paare), "Doppelter JSON-Schlüssel")
    return obj


def _zahl(wert: str) -> float:
    x = float(wert)
    _fordere(math.isfinite(x), "Nicht endlicher JSON-Wert")
    return x


def _json(raw: bytes) -> Any:
    return json.loads(raw.decode(), object_pairs_hook=_paare, parse_float=_zahl, parse_constant=_zahl)


def _objekt(raw: bytes) -> dict[str, Any]:
    obj = _json(raw)
    _fordere(isinstance(obj, dict), "JSON-Objekt fehlt")
    return obj


def _bytes(obj: Any) -> bytes:
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, sort_keys=True).encode()


def _lesen(p: Path, sha: str | None = None) -> bytes:
    _fordere(not p.is_symlink() and p.is_file(), f"Keine reguläre Datei: {p.name}")
    b = p.read_bytes()
    _fordere(sha is None or _hash(b) == sha, f"Prüfsumme falsch: {p.name}")
    return b


def _schreiben(p: Path, b: bytes) -> str:
    with p.open("xb") as f:
        f.write(b)
        f.flush()
        os.fsync(f.fileno())
    sha = _hash(b)
    _lesen(p, sha)
    return sha


def _name(name: Any) -> str:
    _fordere(isinstance(name, str) and name and name not in (".", "..")
             and name == PureWindowsPath(name).name and ":" not in name
             and not PureWindowsPath(name).is_reserved() and not name.endswith((" ", ".")),
             "Ungültiger Manifestname")
    return name


def _auftraege(manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    _fordere(manifest.get("dry_run") is False, "Kein Messmanifest oder Trockenplan")
    entries = manifest.get("entries")
    if not isinstance(entries, list):
        raise imp.RewImportError("Einträge fehlen")
    out = {}
    for e in entries:
        _fordere(isinstance(e, dict) and e.get("status") in ("completed", "skipped"),
                 "Eintrag ohne Status")
        if e["status"] != "completed":
            continue
        _fordere("channel" in e and (e["channel"] is None or isinstance(e["channel"], str)),
                 "Kanalangabe fehlt")
        for key in ("uuid", "measurement_name", "position_id"):
            _fordere(isinstance(e.get(key), str) and e[key].strip(), f"{key} fehlt")
        uid = e["uuid"]
        rc._http_uuid(uid)
        _fordere(uid.lower() not in out, "Doppelte UUID")
        out[uid.lower()] = e
    _fordere(out, "Keine abgeschlossenen Messungen")
    return {e["uuid"]: e for e in out.values()}


def _paket(e: dict[str, Any], antworten: dict[str, bytes]) -> bytes:
    # Nur die Hülle wird kodiert. Auch Leerraum und Zahlenformate von REW bleiben erhalten.
    kopf = _bytes({"ort": e["position_id"], "kanal": e["channel"]})
    teile = [kopf[:-1]]
    for feld in PFADE:
        raw = antworten[feld]
        _json(raw)  # genau ein Wert, keine zusätzlichen Felder einschleusen
        teile.append(_bytes(feld) + b":" + raw)
    return b",".join(teile) + b"}"


def _fr(raw: Any) -> dict[str, Any]:
    rc._require_unsmoothed(raw, "Frequenzgang")
    fr = rc.decode_frequency_response(raw, null_hz_linear=True)
    rc.require_spl(fr, "Archiv")
    _fordere(fr["phase_deg"] is not None, "Phase fehlt")
    return fr


def _pruefe(b: bytes, e: dict[str, Any]) -> dict[str, Any]:
    obj = _objekt(b)
    _fordere(set(PFADE) | {"ort", "kanal"} == obj.keys(), "Antwortpaket unvollständig")
    meta = obj["meta"]
    _fordere(isinstance(meta, dict) and meta.get("uuid") == e["uuid"]
             and meta.get("title") == e["measurement_name"]
             and obj["ort"] == e["position_id"] and obj["kanal"] == e["channel"],
             "Zuordnung zum Manifest widersprüchlich")
    _fr(obj["fr"])
    ir = rc.decode_impulse_response(obj["ir"])
    raw = rc.decode_impulse_response(obj["ir_roh"])
    _fordere(len(raw["samples"]) == len(ir["samples"]) and raw["unit"] == rk.IR_EINHEIT
             and all(raw[k] == ir[k] for k in ("sample_interval_s", "start_time_s", "sample_rate_hz")),
             "Rohimpuls und normierter Impuls nicht vergleichbar")
    imp._check_identity(meta, ir, e, e["measurement_name"], [])
    w = rc.decode_ir_windows(obj["windows"])
    _fordere(imp._window_signature(w) is not None and "refTimems" in w["raw"],
             "Fenster oder Zeitbezug fehlt")
    _fordere(isinstance(obj["equaliser"], dict) and obj["equaliser"]
             and isinstance(obj["filters"], list)
             and all(isinstance(f, dict) and isinstance(f.get("type"), str) and f["type"]
                     for f in obj["filters"]), "EQ oder Filterliste unvollständig")
    return obj


def _quelle(p: Path) -> tuple[bytes, bytes | None]:
    side = integrity_sidecar_path(p)
    return _lesen(p), _lesen(side) if side.exists() or side.is_symlink() else None


def _zwei_lauefe(ziel: Path, ids: list[str], holen: Callable[[str], bytes]) -> dict[str, str]:
    daten = {}
    for uid in ids:
        b = holen(uid)
        daten[uid] = _schreiben(ziel / (_hash(b) + ".json"), b)
    for uid in ids:
        _fordere(_hash(holen(uid)) == daten[uid], f"Messung während der Sicherung geändert: {uid}")
    return daten


def _publizieren(tmp: Path, ziel: Path) -> None:
    if os.name == "nt":
        os.rename(tmp, ziel)  # Unter Windows exklusiv, auch ohne Hardlink-Recht.
    else:
        os.link(tmp, ziel)  # POSIX rename würde ein bestehendes Ziel ersetzen.


def _abschluss(ziel: Path, index: dict[str, Any]) -> str:
    # Bei Abbruch vor der Veröffentlichung gibt es kein Archiv.json.
    tmp = ziel / "Index.unvollstaendig"
    sha = _schreiben(tmp, _bytes({**index, "fertig": True}))
    _publizieren(tmp, ziel / "Archiv.json")
    if os.name == "nt":
        return sha
    try:
        tmp.unlink()
    except OSError:
        pass  # Die veröffentlichte Datei ist bereits vollständig.
    return sha


def _stand(client: rc.ReadOnlyRewClient) -> dict[str, Any]:
    version = client.get_version()
    spec = client._request("/doc.json", raw=True)
    listen = {p: client._request(p) for p in BEFEHLSLISTEN}
    status = pruefe_stand(_objekt(spec), version, stand_fuer_version(version), listen)
    _fordere(status["ok"], "Schnittstelle weicht vom Werkzeugprofil ab")
    return {
        "version": version, "doc_sha256": _hash(spec),
        "einstellungen": {p: _hash(_bytes(client._request(p))) for p in VOREINSTELLUNGEN},
        "bestand": _hash(_bytes(client._request("/measurements"))),
        "meldungen": _hash(_bytes(client.get_rew_messages())),
    }


def sichern(manifest: Path, ziel: Path, base_url: str = rc.DEFAULT_BASE_URL) -> str:
    """Liefert die separat aufzubewahrende Prüfsumme des vollständigen Index."""
    name = _name(manifest.name)
    m, side = _quelle(manifest)
    entries = _auftraege(_objekt(m))
    ziel.mkdir(parents=True, exist_ok=False)
    index: dict[str, Any] = {
        "format": FORMAT, "name": name, "manifest": _schreiben(ziel / "Manifest.json", m),
        "nachweis": None if side is None else _schreiben(ziel / "Nachweis.json", side),
        "endpunkte": PFADE,
    }
    with Schreibsperre():
        rc.pruefe_einzelinstanz(base_url)
        client = rc.ReadOnlyRewClient(base_url, timeout_s=60.0)
        stand = _stand(client)
        ids = client.measurement_ids()
        _fordere(entries.keys() <= ids, "Messung nicht mehr in REW")
        version = client._request("/version", raw=True)
        _fordere(_objekt(version).get("message") == stand["version"], "Version geändert")
        index["version"] = _schreiben(ziel / "Version.json", version)
        index["stand"] = stand

        def holen(uid: str) -> bytes:
            pfad = "/measurements/" + uid
            b = _paket(entries[uid], {
                feld: client._request(pfad + suffix, raw=True) for feld, suffix in PFADE.items()
            })
            _pruefe(b, entries[uid])
            return b

        index["daten"] = _zwei_lauefe(ziel, list(entries), holen)
        _fordere(client.measurement_ids() == ids and _stand(client) == stand,
                 "REW-Bestand, Meldungen oder Einstellungen geändert")
        rc.pruefe_einzelinstanz(base_url)
        _fordere(_quelle(manifest) == (m, side), "Manifest oder Nachweis geändert")
        _inhalt(ziel, index)
        return _abschluss(ziel, index)


def _inhalt(ziel: Path, index: dict[str, Any]) -> tuple[bytes, bytes | None, dict[str, Any]]:
    _fordere(index.get("format") == FORMAT and index.get("endpunkte") == PFADE,
             "Unbekanntes Archivformat oder Abrufweg")
    _name(index.get("name"))
    for key in ("manifest", "version", "nachweis"):
        if key == "nachweis" and key in index and index[key] is None:
            continue
        _fordere(isinstance(index.get(key), str) and re.fullmatch("[a-f0-9]{64}", index[key]),
                 f"Prüfsumme fehlt: {key}")
    v = _objekt(_lesen(ziel / "Version.json", index["version"]))
    stand = index.get("stand")
    _fordere(isinstance(stand, dict) and isinstance(v.get("message"), str)
             and v["message"] and v["message"] == stand.get("version"),
             "REW-Version fehlt oder weicht ab")
    m = _lesen(ziel / "Manifest.json", index["manifest"])
    side = None if index["nachweis"] is None else _lesen(ziel / "Nachweis.json", index["nachweis"])
    entries = _auftraege(_objekt(m))
    daten = index.get("daten")
    if not isinstance(daten, dict) or entries.keys() != daten.keys():
        raise imp.RewImportError("Index unvollständig")
    for uid, sha in daten.items():
        _fordere(isinstance(sha, str) and re.fullmatch("[a-f0-9]{64}", sha), "Paketname ungültig")
        _pruefe(_lesen(ziel / (sha + ".json"), sha), entries[uid])
    return m, side, entries


class Archiv:
    """Dateiclient für den regulären Import. Kein Netzwerk, kein Rückfall auf Live-Daten."""

    def __init__(self, ordner: Path, sha256: str) -> None:
        self.ordner = Path(ordner)
        _fordere(isinstance(sha256, str) and re.fullmatch("[a-f0-9]{64}", sha256),
                 "Externe Prüfsumme für Archiv.json fehlt")
        self.sha256 = sha256
        self.index = _objekt(_lesen(self.ordner / "Archiv.json", sha256))
        _fordere(self.index.get("fertig") is True, "Archiv nicht abgeschlossen")
        self._m, self._side, self.entries = _inhalt(self.ordner, self.index)
        self.manifest = _objekt(self._m)

    def paket(self, uuid: str) -> dict[str, Any]:
        _fordere(uuid in self.entries, "Unbekannte Messung")
        sha = self.index["daten"][uuid]
        return _objekt(_lesen(self.ordner / (sha + ".json"), sha))

    def get_measurement_meta(self, uuid: str) -> dict[str, Any]:
        return self.paket(uuid)["meta"]

    def get_frequency_response(self, uuid: str) -> dict[str, Any]:
        fr = self.paket(uuid)["fr"]
        # Identische Startfrequenzprüfung wie im Live-Client.
        rc._require_unsmoothed(fr, "Frequenzgang")
        return rc.decode_frequency_response(fr)

    def get_impulse_response(self, uuid: str) -> dict[str, Any]:
        ir = rc.decode_impulse_response(self.paket(uuid)["ir"])
        ir["normalised"] = True
        return ir

    def get_ir_windows(self, uuid: str) -> dict[str, Any]:
        return rc.decode_ir_windows(self.paket(uuid)["windows"])

    @contextmanager
    def original(self, output: Path) -> Iterator[Path]:
        """Integritätsprüfung mit unverändertem Originalnamen und ggf. Begleitdatei."""
        _fordere(not output.resolve().is_relative_to(self.ordner.resolve()),
                 "Ausgabepfad innerhalb des Archivs")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / _name(self.index["name"])
            _schreiben(path, self._m)
            if self._side is not None:
                _schreiben(integrity_sidecar_path(path), self._side)
            yield path

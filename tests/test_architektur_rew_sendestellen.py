"""Architekturtest (#233, Gateway-Bauvoraussetzung 3): keine neue REW-Sendestelle ohne Pruefung.

Zugriffsinventur 17.12.2026 (Astra), auf main bestaetigt 18.12.2026 (Opus): genau fuenf Stellen
senden HTTP an REW. Jede neue Stelle muss bewusst hier eingetragen werden, damit eine spaetere
zentrale Entscheidung (Gateway) nicht umgangen werden kann. Netzwerkbibliotheken duerfen nur in
den gelisteten Modulen importiert werden.
"""
import ast
from pathlib import Path

PAKET = Path(__file__).resolve().parents[1] / "spatial_analyzer"
HTTP_METHODEN = {"request", "get", "put", "post", "delete", "patch", "head", "options"}
NETZ_MODULE = {"requests", "urllib.request", "http.client", "socket", "httpx", "aiohttp", "urllib3"}

# (Datei relativ zum Paket, umschliessende Funktion) -> erlaubte Anzahl Sendeaufrufe
ERLAUBTE_SENDESTELLEN = {
    ("rew_client.py", "find_rew_base_url"): 1,
    ("rew_client.py", "_request"): 1,
    ("rew_notes_writer.py", "_put"): 1,
    ("rew_workspace.py", "call"): 1,  # innere Funktion von http_transport
    ("messkampagne.py", "rew_erreichbar"): 1,
}
ERLAUBTE_NETZ_IMPORTE = {"rew_client.py", "rew_notes_writer.py"}


def _name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return _name(node.value) + "." + node.attr
    if isinstance(node, ast.Call):
        return _name(node.func) + "()"
    return ""


def _ist_sendeaufruf(call: ast.Call) -> bool:
    if not isinstance(call.func, ast.Attribute) or call.func.attr not in HTTP_METHODEN:
        return False
    ziel = _name(call.func.value).lower()
    return "session" in ziel or ziel == "requests"


def _sendestellen():
    """Sendeaufrufe je innerster umschliessender Funktion zaehlen."""
    funde: dict[tuple[str, str], int] = {}

    def besuche(knoten: ast.AST, rel: str, funktion: str | None) -> None:
        for kind in ast.iter_child_nodes(knoten):
            if isinstance(kind, (ast.FunctionDef, ast.AsyncFunctionDef)):
                besuche(kind, rel, kind.name)
                continue
            if isinstance(kind, ast.Call) and _ist_sendeaufruf(kind):
                schluessel = (rel, funktion or "<modul>")
                funde[schluessel] = funde.get(schluessel, 0) + 1
            besuche(kind, rel, funktion)

    for datei in sorted(PAKET.rglob("*.py")):
        rel = datei.relative_to(PAKET).as_posix()
        besuche(ast.parse(datei.read_text(encoding="utf-8"), filename=str(datei)), rel, None)
    return funde


def test_nur_bekannte_rew_sendestellen():
    gefunden = _sendestellen()
    unbekannt = {k: n for k, n in gefunden.items() if k not in ERLAUBTE_SENDESTELLEN}
    assert not unbekannt, (
        f"Neue HTTP-Sendestelle(n) {unbekannt}. Nur ueber die bestehenden Transporte senden "
        "oder bewusst in ERLAUBTE_SENDESTELLEN eintragen (Pruefung durch Projektleiter, #233)."
    )
    zu_viele = {k: n for k, n in gefunden.items() if n > ERLAUBTE_SENDESTELLEN.get(k, 0)}
    assert not zu_viele, f"Mehr Sendeaufrufe als erlaubt: {zu_viele}"


def test_erlaubte_stellen_existieren_noch():
    """Veraltete Eintraege fallen auf, damit die Liste nicht still waechst."""
    gefunden = _sendestellen()
    fehlend = [k for k in ERLAUBTE_SENDESTELLEN if k not in gefunden]
    assert not fehlend, f"Eintrag ohne Sendestelle, Liste bereinigen: {fehlend}"


def test_netzwerkbibliotheken_nur_in_transportmodulen():
    verstoesse = []
    for datei in sorted(PAKET.rglob("*.py")):
        rel = datei.relative_to(PAKET).as_posix()
        for knoten in ast.walk(ast.parse(datei.read_text(encoding="utf-8"))):
            namen = []
            if isinstance(knoten, ast.Import):
                namen = [a.name for a in knoten.names]
            elif isinstance(knoten, ast.ImportFrom) and knoten.module:
                namen = [knoten.module]
            for n in namen:
                if any(n == m or n.startswith(m + ".") for m in NETZ_MODULE) and rel not in ERLAUBTE_NETZ_IMPORTE:
                    verstoesse.append((rel, n, knoten.lineno))
    assert not verstoesse, f"Netzwerkbibliothek ausserhalb der Transportmodule: {verstoesse}"


def test_erkennung_ist_trennscharf():
    """Attrappen: neue Sendewege muessen erkannt werden, normale dict.get()-Aufrufe nicht."""
    def faelle(code: str) -> list[bool]:
        return [_ist_sendeaufruf(k) for k in ast.walk(ast.parse(code)) if isinstance(k, ast.Call)]

    assert True in faelle("requests.post('http://127.0.0.1:4735/x')")
    assert True in faelle("local_http_session().put(url, json={})")
    assert True in faelle("self._session.delete(url)")
    assert faelle("data.get('x')") == [False]
    assert faelle("chain.get('sweep')") == [False]

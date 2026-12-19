"""Schnittstellen-Stand von REW pruefen (#233 G4, Regel 22 P1: stille REW-Updates).
nSpezifikation: docs/SPECIFICATION.md Abschnitt 3.H (Werkzeugprofil und Entdecken).

Die Discovery (tool_discovery) vergleicht nur, welche Endpunkte es gibt. Ein Update,
das bei einem genutzten Endpunkt einen Parameter umbenennt (belegt: micCalFilePath ->
micCalPath), einen Default aendert (steht bei REW oft nur in der Beschreibung, z. B.
"default is the measurement's current smoothing") oder das Antwortschema aendert,
bliebe unbemerkt. Daher: je Endpunkt, den das Profil nutzt, ein Fingerabdruck der
vollstaendigen Operation aus /doc.json (Parameter, Beschreibungen, Antworten, mit
aufgeloesten $ref-Definitionen). Jede Abweichung heisst: Profil neu pruefen, nicht
weiterarbeiten. Nur lesend; erzeugt nie 'belegt'.
"""

from __future__ import annotations

import hashlib
import json
from importlib import resources
from typing import Any

from spatial_analyzer.tool_discovery import endpunkt
from spatial_analyzer.tool_profile import ToolProfile


def _sha(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=True).encode("ascii")).hexdigest()


def _aufloesen(obj: Any, defs: dict[str, Any], kette: tuple[str, ...] = ()) -> Any:
    """$ref auf #/definitions/... rekursiv einsetzen (Zyklen bleiben als Verweis)."""
    if isinstance(obj, dict):
        ref = obj.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/definitions/"):
            name = ref.rsplit("/", 1)[1]
            if name in kette or name not in defs:
                return {"$ref": ref}
            return {"$def": name, "schema": _aufloesen(defs[name], defs, (*kette, name))}
        return {k: _aufloesen(v, defs, kette) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_aufloesen(v, defs, kette) for v in obj]
    return obj


def operation_fingerprint(spec: dict[str, Any], methode: str, pfad: str) -> str | None:
    """SHA-256 der Operation `methode pfad` mit aufgeloesten Typen, None wenn nicht angeboten."""
    op = ((spec.get("paths") or {}).get(pfad) or {}).get(methode.lower())
    if op is None:
        return None
    return _sha(_aufloesen(op, spec.get("definitions") or {}))


def _genutzte_endpunkte(profil: ToolProfile) -> list[str]:
    return sorted({endpunkt(k) for e in profil.funktionen.values()
                   for k in e.get("kennungen", []) if k.startswith("path:")})


def erstelle_stand(spec: dict[str, Any], version: str, profil: ToolProfile) -> dict[str, Any]:
    """Referenzstand: Fingerabdruck je vom Profil genutztem Endpunkt (nur angebotene)."""
    endpunkte = {}
    for k in _genutzte_endpunkte(profil):
        methode, pfad = k[len("path:"):].split(" ", 1)
        fp = operation_fingerprint(spec, methode, pfad)
        if fp is not None:
            endpunkte[k] = fp
    return {"werkzeug": profil.werkzeug, "version": version, "spec_sha256": _sha(spec),
            "endpunkte": endpunkte}


def pruefe_stand(spec: dict[str, Any], version: str, stand: dict[str, Any]) -> dict[str, Any]:
    """Live-Spezifikation gegen Referenzstand. `ok` nur ohne jede Abweichung genutzter Endpunkte."""
    geaendert, fehlend = [], []
    for k, fp_alt in sorted(stand["endpunkte"].items()):
        methode, pfad = k[len("path:"):].split(" ", 1)
        fp = operation_fingerprint(spec, methode, pfad)
        if fp is None:
            fehlend.append(k)
        elif fp != fp_alt:
            geaendert.append(k)
    version_gleich = version == stand["version"]
    return {"ok": version_gleich and not geaendert and not fehlend,
            "version_gleich": version_gleich,
            "spec_gleich": _sha(spec) == stand["spec_sha256"],
            "geaendert": geaendert, "fehlend": fehlend}


def lade_stand(dateiname: str) -> dict[str, Any]:
    """Gespeicherten Referenzstand aus spatial_analyzer/tool_profiles/ laden."""
    text = resources.files("spatial_analyzer.tool_profiles").joinpath(dateiname).read_text(encoding="utf-8")
    return json.loads(text)

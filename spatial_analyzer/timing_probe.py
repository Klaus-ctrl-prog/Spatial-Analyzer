"""Belegsammler fuer die Timing-Referenz (nur lesen, keine Pipeline-Aenderung).

Hintergrund (AGENTS.md Abschnitt 0): REW liefert `timingReference` als
lokalisierten UI-Text; der Text bei aktiver akustischer Timing-Referenz ist
unbelegt. Die `.mdat` speichert sprachunabhaengig `IRData.usedTimingRef`.
Dieses Modul stellt beides je Messung (UUID) nebeneinander, damit eine reale
Messung mit akustischer Timing-Referenz genuegt, um die Allow-List zu belegen.
Bezug: docs/SPECIFICATION.md (Messtechnik: Sweeps mit akustischer
Timing-Referenz; REW-API nur GET, Adressierung per UUID).

Es aendert weder `determine_timing_qc` noch `import-rew`: Die Freigabe bleibt
gesperrt, bis ein Beleg vorliegt und bewusst eingetragen wird.
"""

from __future__ import annotations

import re
import uuid as _uuid
from pathlib import Path
from collections.abc import Sequence
from typing import Any

_TIMING_KEY = re.compile(r"timing|irstart|irshift", re.IGNORECASE)


def _norm_uuid(value: Any) -> str:
    """UUID einheitlich klein und ohne Klammern; Ungueltiges bleibt als Text."""
    try:
        return str(_uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        return str(value).strip().lower()


def collect_api(client: Any) -> list[dict[str, Any]]:
    """Liest je Messung die Timing-Felder ueber die REW-API (nur GET)."""
    from spatial_analyzer.rew_client import RewApiError

    rows: list[dict[str, Any]] = []
    for meta in client.list_measurements():
        row: dict[str, Any] = {"uuid": meta.uuid, "title": meta.title}
        try:
            detail = client.get_measurement_meta(meta.uuid)
            if not isinstance(detail, dict):
                raise TypeError(f"Metadaten sind kein Objekt ({type(detail).__name__})")
            fields = {k: v for k, v in detail.items() if isinstance(k, str) and _TIMING_KEY.search(k)}
            text = fields.get("timingReference")
            if text is None:
                ir = client.get_impulse_response(meta.uuid)
                text = ir.get("timing_reference") if isinstance(ir, dict) else None
            row["timing_reference"] = text
            row["api_timing_fields"] = fields
        except (RewApiError, ValueError, TypeError, KeyError) as exc:
            row["error"] = f"{type(exc).__name__}: {exc}"
        rows.append(row)
    return rows


def collect_mdat(paths: Sequence[str | Path]) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Liest `usedTimingRef` je UUID aus `.mdat`-Dateien."""
    from spatial_analyzer.mdat import MdatParser, MdatValidationError

    parser = MdatParser()
    by_uuid: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    for path in paths:
        try:
            result = parser.parse_bytes_all(Path(path).read_bytes())
        except (OSError, MdatValidationError, MemoryError) as exc:
            errors.append(f"{path}: {exc}")
            continue
        for title, reason in result.skipped:
            errors.append(f"{path}: Messung {title!r} uebersprungen ({reason})")
        for rec in result.records:
            meta = rec.unknown_fields.get("rew_measurement", {})
            if not meta.get("uuid"):
                errors.append(f"{path}: Messung {meta.get('title')!r} ohne UUID")
                continue
            uuid = _norm_uuid(meta["uuid"])
            entry = {
                "file": str(path),
                "title": meta.get("title"),
                "used_timing_reference": meta.get("used_timing_reference"),
            }
            prev = by_uuid.get(uuid)
            if prev is not None and prev["used_timing_reference"] != entry["used_timing_reference"]:
                errors.append(f"{uuid}: widerspruechliches usedTimingRef in {prev['file']} und {path}")
                entry["used_timing_reference"] = None  # nicht als Beleg werten
            by_uuid[uuid] = entry
    return by_uuid, errors


def build_report(api_rows: list[dict[str, Any]], mdat: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Ordnet API-Text und `.mdat`-Boolean je UUID zu und bewertet den Beleg."""
    rows = []
    mapping: dict[str, set[bool]] = {}
    for api in api_rows:
        row = dict(api)
        hit = mdat.get(_norm_uuid(api["uuid"]))
        flag = hit["used_timing_reference"] if hit else None
        row["mdat_used_timing_reference"] = flag
        row["mdat_file"] = hit["file"] if hit else None
        rows.append(row)
        text = api.get("timing_reference")
        if isinstance(text, str) and isinstance(flag, bool):
            mapping.setdefault(text, set()).add(flag)

    api_uuids = {_norm_uuid(r["uuid"]) for r in api_rows}
    conflicts = sorted(t for t, flags in mapping.items() if len(flags) > 1)
    active = sorted(t for t, flags in mapping.items() if flags == {True})
    inactive = sorted(t for t, flags in mapping.items() if flags == {False})
    if conflicts:
        verdict = "WIDERSPRUCH"
        reason = f"derselbe Text mit true und false: {conflicts}"
    elif active and inactive:
        # BELEGT nur mit Gegenprobe: ein anderer Text muss bei false stehen,
        # sonst koennte ein unveraenderlicher Text (z. B. "Keine ...") als
        # Beleg durchgehen.
        verdict = "BELEGT"
        reason = f"Text bei usedTimingRef=true: {active}; Gegenprobe false: {inactive}"
    elif active:
        verdict = "UNVOLLSTAENDIG"
        reason = f"Text bei true {active}, aber keine Gegenprobe (Messung ohne Timing-Referenz) zugeordnet"
    else:
        verdict = "NICHT_BELEGT"
        reason = "keine zugeordnete Messung mit usedTimingRef=true"
    return {
        "verdict": verdict,
        "reason": reason,
        "mapping": {t: sorted(flags) for t, flags in sorted(mapping.items())},
        "rows": rows,
        "mdat_without_api": sorted(u for u in mdat if u not in api_uuids),
    }

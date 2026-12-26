"""Explain the position check without influencing filter selection or release.

See docs/SPECIFICATION.md section 3.F. Band errors are model predictions.
"""

from __future__ import annotations

import html
import math
from typing import Any

from spatial_analyzer.eq_solver import POSITION_CHECK_BANDS_HZ, BandError, NoHarmResult


def _amount(value: float) -> str:
    if 0 < abs(value) < 0.01:
        return "unter 0,01 dB"
    return f"{abs(value):.2f} dB".replace(".", ",")


def _summary(rows: list[dict[str, Any]]) -> str:
    valid = [r for r in rows if r["delta_db"] is not None]
    if not valid:
        reasons = dict.fromkeys(r["reason"] for r in rows)
        return "Keine Aussage möglich. " + " · ".join(reasons)
    up = [r for r in valid if r["delta_db"] > 0]
    down = sum(r["delta_db"] < 0 for r in valid)
    sentence = f"Von {len(valid)} Vergleichen liegen {down} näher am Ziel und {len(up)} weiter weg."
    if up:
        worst = max(up, key=lambda r: r["delta_db"])
        sentence += (f' Größter Anstieg bei {worst["output"]} im Band {worst["band"]}'
                     f' um {_amount(worst["delta_db"])}.')
    if len(valid) < len(rows):
        sentence += f" Für {len(rows) - len(valid)} Vergleiche ist keine Aussage möglich."
    return sentence


def _row(channel: str, band: str, value: BandError | None, reason: str) -> dict[str, Any]:
    base = {"output": channel, "band": band}
    if not reason and value is None:
        reason = "Keine auswertbaren Gitterpunkte im Band."
    if value and not all(math.isfinite(x) for x in (value.before_db, value.after_db)):
        reason = "Zielabweichung nicht endlich."
    if reason or value is None:
        return dict(base, before_db=None, after_db=None, delta_db=None, reason=reason)
    return dict(base, before_db=value.before_db, after_db=value.after_db,
                delta_db=value.after_db - value.before_db, reason=None, points=value.points,
                first_hz=value.first_hz, last_hz=value.last_hz)


def position_report(
    positions: list[dict[str, Any]], check: NoHarmResult, sum_reason: str = "",
    expected_controls: tuple[str, ...] = (),
) -> list[dict[str, Any]]:
    """Only actual input channels contribute to the design. Never infer controls from IDs."""
    values = {(v.position_id, v.output, v.band): v for v in check.band_errors}
    checked_ids = {v.position_id for v in check.band_errors}
    result = []
    for p in positions:
        pid = p["id"]
        used = [ch.upper() for ch in ("l", "r") if ch in p]
        role = "Entwurf" if used else "Ohne L/R"
        missing = [ch for ch in ("L", "R") if ch not in used]
        reason = ""
        if missing:
            reason = "Kein vollständiges Paar. Es fehlt " + " und ".join(missing) + "."
        elif not values:
            reason = check.reason
        elif pid not in checked_ids:
            reason = "Platz fehlt in der gemeinsamen L/R-Prüfung."
        rows = []
        for channel in ("L", "R", "L+R"):
            for lo, hi, _ in POSITION_CHECK_BANDS_HZ:
                band = f"{lo:g}-{hi:g} Hz"
                rows.append(_row(channel, band, values.get((pid, channel, band)),
                                 reason or (sum_reason if channel == "L+R" else "")))
        summary = _summary(rows)
        if pid in expected_controls:
            summary += " Als Kontrolle vorgesehen, aber bereits im Eingang enthalten."
        result.append(dict(position_id=pid, role=role, source="Vorhersage", rows=rows, summary=summary))
    included = {p["id"] for p in positions}
    for pid in dict.fromkeys(expected_controls):
        if pid not in included:
            result.append(dict(position_id=pid, role="Kontrolle", source="Nachmessung fehlt",
                               rows=[], summary="Keine Aussage möglich. Vergleichspaar fehlt."))
    return result


def position_html(places: list[dict[str, Any]]) -> str:
    if not places:
        return ""
    e = html.escape
    parts = [
        "<h2>Wie verändert sich die Zielabweichung am Sitzplatz?</h2>"
        "<p>Vorhersage für den Filterentwurf. Kleinere Werte liegen näher am Ziel. "
        "L+R ist die berechnete Summe. Je Band zählen nur die geprüften Punkte. "
        "Ein Anstieg allein belegt weder Hörbarkeit noch eine Grenzüberschreitung.</p>"
    ]
    for item in places:
        title = " · ".join(e(item[k]) for k in ("position_id", "role", "source"))
        parts.append(f"<h3>{title}</h3><p>{e(item['summary'])}</p>")
        if not item["rows"]:
            continue
        parts.append("<details><summary>Abweichung je Band</summary><table>"
                     "<tr><th>Ausgang</th><th>Band</th><th>Vorher</th><th>Nachher</th>"
                     "<th>Differenz</th></tr>")
        for r in item["rows"]:
            parts.append(f'<tr><td>{e(r["output"])}</td><td>{e(r["band"])}</td>')
            delta = r["delta_db"]
            if delta is None:
                parts.append(f'<td colspan="3">Keine Aussage möglich. {e(r["reason"])}</td>')
            else:
                difference = (f"{_amount(delta)} mehr" if delta > 0 else
                              f"{_amount(delta)} weniger" if delta < 0 else "gleich")
                parts.append(f'<td>{_amount(r["before_db"])}</td><td>{_amount(r["after_db"])}</td>'
                             f'<td>{difference}</td>')
            parts.append("</tr>")
        parts.append("</table></details>")
    return "".join(parts)

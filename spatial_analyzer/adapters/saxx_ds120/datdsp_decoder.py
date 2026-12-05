"""Independent, read-only decoder for the observed Saxx DS120 .datdsp layout.

Kopie von Saxx_DS120_Complete/Saxx_DS120_Validation_1_0/saxx_independent_decoder.py
(Version 1.0.0, 05.12.2026 uebernommen; Lookup-Tabelle = adapters/saxx_ds120/saxx_lookup_tables.json,
bytegleich). Wird von `device_files` genutzt, um Saxx-Einstellungen in die REW-Notes zu schreiben.

This module intentionally does not import or call the candidate builder. It
performs its own file parsing, endian decoding, lookup-index resolution,
semantic validation, and byte-diff mapping. It never opens hardware interfaces.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable
import hashlib
import json
import math

__version__ = "1.0.0"

EQ_FILTER_NAMES = ("PEQ", "LS6", "LS12", "HS6", "HS12")
XOVER_FILTER_NAMES = (
    "12db-Bworth", "12db-LR", "12db-Bessel",
    "18db-Bworth", "18db-LR", "18db-Bessel",
    "24db-Bworth", "24db-LR", "24db-Bessel",
    "48db-Bworth", "48db-LR", "48db-Bessel",
)

# Explicitly opaque offsets from the frozen QA baseline. These are not decoded
# or edited. 170..189 are separately reported as unclassified payload bytes.
OPAQUE_OFFSETS = (
    11, 16, 21, 25, 27, 28, 29, 30, 31, 32, 33,
    *range(146, 170), 210, 211,
)
OPAQUE_GROUPS = (
    (11, 11, "Opaque byte 11"),
    (16, 16, "Opaque byte 16"),
    (21, 21, "Opaque byte 21"),
    (25, 25, "Opaque byte 25"),
    (27, 33, "Opaque bytes 27–33"),
    (146, 169, "Opaque bytes 146–169 (additional EQ-like block; not decoded)"),
    (210, 211, "Opaque trailer bytes 210–211"),
)


class DecodeError(ValueError):
    """Raised when the physical .datdsp text/binary envelope is malformed."""


@dataclass(frozen=True)
class LookupTables:
    frequency_hz: tuple[float, ...]
    gain_db: tuple[float, ...]
    q: tuple[float, ...]

    @classmethod
    def from_file(cls, path: Path | str | None = None) -> "LookupTables":
        source = Path(path) if path is not None else Path(__file__).with_name("saxx_lookup_tables.json")
        try:
            document = json.loads(source.read_text(encoding="utf-8"))
            section = document["tables"]
            arrays: dict[str, tuple[float, ...]] = {}
            for table_name in ("frequency_hz", "gain_db", "q"):
                table = section[table_name]
                values = table["values"] if isinstance(table, dict) else table
                if not isinstance(values, list) or len(values) == 0:
                    raise DecodeError(f"Lookup table {table_name!r} is missing or empty.")
                converted: list[float] = []
                for position, value in enumerate(values):
                    if isinstance(value, bool) or not isinstance(value, (int, float)):
                        raise DecodeError(f"Lookup table {table_name!r} has a non-numeric value at {position}.")
                    number = float(value)
                    if not math.isfinite(number):
                        raise DecodeError(f"Lookup table {table_name!r} has a non-finite value at {position}.")
                    converted.append(number)
                if any(left >= right for left, right in zip(converted, converted[1:])):
                    raise DecodeError(f"Lookup table {table_name!r} is not strictly ascending.")
                arrays[table_name] = tuple(converted)
            expected = {"frequency_hz": 244, "gain_db": 181, "q": 79}
            for name, count in expected.items():
                if len(arrays[name]) != count:
                    raise DecodeError(f"Lookup table {name!r} has {len(arrays[name])} entries; expected {count}.")
            return cls(**arrays)
        except OSError as exc:
            raise DecodeError(f"Cannot read lookup table file: {source}: {exc}") from exc
        except (KeyError, TypeError, json.JSONDecodeError) as exc:
            raise DecodeError(f"Invalid lookup table document: {exc}") from exc


@dataclass(frozen=True)
class ParsedFile:
    raw_file: bytes
    data: bytes
    sha256: str
    path: str | None = None


def _u16_le(data: bytes, offset: int) -> int:
    # Deliberately implemented locally rather than using the builder helper.
    return data[offset] | (data[offset + 1] << 8)


def parse_file(path: Path | str) -> ParsedFile:
    file_path = Path(path)
    try:
        raw = file_path.read_bytes()
    except OSError as exc:
        raise DecodeError(f"Cannot read profile {file_path}: {exc}") from exc
    return parse_file_bytes(raw, str(file_path))


def parse_file_bytes(raw: bytes, path: str | None = None) -> ParsedFile:
    if not isinstance(raw, bytes):
        raise DecodeError("Input file data must be bytes.")
    if len(raw) != 426:
        raise DecodeError(f"Profile must be exactly 426 bytes; received {len(raw)}.")
    if raw[-2:] != b"\r\n":
        raise DecodeError("Profile must end with CRLF (0D 0A).")
    try:
        chars = raw[:-2].decode("ascii")
    except UnicodeDecodeError as exc:
        raise DecodeError("Profile body is not ASCII text.") from exc
    if len(chars) != 424:
        raise DecodeError(f"Expected 424 hexadecimal characters; received {len(chars)}.")
    if any(ch not in "0123456789abcdefABCDEF" for ch in chars):
        raise DecodeError("Profile body contains a non-hexadecimal character.")
    # Decode pairs explicitly; this is intentionally independent of builder.fromhex.
    octets = bytearray(212)
    for index in range(212):
        pair = chars[index * 2:index * 2 + 2]
        octets[index] = int(pair, 16)
    data = bytes(octets)
    if data[0:4] != bytes((0xA5, 0xA5, 0xA5, 0x00)):
        raise DecodeError("Unexpected file magic in bytes 0–3.")
    if data[6] != 0x00 or data[7] != 0x02:
        raise DecodeError("Unsupported format marker in bytes 6–7; expected 00 02.")
    if data[9] != 0xC8:
        raise DecodeError("Unexpected payload length marker in byte 9; expected C8 (200).")
    return ParsedFile(raw, data, hashlib.sha256(raw).hexdigest(), path)


def _lookup(table: tuple[float, ...], index: int, field: str, offset: int, issues: list[str]) -> dict[str, Any]:
    if index < 0 or index >= len(table):
        issues.append(f"{field}: lookup index {index} at byte {offset} is outside 0..{len(table)-1}.")
        return {"value": None, "index": index, "valid": False, "raw": f"{index:02X}"}
    return {"value": table[index], "index": index, "valid": True, "raw": f"{index:02X}"}


def _bool_byte(value: int, field: str, offset: int, true_label: str, false_label: str, issues: list[str]) -> dict[str, Any]:
    if value not in (0, 1):
        issues.append(f"{field}: byte {offset} has invalid boolean code 0x{value:02X}; expected 00 or 01.")
        return {"value": None, "display": f"INVALID (0x{value:02X})", "raw": f"{value:02X}", "valid": False, "byte_offsets": [offset]}
    truth = value == 1
    return {"value": truth, "display": true_label if truth else false_label, "raw": f"{value:02X}", "valid": True, "byte_offsets": [offset]}


def _u16_lookup(data: bytes, offset: int, table: tuple[float, ...], field: str, issues: list[str]) -> dict[str, Any]:
    value = _u16_le(data, offset)
    item = _lookup(table, value, field, offset, issues)
    item["byte_offsets"] = [offset, offset + 1]
    item["raw_u16"] = value
    return item


def _field(value: Any, raw: Any, offsets: Iterable[int], display: str | None = None, valid: bool = True) -> dict[str, Any]:
    result: dict[str, Any] = {"value": value, "raw": raw, "byte_offsets": list(offsets), "valid": bool(valid)}
    if display is not None:
        result["display"] = display
    return result


def decode_parsed(parsed: ParsedFile, tables: LookupTables | None = None) -> dict[str, Any]:
    lut = tables if tables is not None else LookupTables.from_file()
    b = parsed.data
    issues: list[str] = []

    # Header metadata. Byte 5 is shown as the observed profile-slot identifier;
    # the decoder does not assume a particular slot numbering policy.
    header = {
        "magic": b[0:4].hex(" ").upper(),
        "product_marker": _field(b[4], f"{b[4]:02X}", [4]),
        "slot_marker": _field(b[5], f"{b[5]:02X}", [5]),
        "format_marker": _field(b[6:8].hex().upper(), b[6:8].hex().upper(), [6, 7]),
        "header_flag": _field(b[8], f"{b[8]:02X}", [8]),
        "payload_length": _field(b[9], f"{b[9]:02X}", [9]),
    }

    name_valid = True
    try:
        name_raw = b[190:210]
        name_text = name_raw.decode("ascii")
        name_value = name_text.rstrip(" \x00")
        if any((ch < " " and ch != "\x00") or ord(ch) > 0x7E for ch in name_text):
            issues.append("Profile name contains non-printable or non-ASCII bytes.")
            name_valid = False
    except UnicodeDecodeError:
        name_raw = b[190:210]
        name_value = None
        name_valid = False
        issues.append("Profile name bytes 190–209 are not valid ASCII.")

    mute = _bool_byte(b[10], "Mute", 10, "On", "Off", issues)
    out_raw = _u16_le(b, 12)
    if out_raw <= 100:
        output_gain = _field(out_raw - 90, out_raw, [12, 13], f"{out_raw - 90:+d} dB")
    else:
        issues.append(f"Output gain: raw code {out_raw} at bytes 12–13 is outside 0..100.")
        output_gain = _field(None, out_raw, [12, 13], f"INVALID raw={out_raw}", False)

    phase_raw = _u16_le(b, 14)
    phase_index = phase_raw // 48 if phase_raw % 48 == 0 else None
    if phase_index is not None and 0 <= phase_index <= 7:
        phase = _field(phase_index * 45, phase_raw, [14, 15], f"{phase_index * 45}°")
    else:
        issues.append(f"Phase: raw code {phase_raw} at bytes 14–15 is not one of 0,48,...,336.")
        phase = _field(None, phase_raw, [14, 15], f"INVALID raw={phase_raw}", False)

    bass_boost = _bool_byte(b[17], "Bass Boost", 17, "On", "Off", issues)
    limiter_raw = b[26]
    if limiter_raw <= 19:
        limiter = _field(limiter_raw - 19, limiter_raw, [26], f"{limiter_raw - 19} dB")
    else:
        issues.append(f"Limiter: raw code {limiter_raw} at byte 26 is outside 0..19.")
        limiter = _field(None, limiter_raw, [26], f"INVALID raw={limiter_raw}", False)

    def crossover(key: str, start: int) -> dict[str, Any]:
        freq = _lookup(lut.frequency_hz, b[start], f"{key} frequency", start, issues)
        freq["byte_offsets"] = [start]
        code = b[start + 1]
        if code < len(XOVER_FILTER_NAMES):
            filt = _field(XOVER_FILTER_NAMES[code], code, [start + 1], XOVER_FILTER_NAMES[code])
        else:
            issues.append(f"{key}: filter type code {code} at byte {start+1} is invalid.")
            filt = _field(None, code, [start + 1], f"INVALID code={code}", False)
        byp = _bool_byte(b[start + 2], f"{key} bypass", start + 2, "Bypass", "Active", issues)
        return {"frequency_hz": freq, "filter_type": filt, "bypass": byp, "enabled": None if byp["value"] is None else not byp["value"]}

    hpf = crossover("HPF", 18)
    lpf = crossover("LPF", 22)

    eq_slots: list[dict[str, Any]] = []
    for band in range(1, 15):
        start = 34 + (band - 1) * 8
        freq = _lookup(lut.frequency_hz, b[start], f"EQ {band} frequency", start, issues)
        freq["byte_offsets"] = [start]
        if band <= 9:
            type_code = b[start + 1]
            if type_code < len(EQ_FILTER_NAMES):
                type_field = _field(EQ_FILTER_NAMES[type_code], type_code, [start + 1], EQ_FILTER_NAMES[type_code])
            else:
                issues.append(f"EQ {band}: filter type code {type_code} at byte {start+1} is invalid.")
                type_field = _field(None, type_code, [start + 1], f"INVALID code={type_code}", False)
            bypass_raw = _u16_le(b, start + 4)
            if bypass_raw in (0, 1):
                bypass_field = _field(bool(bypass_raw), bypass_raw, [start + 4, start + 5], "Bypass" if bypass_raw else "Enabled")
            else:
                issues.append(f"EQ {band}: bypass code {bypass_raw} at bytes {start+4}–{start+5} is invalid (expected 0 or 1).")
                bypass_field = _field(None, bypass_raw, [start + 4, start + 5], f"INVALID raw={bypass_raw}", False)
        else:
            # UI evidence identifies bands 10–14 as fixed PEQ fields; type and
            # bypass bytes are deliberately disclosed only as raw, uneditable data.
            type_field = _field("PEQ (UI-fixed)", b[start + 1], [start + 1], "PEQ (fixed by inspected UI)")
            bypass_field = _field("not exposed", _u16_le(b, start + 4), [start + 4, start + 5], "not exposed by inspected UI")

        gain = _u16_lookup(b, start + 2, lut.gain_db, f"EQ {band} gain", issues)
        q_value = _u16_lookup(b, start + 6, lut.q, f"EQ {band} Q", issues)
        eq_slots.append({
            "band": band,
            "filter_type": type_field,
            "frequency_hz": freq,
            "gain_db": gain,
            "bypass": bypass_field,
            "q": q_value,
            "byte_range": [start, start + 7],
        })

    opaque = [{"offset": i, "hex": f"{b[i]:02X}", "group": _opaque_group(i)} for i in OPAQUE_OFFSETS]
    # Bytes 170–189 are not mapped by this QA schema, but were not classified
    # as a proven reserve/opaque field in the baseline audit. Keep that nuance.
    unclassified = {"start": 170, "end": 189, "hex": b[170:190].hex().upper(), "classification": "not decoded by this schema; no reserve claim"}

    # Explicit file-layout facts, not a firmware acceptance declaration.
    if b[211] != 0xAA:
        issues.append(f"Trailer byte 211 is 0x{b[211]:02X}; reference profiles show AA, but this byte is left opaque.")

    return {
        "decoder_version": __version__,
        "source_file": parsed.path,
        "file_size": len(parsed.raw_file),
        "file_sha256": parsed.sha256,
        "decoded_bytes": len(b),
        "header": header,
        "profile_name": _field(name_value, name_raw.hex().upper(), range(190, 210), name_value if name_value is not None else "INVALID", name_valid),
        "parameters": {
            "mute": mute,
            "output_gain_db": output_gain,
            "phase_deg": phase,
            "bass_boost": bass_boost,
            "limiter_db": limiter,
            "hpf": hpf,
            "lpf": lpf,
            "eq": eq_slots,
        },
        "opaque_bytes": opaque,
        "unclassified_payload": unclassified,
        "issues": issues,
        "valid_semantics": len(issues) == 0,
        "raw_hex": b.hex().upper(),
    }


def _opaque_group(offset: int) -> str:
    for start, end, label in OPAQUE_GROUPS:
        if start <= offset <= end:
            return label
    return "opaque"


def decode_file(path: Path | str, lookup_path: Path | str | None = None) -> dict[str, Any]:
    parsed = parse_file(path)
    tables = LookupTables.from_file(lookup_path)
    return decode_parsed(parsed, tables)


def decode_bytes(raw_file: bytes, lookup_path: Path | str | None = None) -> dict[str, Any]:
    parsed = parse_file_bytes(raw_file)
    tables = LookupTables.from_file(lookup_path)
    return decode_parsed(parsed, tables)


def _value_string(field: dict[str, Any], suffix: str = "") -> str:
    value = field.get("display")
    if value is None:
        value = field.get("value")
    if value is None:
        value = "unbekannt"
    return f"{value}{suffix}"


def flattened_fields(decoded: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Return display fields with raw offsets, used by inspector and tests."""
    p = decoded["parameters"]
    result: dict[str, dict[str, Any]] = {"Profilname": decoded["profile_name"]}
    result.update({
        "Mute": p["mute"],
        "Output Gain": p["output_gain_db"],
        "Phase": p["phase_deg"],
        "Bass Boost": p["bass_boost"],
        "Limiter": p["limiter_db"],
    })
    for key in ("hpf", "lpf"):
        item = p[key]
        label = key.upper()
        result[f"{label} Frequenz"] = item["frequency_hz"]
        result[f"{label} Filtertyp"] = item["filter_type"]
        result[f"{label} Zustand"] = item["bypass"]
    for slot in p["eq"]:
        band = slot["band"]
        result[f"EQ {band} Frequenz"] = slot["frequency_hz"]
        result[f"EQ {band} Gain"] = slot["gain_db"]
        result[f"EQ {band} Q"] = slot["q"]
        if band <= 9:
            result[f"EQ {band} Filtertyp"] = slot["filter_type"]
            result[f"EQ {band} Enable/Bypass"] = slot["bypass"]
    return result


def diff_profiles(left: dict[str, Any], right: dict[str, Any]) -> list[dict[str, Any]]:
    """Compare two decoded profiles; emit only semantic or raw-byte changes."""
    left_data = bytes.fromhex(left["raw_hex"])
    right_data = bytes.fromhex(right["raw_hex"])
    changed_offsets = {i for i, (x, y) in enumerate(zip(left_data, right_data)) if x != y}
    covered: set[int] = set()
    rows: list[dict[str, Any]] = []

    def add_row(label: str, a: dict[str, Any], b: dict[str, Any]) -> None:
        offsets = sorted(set(a.get("byte_offsets", [])) | set(b.get("byte_offsets", [])))
        affected = [i for i in offsets if i in changed_offsets]
        if not affected:
            return
        covered.update(affected)
        rows.append({
            "parameter": label,
            "left": a.get("display", a.get("value")),
            "right": b.get("display", b.get("value")),
            "changed_byte_positions_0_based": affected,
            "left_hex": " ".join(f"{left_data[i]:02X}" for i in affected),
            "right_hex": " ".join(f"{right_data[i]:02X}" for i in affected),
        })

    lf = flattened_fields(left)
    rf = flattened_fields(right)
    for label in lf.keys() & rf.keys():
        add_row(label, lf[label], rf[label])
    # Header bytes not represented in editable fields.
    header_fields = (
        ("Header product marker", [4]), ("Header slot marker", [5]),
        ("Header flag", [8]),
    )
    for label, offsets in header_fields:
        if any(i in changed_offsets for i in offsets):
            rows.append({"parameter": label, "left": [f"{left_data[i]:02X}" for i in offsets], "right": [f"{right_data[i]:02X}" for i in offsets], "changed_byte_positions_0_based": [i for i in offsets if i in changed_offsets], "left_hex": " ".join(f"{left_data[i]:02X}" for i in offsets if i in changed_offsets), "right_hex": " ".join(f"{right_data[i]:02X}" for i in offsets if i in changed_offsets)})
            covered.update(i for i in offsets if i in changed_offsets)
    # All remaining changed positions are opaque/unmapped. Report individually.
    for offset in sorted(changed_offsets - covered):
        rows.append({
            "parameter": f"Opaque / unclassified byte {offset}",
            "left": f"0x{left_data[offset]:02X}",
            "right": f"0x{right_data[offset]:02X}",
            "changed_byte_positions_0_based": [offset],
            "left_hex": f"{left_data[offset]:02X}",
            "right_hex": f"{right_data[offset]:02X}",
        })
    rows.sort(key=lambda row: (min(row["changed_byte_positions_0_based"]), row["parameter"]))
    return rows


def inspect_summary(decoded: dict[str, Any]) -> list[tuple[str, str, str, str]]:
    """Create a stable table: label, value, byte offsets, status."""
    rows: list[tuple[str, str, str, str]] = []
    def add(label: str, item: dict[str, Any]) -> None:
        offsets = ",".join(str(i) for i in item.get("byte_offsets", []))
        status = "OK" if item.get("valid", True) else "INVALID"
        rows.append((label, _value_string(item), offsets, status))

    add("Profilname", decoded["profile_name"])
    params = decoded["parameters"]
    for label, key in (("Mute", "mute"), ("Output Gain", "output_gain_db"), ("Phase", "phase_deg"), ("Bass Boost", "bass_boost"), ("Limiter", "limiter_db")):
        add(label, params[key])
    for key in ("hpf", "lpf"):
        node = params[key]
        add(f"{key.upper()} Frequenz", node["frequency_hz"])
        add(f"{key.upper()} Filtertyp", node["filter_type"])
        add(f"{key.upper()} Zustand", node["bypass"])
    for slot in params["eq"]:
        band = slot["band"]
        add(f"EQ {band} Frequenz", slot["frequency_hz"])
        add(f"EQ {band} Filtertyp", slot["filter_type"])
        add(f"EQ {band} Gain", slot["gain_db"])
        add(f"EQ {band} Q", slot["q"])
        if band <= 9:
            add(f"EQ {band} Enable/Bypass", slot["bypass"])
        else:
            rows.append((f"EQ {band} Enable/Bypass", "nicht als UI-Steuerung ausgewiesen", f"{slot['bypass']['byte_offsets'][0]},{slot['bypass']['byte_offsets'][1]}", "opaque-to-UI"))
    return rows


def settings_lines(path: Path | str) -> list[str]:
    """Klartext-Zeilen fuer die REW-Notes (wirft DecodeError bei ungueltiger Datei)."""
    d = decode_file(path)
    p = d["parameters"]

    def v(item: dict[str, Any]) -> str:
        return _value_string(item)

    def xo(item: dict[str, Any]) -> str:
        state = "aktiv" if item["enabled"] else "Bypass"
        return f"{item['frequency_hz']['value']} Hz {v(item['filter_type'])} ({state})"

    out = [
        f"Saxx-Datei: {Path(path).name} (sha256 {d['file_sha256'][:12]}), Profil {d['profile_name'].get('display')}",
        f"Saxx Pegel {v(p['output_gain_db'])}, Phase {v(p['phase_deg'])}, Mute {v(p['mute'])}, "
        f"Bass Boost {v(p['bass_boost'])}, Limiter {v(p['limiter_db'])}",
        f"Saxx Highpass: {xo(p['hpf'])}",
        f"Saxx Lowpass: {xo(p['lpf'])}",
    ]
    for eq in p["eq"]:
        band, gain = eq["band"], eq["gain_db"]["value"]
        kind = v(eq["filter_type"]) if band <= 9 else "PEQ"
        desc = (f"{kind} {eq['frequency_hz']['value']} Hz {gain:+.1f} dB Q {eq['q']['value']}"
                if gain is not None else "ungueltig")
        if band <= 9:
            if eq["bypass"]["value"]:
                desc = "Bypass"
        elif gain == 0:
            continue  # Baender 10-14 haben kein Bypass-Feld; 0 dB = ohne Wirkung
        out.append(f"Saxx EQ{band}: {desc}")
    out.extend(f"Saxx Hinweis: {issue}" for issue in d["issues"])
    return out

"""Tests fuer apo_export.py (Issue #60; synthetische Daten)."""

import copy

import numpy as np
import pytest

from spatial_analyzer.apo_export import ApoExportError, build_apo_text, export_apo_txt
from spatial_analyzer.biquad_preview import PeakingFilter, response_complex
from spatial_analyzer.eq_solver import NoHarmResult, NoHarmStatus
from spatial_analyzer.filter_export import is_device_released

from tests.test_filter_export import _kef_doc, _sub_doc


def _released(filters=None):
    doc = _kef_doc(filters)
    assert is_device_released(doc)  # Voraussetzung der Tests
    return doc


def _parse(text):
    """Liest Preamp und Filter je Kanal zurueck (wie ein APO-Leser)."""
    preamp, chan, out = None, None, {}
    for line in text.splitlines():
        if line.startswith("#") or not line.strip():
            continue
        if line.startswith("Preamp:"):
            preamp = float(line.split()[1])
        elif line.startswith("Channel:"):
            chan = line.split()[1]
            out[chan] = []
        elif line.startswith("Filter"):
            t = line.split()
            code, fc, gain, q = t[3], float(t[5]), float(t[8]), float(t[11])
            typ = {"PK": "peq", "LS": "lowshelf", "HS": "highshelf"}[code]
            out[chan].append(PeakingFilter(typ, fc, gain, q))
    return preamp, out


def test_released_kef_export_has_expected_format_and_no_comments():
    text = build_apo_text(_released())
    lines = text.splitlines()
    assert lines[0] == "Preamp: 0.00 dB"  # reine Absenkung: kein Pegelplus
    assert lines[1] == "Channel: L"
    assert lines[2] == "Filter 1: ON PK Fc 100.00 Hz Gain -4.00 dB Q 1.000"
    assert "Channel: R" in lines
    assert not any(line.startswith("#") for line in lines)
    assert text.endswith("\n") and "\r" not in text


def _assert_no_clip(preamp, ch):
    grid = np.geomspace(5.0, 21000.0, 8000)
    for filters in ch.values():
        mag = 20 * np.log10(np.abs(response_complex(filters, 48000.0, grid)))
        assert preamp + float(mag.max()) <= 1e-9


def test_boost_filters_get_negative_preamp_even_unreleased():
    filters = [PeakingFilter("peq", 100.004, 3.004, 1.0004), PeakingFilter("lowshelf", 60.0, 2.0, 0.7)]
    doc = _kef_doc(filters, no_harm=NoHarmResult(NoHarmStatus.SAFE, "x", 5))
    preamp, ch = _parse(build_apo_text(doc, allow_unreleased=True))
    assert preamp < 0
    _assert_no_clip(preamp, ch)


def test_unreleased_is_refused_by_default():
    doc = _kef_doc(no_harm=NoHarmResult(NoHarmStatus.UNSAFE, "x", 5))
    assert not is_device_released(doc)
    with pytest.raises(ApoExportError, match="nicht freigegeben"):
        build_apo_text(doc)


def test_unreleased_with_flag_is_marked_in_header():
    doc = _kef_doc(no_harm=NoHarmResult(NoHarmStatus.INCONCLUSIVE, "x", 5))
    text = build_apo_text(doc, allow_unreleased=True)
    assert text.splitlines()[0].startswith("# NICHT FREIGEGEBEN")
    assert "do_no_harm=INCONCLUSIVE" in text


def test_subwoofer_target_never_exports():
    with pytest.raises(ApoExportError, match="nur fuer KEF"):
        build_apo_text(_sub_doc(), allow_unreleased=True)


def test_invalid_document_is_rejected():
    bad = copy.deepcopy(_released())
    bad["approval"]["do_no_harm"] = "UNSAFE"  # RELEASED bleibt gesetzt: Widerspruch
    with pytest.raises(Exception):
        build_apo_text(bad)


def test_one_empty_channel_is_skipped_not_exported_as_empty_section():
    f = [PeakingFilter("peq", 100.0, -4.0, 1.0)]
    doc = _kef_doc(f, no_harm=NoHarmResult(NoHarmStatus.SAFE, "x", 5))
    doc["filters"]["eq_proposals_r"] = []
    text = build_apo_text(doc, allow_unreleased=True)
    assert "Channel: L" in text and "Channel: R" not in text


def test_no_filters_raises():
    doc = _kef_doc([], no_harm=NoHarmResult(NoHarmStatus.SAFE, "x", 5), intentional_flat=True)
    with pytest.raises(ApoExportError, match="Keine Filter"):
        build_apo_text(doc, allow_unreleased=True)


def test_file_written_utf8_lf_and_no_silent_overwrite(tmp_path):
    p = tmp_path / "x.txt"
    text = export_apo_txt(p, _released())
    assert p.read_bytes() == text.encode("utf-8") and b"\r" not in p.read_bytes()
    with pytest.raises(ApoExportError, match="existiert bereits"):
        export_apo_txt(p, _released())
    export_apo_txt(p, _released(), overwrite=True)


def test_cli_refuses_unreleased_and_writes_released(tmp_path, capsys):
    from spatial_analyzer.cli import main
    from spatial_analyzer.filter_export import write_filter_export

    ok, bad = tmp_path / "ok.json", tmp_path / "bad.json"
    write_filter_export(ok, _released())
    write_filter_export(bad, _kef_doc(no_harm=NoHarmResult(NoHarmStatus.UNSAFE, "x", 5)))
    out = tmp_path / "out.txt"
    assert main(["apo-export", str(bad), str(out)]) == 1
    assert not out.exists()
    assert main(["apo-export", str(ok), str(out)]) == 0
    assert out.read_text(encoding="utf-8").startswith("Preamp:")
    assert main(["apo-export", str(ok), str(out)]) == 1  # kein stilles Ueberschreiben

"""Tests fuer den Mosconi-SD4-Schreiber (nur synthetische Vorlagen, keine echten Geraetedateien)."""

import math

import pytest

from spatial_analyzer.adapters.mosconi_pico.sd4 import (
    PARAM_OFFSET,
    PROVEN_CHANNEL_SLOT,
    SD4_LINES,
    Sd4Error,
    export_peq_sd4,
    parse_sd4_text,
    patch_peq,
    read_sd4,
    write_sd4,
)


def _start(slot, band):
    return 9312 + 320 * slot + 32 * band


def _template():
    lines = ["0"] * SD4_LINES
    for i in range(64, 73):
        lines[i] = ""  # offline gespeicherte Dateien haben dort leere Zeilen
    for slot in range(10):
        for band in range(10):
            p = _start(slot, band) + PARAM_OFFSET
            lines[p] = "127"  # Band aus
            lines[p + 1], lines[p + 2] = "0", "2"
            lines[p + 9] = "251"
            for i in range(0, 20):  # Koeffizienten (neutral: nur Markierung, damit Unveraendertheit pruefbar ist)
                lines[_start(slot, band) + i] = str((slot * 7 + band + i) % 251)
    return lines


def _params(lines, slot, band):
    p = _start(slot, band) + PARAM_OFFSET
    return [int(x) if x != "" else 0 for x in lines[p:p + 12]]


def _decode(lines, slot, band):
    r = _params(lines, slot, band)
    g = r[7] * 256 + r[8]
    g = (g - 65536 if g >= 32768 else g) / 1024
    return r[0], r[3] * 256 + r[4], (r[5] * 256 + r[6]) / 1024, g


def test_peaking_matches_bytes_the_gui_accepted_in_test_T41():
    out, rep = patch_peq(_template(), {1: [{"fc_hz": 1000, "q": 1.0, "gain_db": -3.0}]})
    p = _params(out, 0, 0)
    assert (p[0], p[3], p[4], p[5], p[6], p[7], p[8]) == (134, 3, 232, 4, 0, 244, 0)  # wie T41-Eingabe
    assert rep.hardware_validated is False and rep.bands_written == 1 and rep.channels == {1: 1}


@pytest.mark.parametrize("typ,marker", [("peq", 134), ("lowshelf", 133), ("highshelf", 132)])
def test_markers_by_type(typ, marker):
    out, _ = patch_peq(_template(), {2: [{"type": typ, "fc_hz": 48, "q": 1.0, "gain_db": -6.0}]})
    assert _decode(out, 1, 0)[0] == marker


def test_roundtrip_values_and_signed_gain():
    bands = [{"fc_hz": 100, "q": 1.0, "gain_db": -3.0}, {"fc_hz": 250, "q": 2.0, "gain_db": 3.0},
             {"fc_hz": 8000, "q": 3.0, "gain_db": -12.0}, {"fc_hz": 16000, "q": 1.0, "gain_db": 0.5}]
    out, _ = patch_peq(_template(), {5: bands})
    for i, b in enumerate(bands):
        m, f, q, g = _decode(out, 6, i)
        assert (m, f, q) == (134, b["fc_hz"], b["q"]) and g == pytest.approx(b["gain_db"], abs=1 / 1024)


def test_unused_bands_of_given_channel_are_switched_off_with_zero_gain():
    t = _template()
    t[_start(0, 5) + PARAM_OFFSET] = "134"
    t[_start(0, 5) + PARAM_OFFSET + 7], t[_start(0, 5) + PARAM_OFFSET + 8] = "12", "0"  # alter aktiver Filter
    out, _ = patch_peq(t, {1: [{"fc_hz": 100, "q": 1.0, "gain_db": -3.0}]})
    m, _, _, g = _decode(out, 0, 5)
    assert m == 127 and g == 0.0


def test_only_parameter_bytes_of_target_bands_change():
    t = _template()
    out, _ = patch_peq(t, {6: [{"fc_hz": 100, "q": 1.0, "gain_db": -3.0}]})
    changed = [i for i in range(SD4_LINES) if out[i] != t[i]]
    allowed = set()
    for band in range(10):
        allowed |= set(range(_start(7, band) + PARAM_OFFSET, _start(7, band) + PARAM_OFFSET + 12))
    assert changed and set(changed) <= allowed  # keine Koeffizienten, kein anderer Slot, keine Kopfzeilen
    for band in range(10):
        s = _start(7, band)
        assert out[s:s + 20] == t[s:s + 20]


def test_bytes_not_understood_stay_as_in_template():
    t = _template()
    out, _ = patch_peq(t, {1: [{"fc_hz": 100, "q": 1.0, "gain_db": -3.0}]})
    p = _start(0, 0) + PARAM_OFFSET
    assert (out[p + 1], out[p + 2], out[p + 9]) == (t[p + 1], t[p + 2], t[p + 9])


def test_input_template_is_not_mutated():
    t = _template()
    before = list(t)
    patch_peq(t, {1: [{"fc_hz": 100, "q": 1.0, "gain_db": -3.0}]})
    assert t == before


def test_proven_channels_only():
    assert PROVEN_CHANNEL_SLOT == {1: 0, 2: 1, 5: 6, 6: 7}
    band = [{"fc_hz": 100, "q": 1.0, "gain_db": -3.0}]
    for ch in (3, 4, 7, 8, 9, 10):
        with pytest.raises(Sd4Error, match="nicht per GUI belegt"):
            patch_peq(_template(), {ch: band})
    for ch in (0, 11, -1, True, "1", 1.0):
        with pytest.raises(Sd4Error):
            patch_peq(_template(), {ch: band})


@pytest.mark.parametrize("band", [
    {"fc_hz": 10, "q": 1.0, "gain_db": 0.0}, {"fc_hz": 30000, "q": 1.0, "gain_db": 0.0},
    {"fc_hz": 100, "q": 0.1, "gain_db": 0.0}, {"fc_hz": 100, "q": 50, "gain_db": 0.0},
    {"fc_hz": 100, "q": 1.0, "gain_db": 13.0}, {"fc_hz": 100, "q": 1.0, "gain_db": -13.0},
    {"fc_hz": math.nan, "q": 1.0, "gain_db": 0.0}, {"fc_hz": math.inf, "q": 1.0, "gain_db": 0.0},
    {"fc_hz": True, "q": 1.0, "gain_db": 0.0}, {"fc_hz": "100", "q": 1.0, "gain_db": 0.0},
    {"fc_hz": 100, "q": 1.0}, {"fc_hz": 100, "q": 1.0, "gain_db": 0.0, "extra": 1},
    {"type": "lowpass", "fc_hz": 100, "q": 1.0, "gain_db": 0.0}, "x", None,
])
def test_invalid_band_is_rejected(band):
    with pytest.raises(Sd4Error):
        patch_peq(_template(), {1: [band]})


def test_too_many_bands_and_bad_container():
    band = {"fc_hz": 100, "q": 1.0, "gain_db": 0.0}
    with pytest.raises(Sd4Error):
        patch_peq(_template(), {1: [band] * 11})
    for bad in ({}, None, [], {1: None}, {1: "x"}):
        with pytest.raises(Sd4Error):
            patch_peq(_template(), bad)
    patch_peq(_template(), {1: [band] * 10})  # genau 10 ist erlaubt


def test_template_must_match_raster():
    t = _template()
    t[_start(0, 3) + PARAM_OFFSET] = "55"
    with pytest.raises(Sd4Error, match="Vorlage passt nicht zum Raster"):
        patch_peq(t, {1: [{"fc_hz": 100, "q": 1.0, "gain_db": 0.0}]})
    t2 = _template()
    t2[_start(0, 0) + PARAM_OFFSET] = ""
    with pytest.raises(Sd4Error):
        patch_peq(t2, {1: [{"fc_hz": 100, "q": 1.0, "gain_db": 0.0}]})
    with pytest.raises(Sd4Error, match="65536"):
        patch_peq(["0"] * 10, {1: [{"fc_hz": 100, "q": 1.0, "gain_db": 0.0}]})


@pytest.mark.parametrize("text", ["", "1\r\n" * 10, ("1\r\n" * SD4_LINES).replace("1", "256", 1), ("1\r\n" * SD4_LINES).replace("1", "-1", 1),
                                  ("1\r\n" * SD4_LINES).replace("1", "x", 1), ("1\n" * SD4_LINES)])
def test_parse_rejects_invalid_text(text):
    with pytest.raises(Sd4Error):
        parse_sd4_text(text)


def test_files_crlf_no_overwrite_and_never_the_template(tmp_path):
    t = tmp_path / "vorlage.SD4"
    write_sd4(t, _template())
    assert t.read_bytes().endswith(b"\r\n") and t.read_bytes().count(b"\r\n") == SD4_LINES
    assert read_sd4(t) == _template()
    out = tmp_path / "neu.SD4"
    rep = export_peq_sd4(t, out, {1: [{"fc_hz": 100, "q": 1.0, "gain_db": -3.0}]})
    assert rep.hardware_validated is False and out.exists()
    with pytest.raises(Sd4Error, match="existiert bereits"):
        export_peq_sd4(t, out, {1: [{"fc_hz": 100, "q": 1.0, "gain_db": -3.0}]})
    export_peq_sd4(t, out, {1: [{"fc_hz": 200, "q": 1.0, "gain_db": -3.0}]}, overwrite=True)
    with pytest.raises(Sd4Error, match="Vorlage"):
        export_peq_sd4(t, t, {1: [{"fc_hz": 100, "q": 1.0, "gain_db": -3.0}]}, overwrite=True)
    assert read_sd4(t) == _template()  # Original unveraendert


def test_failed_export_leaves_no_file(tmp_path):
    t = tmp_path / "vorlage.SD4"
    write_sd4(t, _template())
    out = tmp_path / "neu.SD4"
    with pytest.raises(Sd4Error):
        export_peq_sd4(t, out, {3: [{"fc_hz": 100, "q": 1.0, "gain_db": 0.0}]})
    assert not out.exists()


def test_cli_writes_copy_and_refuses_unproven_channel(tmp_path, capsys):
    import json

    from spatial_analyzer.cli import main

    t = tmp_path / "vorlage.SD4"
    write_sd4(t, _template())
    ok = tmp_path / "ok.json"
    ok.write_text(json.dumps({"peq": {"1": [{"fc_hz": 100, "q": 1.0, "gain_db": -3.0}]}}), encoding="utf-8")
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"peq": {"3": [{"fc_hz": 100, "q": 1.0, "gain_db": -3.0}]}}), encoding="utf-8")
    out = tmp_path / "out.SD4"
    assert main(["mosconi-sd4", str(t), str(out), str(bad)]) == 1 and not out.exists()
    assert main(["mosconi-sd4", str(t), str(out), str(ok)]) == 0 and out.exists()
    assert "Hinweis" in capsys.readouterr().out
    assert main(["mosconi-sd4", str(t), str(out), str(ok)]) == 1  # kein stilles Ueberschreiben
    assert read_sd4(t) == _template()

"""Silent file checks. All WAV payloads are synthetic digital silence."""

import json
import wave

import pytest

from spatial_analyzer import cli, compare, filter_export, mitschnitt, validator
from spatial_analyzer.session_checklist import Room


@pytest.mark.parametrize("cut", [3, 6, 27, 31, 65])
def test_incomplete_wave_is_not_a_shorter_observation(tmp_path, cut):
    filename = tmp_path / "recording.wav"
    with wave.open(str(filename), "wb") as w:
        w.setparams((1, 3, 48000, 0, "NONE", ""))
        w.writeframes(bytes(30))
    x, fs = mitschnitt.lies_wav24(filename)
    assert len(x) == 10 and not x.any() and fs == 48000
    raw = filename.read_bytes()[:-cut]
    filename.write_bytes(raw)
    with pytest.raises(ValueError, match="WAV"):
        mitschnitt.lies_wav24(filename)
    assert filename.read_bytes() == raw


@pytest.mark.parametrize("table", [
    "", "other\n1\n", "freq_hz,averaged_spl_db,freq_hz\n20,30,40\n",
    "freq_hz,averaged_spl_db\n", "freq_hz,averaged_spl_db\n20\n",
    "freq_hz,averaged_spl_db\n20,60,99\n21,60,99\n",
    "freq_hz,averaged_spl_db\n20,nan\n21,60\n",
    "freq_hz,averaged_spl_db\n20,65\n20,64\n",
    "freq_hz,averaged_spl_db\n20,65\n21," + "x" * 1048576,
])
def test_wrong_table_never_supplies_a_delta(tmp_path, table):
    path = tmp_path / "input.csv"
    path.write_text(table, encoding="utf-8")
    with pytest.raises(ValueError, match="Tabelle"):
        compare._read_frequency_table(path)


def test_invalid_text_is_an_input_error(tmp_path):
    path = tmp_path / "input.json"
    path.write_bytes(b"\xff\xfe{")
    assert validator.has_errors(validator.validate_file(path))
    with pytest.raises(filter_export.FilterExportError):
        filter_export.load_filter_export(path)


def test_wrong_room_file_has_a_clear_error(tmp_path):
    path = tmp_path / "Raum.json"
    path.write_text('{"room": 3}', encoding="utf-8")
    with pytest.raises(ValueError, match="Raum.json"):
        Room.load(path)


@pytest.mark.parametrize("payload", [[], {"other": 1}, {"messwerte": {}, "modellannahmen": 4}])
def test_wrong_report_rejected_by_compare_cli(tmp_path, capsys, payload):
    (tmp_path / "report.json").write_text(json.dumps(payload), encoding="utf-8")
    path = str(tmp_path)
    assert cli.main(["compare", path, path, str(tmp_path / "out")]) == 1
    assert "report.json" in capsys.readouterr().out
    assert not (tmp_path / "out/compare_report.json").exists()

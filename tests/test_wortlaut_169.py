"""Issue #169 (R7): Wortlaut der Diagnose trennt Messung, Modell und Deutung (W1, W3, W4, W5, W6)."""

import json

from spatial_analyzer import cli
from spatial_analyzer.eq_solver import NoHarmResult, NoHarmStatus
from spatial_analyzer.pipeline import run_pipeline
from spatial_analyzer.reporting import (
    CHANNEL_ONLY_NOTE,
    LR_CHECKED_NOTE,
    MODE_LABEL_NOTE,
    channel_scope_note,
    release_banner,
)
import tests.test_pipeline as tp
from tests.test_pipeline import _write_input, _write_synthetic_input


def _run(tmp_path, capsys):
    _write_synthetic_input(tmp_path / "in.json", {"import_status": "GUELTIG"})
    assert cli.main(["analyze", str(tmp_path / "in.json"), str(tmp_path / "out")]) == 0
    out = capsys.readouterr().out
    html = (tmp_path / "out" / "report.html").read_text(encoding="utf-8")
    rep = json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8"))
    return out, html, rep


def test_no_confirmation_wording_for_candidates(tmp_path, capsys):
    out, html, rep = _run(tmp_path, capsys)
    for text in (out, html):
        assert "Bestaetigte Modenkandidaten" not in text  # W1/W3
        assert "Abkling-bestaetigt" not in text  # W4
    assert "Modenkandidaten gefunden (nicht bestaetigt)" in out
    # Pipeline liefert kanalgetrennte Kandidaten: beide Ueberschriften, Erklaerung im Banner.
    assert "Modenkandidaten L (nicht bestaetigt)" in html and "Modenkandidaten R (nicht bestaetigt)" in html
    assert MODE_LABEL_NOTE in html
    assert "kein Nachweis" in MODE_LABEL_NOTE and "axialen Mode aus den eingegebenen Raummassen" in MODE_LABEL_NOTE
    assert "einzelnen Positionen" in MODE_LABEL_NOTE and "widerlegt eine Mode nicht" in MODE_LABEL_NOTE
    assert MODE_LABEL_NOTE in rep["diagnose_bass"]["hinweis"]


def test_channel_only_note_without_lr(tmp_path, capsys):
    out, html, rep = _run(tmp_path, capsys)  # W5
    assert f"Hinweis: {CHANNEL_ONLY_NOTE}" in out
    assert CHANNEL_ONLY_NOTE in html
    assert CHANNEL_ONLY_NOTE in rep["diagnose_bass"]["hinweis"]


def test_channel_note_with_evaluated_lr(tmp_path):
    positions = tp.TestRunPipelineLrSumCheck()._positions(lr_offset_db=0.0)
    _write_input(tmp_path / "in.json", positions)
    report = run_pipeline(tmp_path / "in.json", tmp_path / "out")
    assert "band_hz" in report.lr_sum_check
    html = (tmp_path / "out" / "report.html").read_text(encoding="utf-8")
    assert LR_CHECKED_NOTE in html and CHANNEL_ONLY_NOTE not in html


def test_channel_note_when_lr_skipped():
    # UEBERSPRUNGEN (auch ohne lr moeglich) ist keine ausgewertete L+R-Messung.
    assert channel_scope_note({"status": "UEBERSPRUNGEN", "grund": "x"}) == CHANNEL_ONLY_NOTE
    assert channel_scope_note(None) == CHANNEL_ONLY_NOTE
    assert channel_scope_note({"status": "OFFEN", "band_hz": [30.0, 150.0]}) == LR_CHECKED_NOTE


def test_safe_text_names_scope():
    text = release_banner(NoHarmResult(NoHarmStatus.SAFE, "ok", 3))[1]  # W6
    assert "an 3 Messpositionen" in text and "nicht am Geraet bestaetigt" in text
    assert "Bass-Raummittel" in text and "schmalbandiger Schaden" in text
    for status in (NoHarmStatus.UNSAFE, NoHarmStatus.INCONCLUSIVE):
        assert "NICHT FREIGEGEBEN" in release_banner(NoHarmResult(status, "Grund", 4))[1]

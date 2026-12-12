"""Issue #169 (R7): Wortlaut der Diagnose trennt Messung, Modell und Deutung (W1, W3, W4, W5, W6)."""

import json

from spatial_analyzer import cli
from spatial_analyzer.eq_solver import NoHarmResult, NoHarmStatus
from spatial_analyzer.reporting import CHANNEL_ONLY_NOTE, MODE_LABEL_NOTE, RELEASED_TEXT, release_banner
from tests.test_pipeline import _write_synthetic_input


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
    assert "Modenkandidaten (nicht bestaetigt)" in html or "Modenkandidaten L (nicht bestaetigt)" in html
    assert "kein Nachweis" in MODE_LABEL_NOTE and "axialen Mode aus den eingegebenen Raummassen" in MODE_LABEL_NOTE
    assert "einzelnen Positionen" in MODE_LABEL_NOTE and "nicht widerlegen" in MODE_LABEL_NOTE
    assert MODE_LABEL_NOTE in rep["diagnose_bass"]["hinweis"]


def test_channel_only_note_without_lr(tmp_path, capsys):
    out, html, rep = _run(tmp_path, capsys)  # W5
    assert rep["konsistenzpruefung"]["lr_summe"] is None
    assert f"Hinweis: {CHANNEL_ONLY_NOTE}" in out
    assert CHANNEL_ONLY_NOTE in html
    assert CHANNEL_ONLY_NOTE in rep["diagnose_bass"]["hinweis"]


def test_safe_text_names_scope():
    text = release_banner(NoHarmResult(NoHarmStatus.SAFE, "ok", 4))[1]  # W6
    assert text == RELEASED_TEXT
    assert "Bass-Raummittel" in text and "schmalbandiger Schaden" in text and "Messpositionen" in text
    for status in (NoHarmStatus.UNSAFE, NoHarmStatus.INCONCLUSIVE):
        assert "NICHT FREIGEGEBEN" in release_banner(NoHarmResult(status, "Grund", 4))[1]

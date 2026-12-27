"""Safety checks on files only. Never contact REW."""
import json

import pytest

from spatial_analyzer import guided_session as g, session_gui
from tests.test_session_recovery import new_session


@pytest.mark.parametrize("option", ["--resume", "--resume-latest"])
@pytest.mark.parametrize("field,term", [
    ("manifest_name", "Dateiname"), ("sha256", "SHA-256"),
    ("run_id", "run_id"), ("n_entries", "n_entries"), ("absent", "Klärung"),
    ("old", "Klärung"), ("legacy", "Klärung"),
])
def test_stop_with_reason_and_originals_unchanged(tmp_path, capsys, field, term, option):
    path = tmp_path / "B1_manifest.json"
    new_session().write(path)
    side = g.integrity_sidecar_path(path)
    if field in ("absent", "old", "legacy"):
        side.unlink()
        if field == "old":
            path.write_text(json.dumps(new_session().to_dict()))
        if field == "legacy":
            path.write_text(json.dumps(dict(profile="wohnzimmer", dry_run=True, entries=[])))
    else:
        doc = json.loads(side.read_bytes())
        doc[field] = False if field == "n_entries" else "bad"
        side.write_text(json.dumps(doc))
    before = {p: p.read_bytes() for p in tmp_path.iterdir()}
    assert g.main([option, str(path if option == "--resume" else tmp_path), "--dry-run",
                   "--door-state", "zu", "--saxx-lpf", "aus", "--dynamic-eq", "aus"]) == 2
    assert term in capsys.readouterr().out
    assert {p: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()} == before
    assert g.latest_manifest(tmp_path) == path


def test_setup_checks_again_before_reading_rew(tmp_path, monkeypatch):
    path = tmp_path / "B1_manifest.json"
    manifest = new_session()
    manifest.block, manifest.dry_run = 1, False
    manifest.port_state = g.BLOCKS[1].port_state
    manifest.write(path)
    path.write_bytes(path.read_bytes() + b" ")
    monkeypatch.setattr(session_gui.preparation, "read",
                        lambda *a, **kw: pytest.fail("REW preparation before integrity check"))
    with pytest.raises(ValueError, match="SHA-256"):
        session_gui._read_setup(g, None, 1, 14, path, False)


@pytest.mark.parametrize("legacy", [False, True])
def test_recovery_requires_agreement_and_keeps_source(tmp_path, legacy):
    from spatial_analyzer.session_recovery import prepare

    path = tmp_path / "B1_manifest.json"
    data = dict(profile="wohnzimmer", dry_run=True, entries=[]) if legacy else new_session().to_dict()
    path.write_text(json.dumps(data))
    original = path.read_bytes()
    digest = g.integrity.checksum(original)
    folder = tmp_path / "copy"
    for sha, note in [(digest, "  "), ("x", "review")]:
        with pytest.raises(ValueError):
            prepare(path, folder, sha, note)
    assert not folder.exists()
    copy = prepare(path, folder, digest, "review")
    with pytest.raises(ValueError):
        prepare(path, folder, digest, "second")
    assert g.main(["--resume", str(copy), "--dry-run", "--door-state", "zu",
                   "--saxx-lpf", "aus", "--dynamic-eq", "aus"]) == 0
    resumed = next(folder.glob("*_fortsetzung_*.json")) if legacy else copy
    assert g.integrity.UNPROVEN in g.load_manifest(resumed).resume_warnings
    assert path.read_bytes() == original and not g.integrity_sidecar_path(path).exists()
    with pytest.raises(ValueError):
        prepare(copy, tmp_path / "other", g.integrity.checksum(copy.read_bytes()), "review")


@pytest.mark.real_discard_prompt
@pytest.mark.parametrize("option", ["--resume", "--resume-latest"])
def test_discarded_sweep_stays_in_stock_through_option_7(tmp_path, option):
    # Use the existing QC sequence. It retains every attempt, including rejected ones.
    from tests.test_guided_session import _QcClient

    client = _QcClient(timing="Keine Timing-Referenz")
    path = tmp_path / "B1_manifest.json"
    lines = []
    attempts = iter(["", "w", "", "", "q"])
    first = g.run_guided_session(g.PROFILES["wohnzimmer"], use_aba=False, client=client,
                                 manifest_path=path, notes_dir=tmp_path / "n", kef_host=None,
                                 dry_run=False, input_fn=lambda _: next(attempts), print_fn=lines.append)
    assert client.count == 2
    assert [(e.measurement_name, e.uuid, e.discarded_attempts)
            for e in first.entries] == [("P01_L", "u1", 1)]
    assert any("verworfen" in line and "In REW behalten" in line for line in lines)
    assert not any("loeschen" in line for line in lines)
    parser = g.build_parser()
    args = parser.parse_args([option, str(path if option == "--resume" else tmp_path)])
    manifest = g._resume_for_start(parser, args, lines.append)
    assert manifest is not None
    client.calls = 0  # first read returns the unchanged stock u0, u1
    answers = iter(["w", "", "", "q"])
    prompts = []

    def answer(prompt):
        prompts.append(prompt)
        return next(answers)

    g.run_guided_session(g.PROFILES["wohnzimmer"], use_aba=False, client=client,
                         manifest_path=path, notes_dir=tmp_path / "n", kef_host=None,
                         dry_run=False, input_fn=answer, print_fn=lines.append,
                         resume_manifest=manifest)
    assert any("(u0)" in line for line in lines)
    assert "bewusst weiter" in prompts[0]
    assert client.count == 3
    assert [(e.measurement_name, e.uuid) for e in g.load_manifest(path).entries] == [
        ("P01_L", "u1"), ("P01_R", "u2")]

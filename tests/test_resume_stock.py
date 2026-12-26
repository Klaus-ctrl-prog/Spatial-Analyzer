"""Zusätzliche REW-Messungen nach einer Pause vor dem nächsten Platz zeigen."""
import pytest

from spatial_analyzer import guided_session as gs
from tests.test_guided_session import _meta, _run, _scripted_client


@pytest.mark.parametrize("reply", ["q", "", "w"])
def test_resume_asks_before_offering_position(tmp_path, reply, monkeypatch):
    monkeypatch.setattr(gs, "prompt_keep_or_discard", lambda *args: "keep")
    profile = gs.PROFILES["wohnzimmer"]
    path = tmp_path / "pause.json"
    _run(profile, _scripted_client([[], ["saved"]], uuids=["saved"]), path, tmp_path, ["", "q"])
    manifest = gs.load_manifest(path)
    assert [e.uuid for e in manifest.entries] == ["saved"]
    stock = [_meta("saved", "Alt"), _meta("extra", "P01_R"), _meta("other", "Fremd\nTitel"), _meta("empty")]
    client = _scripted_client([[]])
    client.list_measurements = lambda: list(stock)
    events = []
    answers = iter([reply, "q"] if reply == "w" else [reply])

    def ask(prompt):
        events.append(prompt)
        return next(answers)

    gs.run_guided_session(
        profile, use_aba=False, client=client, manifest_path=path, notes_dir=tmp_path / "notes",
        kef_host=None, dry_run=False, input_fn=ask, print_fn=events.append, resume_manifest=manifest,
    )
    checkpoint, = [i for i, e in enumerate(events) if "bewusst weiter" in e]
    text = "\n".join(events[:checkpoint])
    assert "P01_R (extra)" in text and "Fremd Titel (other)" in text and "(ohne Titel) (empty)" in text
    assert "Alt (saved)" not in text and "Fortsetzung bei:" not in text
    assert any(e.startswith("Fortsetzung bei:") for e in events[checkpoint:]) == (reply == "w")
    assert [e.uuid for e in gs.load_manifest(path).entries] == ["saved"]
    assert [m.uuid for m in stock] == ["saved", "extra", "other", "empty"]


@pytest.mark.parametrize("strict", [True, False])
def test_resume_conscious_continue_keeps_known_ids(tmp_path, strict):
    known = gs.SessionManifestEntry("P01_L", "P01", "L", None, "saved", None, [], None, None, "", "test")
    manifest = gs.SessionManifest("wohnzimmer", False, "test", entries=[known])
    client = _scripted_client([["saved"], ["saved", "extra"], ["extra"]])
    questions, messages = [], []

    def check():
        return gs._plan_stock(client, manifest, tmp_path / "m.json", True, strict,
                              lambda q: questions.append(q) or "w", messages.append)

    assert [m.uuid for m in check()] == ["saved"]
    assert not questions
    assert [m.uuid for m in check()] == ["saved", "extra"]
    assert len(questions) == 1
    assert [m.uuid for m in check()] == ["extra"]
    assert len(questions) == 2 and "fehlende Messungen" in questions[-1]
    assert len(manifest.resume_warnings) == 1
    assert sum("(extra)" in m for m in messages) == 2

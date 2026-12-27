"""Wiederaufnahme nach einem abgebrochenen Schreibvorgang."""

import errno
import json
from pathlib import Path

import pytest

from spatial_analyzer import guided_session as g
from spatial_analyzer import rew_import


def new_session():
    return g.SessionManifest(
        "wohnzimmer", True, "2026-01-01T00:00:00Z", run_id="a" * 32,
        timing_qc=g.determine_timing_qc(legacy=False).to_dict(),
    )


def status(path):
    return rew_import.manifest_integrity(path, json.loads(path.read_bytes()))["status"]


@pytest.mark.parametrize("change", ["note", "name", "run", "missing", "broken", "number"])
def test_changed_session_stays_untouched(tmp_path, change):
    path = tmp_path / "session.json"
    new_session().write(path)
    side = g.integrity_sidecar_path(path)
    doc = json.loads(side.read_bytes())
    if change == "note":
        raw = json.loads(path.read_bytes())
        raw["setup_notes"] = "changed"
        path.write_text(json.dumps(raw), encoding="utf-8")
    elif change == "missing":
        side.unlink()
    elif change == "broken":
        side.write_bytes(b"{")
    else:
        key = {"name": "manifest_name", "run": "run_id", "number": "n_entries"}[change]
        doc[key] = False if change == "number" else "another"
        side.write_text(json.dumps(doc), encoding="utf-8")
    old = {p: p.read_bytes() for p in (path, side) if p.exists()}
    with pytest.raises(ValueError, match="Kopie"):
        g.load_manifest(path).write(path)
    assert {p: p.read_bytes() for p in (path, side) if p.exists()} == old
    assert any(p.read_bytes() == old[path] for p in tmp_path.glob("Konflikt-*/session.json"))


@pytest.mark.parametrize("stop", [1, 2, 3])
@pytest.mark.parametrize("after", [False, True])
def test_interrupt_before_and_after_each_publication(tmp_path, monkeypatch, stop, after):
    path = tmp_path / "session.json"
    session = new_session()
    session.write(path)
    session.setup_notes = "new"
    replace = Path.replace
    events = []

    def fail(self, target):
        events.append(target)
        if len(events) == stop and not after:
            raise OSError(errno.ENOSPC, "simulated")
        ret = replace(self, target)
        if len(events) == stop and after:
            raise OSError(errno.ENOSPC, "simulated")
        return ret

    with monkeypatch.context() as m:
        m.setattr(Path, "replace", fail)
        with pytest.raises(OSError, match="Speicherplatz"):
            session.write(path)
    recovered = g.load_manifest(path)
    assert recovered.setup_notes == ("new" if stop == 3 or (stop == 2 and after) else None)
    recovered.write(path)
    assert status(path) == "UNVERAENDERT"


@pytest.mark.parametrize("stop", [1, 2, 3])
def test_failed_flush_never_blesses_changed_notes(tmp_path, monkeypatch, stop):
    import os

    path = tmp_path / "session.json"
    session = new_session()
    session.write(path)
    session.setup_notes = "new"
    sync = os.fsync
    calls = []

    def fail(fd):
        calls.append(fd)
        if len(calls) == stop:
            raise OSError(errno.ENOSPC, "simulated")
        sync(fd)

    with monkeypatch.context() as m:
        m.setattr(os, "fsync", fail)
        with pytest.raises(OSError, match="Speicherplatz"):
            session.write(path)
    recovered = g.load_manifest(path)
    assert recovered.setup_notes == ("new" if stop == 3 else None)
    data = json.loads(path.read_bytes())
    data["setup_notes"] = "unverified"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="Kopie"):
        g.load_manifest(path).write(path)


def test_unproven_history_is_persistent(tmp_path):
    path = tmp_path / "old.json"
    path.write_text(json.dumps(new_session().to_dict()), encoding="utf-8")
    from spatial_analyzer.session_recovery import prepare

    raw = path.read_bytes()
    with pytest.raises(ValueError, match="Klärung"):
        g.load_manifest(path).write(path)
    source = path
    path = prepare(source, tmp_path / "copy", g.integrity.checksum(raw), "joint review")
    assert source.read_bytes() == raw and not g.integrity_sidecar_path(source).exists()
    assert json.loads((path.parent / "old.json.klaerung").read_bytes())["klaerung"] == "joint review"
    assert status(path) == "NICHT_NACHWEISBAR"
    for _ in range(2):
        session = g.load_manifest(path)
        session.write(path)
        assert status(path) == "NICHT_NACHWEISBAR"
        assert session.resume_warnings


def test_change_after_load_even_with_consistent_sidecar(tmp_path):
    path = tmp_path / "session.json"
    new_session().write(path)
    stale = g.load_manifest(path)
    other = g.load_manifest(path)
    other.setup_notes = "second writer"
    other.write(path)
    with pytest.raises(ValueError, match="Kopie"):
        stale.write(path)
    assert g.load_manifest(path).setup_notes == "second writer"


def test_split_notes_stop_before_next_step(tmp_path):
    path = tmp_path / "session.json"
    notes = tmp_path / "notes"

    def run(resume=None):
        return g.run_guided_session(
            g.PROFILES["wohnzimmer"], use_aba=False, client=None, manifest_path=path,
            notes_dir=notes, kef_host=None, dry_run=True, resume_manifest=resume,
            print_fn=lambda *_: None,
        )

    run()
    old = path.read_bytes()
    (notes / "P01_L.txt").write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="Notiz"):
        run(g.load_manifest(path))
    assert path.read_bytes() == old

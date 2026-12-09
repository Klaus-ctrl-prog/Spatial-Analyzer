"""Saxx-/Mosconi-Einstellungen per Anweisung + Datei (nur synthetische Dateien)."""

from __future__ import annotations

import dataclasses
import hashlib
import os

from spatial_analyzer.adapters.mosconi_pico import sd4_reader
from spatial_analyzer.adapters.saxx_ds120 import datdsp_decoder
from spatial_analyzer.device_files import capture_device_settings
from spatial_analyzer.guided_session import PROFILES, load_manifest, run_guided_session
from tests.test_guided_session import _scripted_client
from tests.test_rew_notes_writer import _RecordingWriter


def _saxx_bytes(phase_idx=3, lpf_idx=49, lpf_bypass=0, eq1_gain_idx=70) -> bytes:
    b = bytearray(212)
    b[0:4] = bytes((0xA5, 0xA5, 0xA5, 0x00))
    b[4], b[6], b[7], b[9] = 0x52, 0x00, 0x02, 0xC8
    b[12] = 90  # 0 dB
    b[14], b[15] = (phase_idx * 48) & 255, (phase_idx * 48) >> 8
    b[18], b[19], b[20] = 13, 2, 1
    b[22], b[23], b[24] = lpf_idx, 8, lpf_bypass
    b[26] = 17
    for band in range(14):
        start = 34 + band * 8
        b[start] = 12
        b[start + 2] = 120  # 0 dB
        b[start + 4] = 1 if band < 9 else 0
        b[start + 6] = 40
    b[34 + 2] = eq1_gain_idx
    b[34 + 4] = 0  # EQ1 aktiv
    b[190:210] = b"SYNTH".ljust(19) + b"\x00"
    b[211] = 0xAA
    return bytes(b).hex().upper().encode("ascii") + b"\r\n"


def _sd4_text() -> bytes:
    v = ["0"] * 65536
    # CH1 = Slot 0: Delay 1 ms, Level -1 dB, Phase 180, HP Bessel 24 dB 80 Hz
    v[1408], v[1409] = "0", "192"
    v[1280] = "26"
    v[1392] = "1"
    v[2304], v[2305], v[2306] = str(0xA0 + 4 * 4 + 1), "0", "80"
    for slot in range(12):
        v[2304 + 10 * slot + 5] = str(0xA0)  # TP aus
        if slot:
            v[2304 + 10 * slot] = str(0xA0)
    for slot in range(12):
        for band in range(10):
            v[9312 + 320 * slot + 32 * band + 20] = "127"
    a = 9312 + 20
    v[a] = "134"
    v[a + 3], v[a + 4] = "0", "100"
    v[a + 5], v[a + 6] = "8", "0"  # Q 2.0
    g = (-3 * 1024) & 0xFFFF
    v[a + 7], v[a + 8] = str(g >> 8), str(g & 255)
    return ("\r\n".join(v) + "\r\n").encode("ascii")


class TestReaders:
    def test_saxx_lines(self, tmp_path):
        f = tmp_path / "x.datdsp"
        f.write_bytes(_saxx_bytes())
        text = "\n".join(datdsp_decoder.settings_lines(f))
        assert "Profil SYNTH" in text
        assert "Phase 135°" in text
        assert "Saxx Lowpass: 81.1 Hz 24db-Bessel (aktiv)" in text
        assert "Saxx EQ1: PEQ 27.8 Hz -10.0 dB" in text
        assert "Saxx EQ2: Bypass" in text
        assert "Saxx EQ10" not in text  # 0 dB, kein Bypass-Feld -> weggelassen

    def test_mosconi_lines(self, tmp_path):
        f = tmp_path / "x.SD4"
        f.write_bytes(_sd4_text())
        text = "\n".join(sd4_reader.settings_lines(f))
        assert "Mosconi CH1: Delay 1.000 ms, Level -1.0 dB, Phase 180 Grad, HP Bessel 24 dB/Okt. 80 Hz, TP aus" in text
        assert "Mosconi CH1 PEQ: B1 EQ 100 Hz -3.0 dB Q 2.00" in text
        assert "Mosconi CH2 PEQ: alle Baender Flat" in text
        assert "Nicht entschluesselt" in text


class TestCapture:
    def test_only_files_after_instruction_count(self, tmp_path):
        old = tmp_path / "alt.datdsp"
        old.write_bytes(_saxx_bytes())
        os.utime(old, (1000, 1000))
        msgs = []
        answers = iter(["", "s"])
        result = capture_device_settings("saxx", tmp_path, "Test", lambda _: next(answers), msgs.append,
                                         clock=lambda: 5000.0)
        assert result is None
        assert any("Keine neue .datdsp-Datei" in m for m in msgs)

    def test_new_file_is_read(self, tmp_path):
        def answer(_):
            (tmp_path / "neu.datdsp").write_bytes(_saxx_bytes())
            return ""
        result = capture_device_settings("saxx", tmp_path, "Test", answer, lambda _: None)
        assert result is not None and result["device"] == "saxx"
        assert any("Phase 135°" in line for line in result["lines"])

    def test_capture_records_sha256_of_file(self, tmp_path):
        def answer(_):
            (tmp_path / "neu.datdsp").write_bytes(_saxx_bytes())
            return ""
        result = capture_device_settings("saxx", tmp_path, "Test", answer, lambda _: None)
        assert result["sha256"] == hashlib.sha256(_saxx_bytes()).hexdigest()

    def test_file_changing_while_read_is_rejected(self, tmp_path, monkeypatch):
        import spatial_analyzer.device_files as df

        target = tmp_path / "neu.datdsp"
        real_reader = df.DEVICES["saxx"].reader
        calls = {"n": 0}

        def reader(path):
            lines = real_reader(path)
            calls["n"] += 1
            if calls["n"] == 1:
                path.write_bytes(_saxx_bytes(phase_idx=1))  # Software schreibt noch
            return lines

        monkeypatch.setitem(df.DEVICES, "saxx", dataclasses.replace(df.DEVICES["saxx"], reader=reader))
        answers = iter(["", ""])

        def answer(_):
            a = next(answers)
            if not target.exists():
                target.write_bytes(_saxx_bytes())
            return a
        msgs = []
        result = capture_device_settings("saxx", tmp_path, "Test", answer, msgs.append)
        assert any("beim Einlesen geaendert" in m for m in msgs)
        assert result["sha256"] == hashlib.sha256(_saxx_bytes(phase_idx=1)).hexdigest()

    def test_invalid_file_asks_again(self, tmp_path):
        state = {"n": 0}

        def answer(_):
            state["n"] += 1
            if state["n"] == 1:
                (tmp_path / "kaputt.datdsp").write_bytes(b"xx")
                return ""
            return "s"
        msgs = []
        assert capture_device_settings("saxx", tmp_path, "T", answer, msgs.append) is None
        assert any("nicht lesbar" in m for m in msgs)


class TestSessionWithDeviceFiles:
    def test_saxx_state_in_notes_and_recaptured_before_bd08(self, tmp_path):
        dev = tmp_path / "Geraete"
        writer = _RecordingWriter()
        responses = [["u0"]] + [["u0"] + [f"u{i}" for i in range(1, n + 1)] for n in range(1, 16)]
        saves = iter([_saxx_bytes(lpf_bypass=1)] * 5 + [_saxx_bytes(lpf_idx=50, lpf_bypass=0)])

        def answer(prompt):
            if "Gespeichert?" in prompt:
                dev.mkdir(exist_ok=True)
                # Eine Datei je Speichern; gleiche mtime mehrerer Dateien waere mehrdeutig -> alte entfernen.
                for old in dev.iterdir():
                    old.unlink()
                (dev / "stand.datdsp").write_bytes(next(saves))
                return ""
            if "verwerfen" in prompt:
                return ""
            if prompt.startswith(("Sweep-Pegel", "Einstellungen bei")):
                return "notiz"
            return ""

        manifest = run_guided_session(
            PROFILES["bassdiagnose"], use_aba=False,
            client=_scripted_client(responses, uuids=tuple(f"u{i}" for i in range(16))),
            manifest_path=tmp_path / "m.json", notes_dir=tmp_path / "notes", kef_host=None, dry_run=False,
            input_fn=answer, print_fn=lambda _: None, rew_writer=writer, device_dir=dev,
        )
        assert len(manifest.device_captures) == 6
        first, last = writer.calls[0][2], writer.calls[14][2]
        assert "Saxx Lowpass: 81.1 Hz 24db-Bessel (Bypass)" in first
        assert "Sessionbeginn" in first
        assert "Saxx Lowpass: 83.4 Hz 24db-Bessel (aktiv)" in last and "vor BD-08" in last
        assert "Saxx Lowpass: 81.1 Hz 24db-Bessel (Bypass)" in writer.calls[13][2]
        assert len(load_manifest(tmp_path / "m.json").device_captures) == 6
        assert all(len(c["sha256"]) == 64 for c in load_manifest(tmp_path / "m.json").device_captures)


class TestPauseAndResume:
    def test_q_at_device_prompt_saves_and_shows_resume_hint(self, tmp_path):
        msgs = []
        manifest = run_guided_session(
            PROFILES["bassdiagnose"], use_aba=False, client=_scripted_client([["u0"]], uuids=("u0",)),
            manifest_path=tmp_path / "m.json", notes_dir=tmp_path / "notes", kef_host=None, dry_run=False,
            input_fn=lambda _: "q", print_fn=msgs.append, device_dir=tmp_path / "Geraete",
        )
        assert manifest.entries == []
        assert (tmp_path / "m.json").exists()
        assert any("Option 7" in m for m in msgs)

    def test_q_at_step_note_keeps_earlier_steps(self, tmp_path):
        # 12 Sweeps mit UUID: der 12. erreicht die Notiz-Abfrage (q); ohne UUID wuerde er seit
        # 09.12.2026 verworfen und wiederholt, die Abfrage kaeme nie.
        responses = [["u0"]] + [["u0"] + [f"u{i}" for i in range(1, n + 1)] for n in range(1, 13)]

        def answer(prompt):
            if prompt.startswith("Sweep-Pegel"):
                return "q"
            return ""
        run_guided_session(
            PROFILES["bassdiagnose"], use_aba=False,
            client=_scripted_client(responses, uuids=tuple(f"u{i}" for i in range(13))),
            manifest_path=tmp_path / "m.json", notes_dir=tmp_path / "notes", kef_host=None, dry_run=False,
            input_fn=answer, print_fn=lambda _: None,
        )
        loaded = load_manifest(tmp_path / "m.json")
        assert [e.position_id for e in loaded.entries] == ["BD-01", "BD-01L", "BD-01R", "BD-01K", "BD-01W", "BD-01ROH", "BD-01V", "BD-02", "BD-03", "BD-04", "BD-05"]

    def test_resume_recaptures_device_file(self, tmp_path):
        dev = tmp_path / "Geraete"

        def answer(prompt):
            if "Gespeichert?" in prompt:
                dev.mkdir(exist_ok=True)
                (dev / f"s{len(list(dev.iterdir()))}.datdsp").write_bytes(_saxx_bytes())
                return ""
            return "q"
        kwargs = dict(use_aba=False, manifest_path=tmp_path / "m.json", notes_dir=tmp_path / "n", kef_host=None,
                      dry_run=False, input_fn=answer, print_fn=lambda _: None, device_dir=dev)
        run_guided_session(PROFILES["bassdiagnose"], client=_scripted_client([["u0"]], uuids=("u0",)), **kwargs)
        resume = load_manifest(tmp_path / "m.json")
        run_guided_session(PROFILES["bassdiagnose"], client=_scripted_client([["u0"]], uuids=("u0",)),
                           resume_manifest=resume, **kwargs)
        reasons = [c["reason"] for c in load_manifest(tmp_path / "m.json").device_captures]
        assert reasons == ["Sessionbeginn", "Fortsetzung"]

    def test_latest_manifest(self, tmp_path):
        from spatial_analyzer.guided_session import latest_manifest

        a = tmp_path / "2026-12-05" / "BD_manifest.json"
        b = tmp_path / "2026-12-06" / "B1_manifest.json"
        for f, t in ((a, 1000), (b, 2000)):
            f.parent.mkdir()
            f.write_text("{}", encoding="utf-8")
            os.utime(f, (t, t))
        assert latest_manifest(tmp_path) == b

    def test_wrong_save_option_is_named(self, tmp_path):
        def answer(_):
            if not (tmp_path / "alle.datgrp").exists():
                (tmp_path / "alle.datgrp").write_bytes(b"x")
                return ""
            return "s"
        msgs = []
        capture_device_settings("saxx", tmp_path, "T", answer, msgs.append)
        assert any("Save all presets to PC" in m and "Save file from device" in m for m in msgs)

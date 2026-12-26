"""#230: Die Prognose allein reicht bei einem Import aus Zustand B nicht aus."""

import json

import numpy as np
import pytest

from spatial_analyzer.eq_solver import NoHarmStatus
from spatial_analyzer.exporters import BLOCKED_PROFILE_KEY
from spatial_analyzer.pipeline import run_pipeline
from tests.release_fixture import valid_provenance


def _eingabe(zustand, fall):
    # Synthetischer Breitbandbuckel wie bei G1, mit gleicher Phase links und rechts.
    f = np.arange(15.0, 4015.0, 0.5)
    spl = 75 + 6 * np.exp(-0.5 * (np.log2(f / 700) / 0.55) ** 2)
    kanal = {
        "freq_hz": f.tolist(),
        "spl_db": spl.tolist(),
        "phase_deg": np.zeros_like(f).tolist(),
        "source_median_step_hz": 0.5,
        "source_coarse_phase_fraction": 0.0,
    }
    positionen = [
        {"id": name, "l": kanal, "r": kanal} for name in ("sofa_mitte", "P02", "P03")
    ]
    daten = {"positions": positionen}
    if fall is not None:
        # Zwei identische, phasengleiche Signale ergeben den doppelten Schalldruck.
        fehler = 3.0 if fall == "NICHT_BESTANDEN" else 0.0
        summe = spl + 20 * np.log10(2) + fehler
        positionen[0]["lr"] = dict(kanal, spl_db=summe.tolist())
        daten["lr_check_gate"] = {"zulaessig": fall != "UEBERSPRUNGEN"}
        if fall != "OFFEN":
            daten["lr_check_t_e0_db"] = 0.5
    daten["provenance"] = dict(valid_provenance(positionen), aba_state=zustand)
    return daten


@pytest.mark.parametrize(
    "zustand, fall, freigabe",
    [
        ("B", None, False),
        ("B", "OFFEN", False),
        ("B", "UEBERSPRUNGEN", False),
        ("B", "NICHT_BESTANDEN", False),
        ("B", "BESTANDEN", True),
        (None, None, True),
        (None, "NICHT_BESTANDEN", False),
    ],
)
def test_eq_freigabe_mit_summenpruefung(tmp_path, zustand, fall, freigabe):
    eingabe = tmp_path / "eingabe.json"
    eingabe.write_text(json.dumps(_eingabe(zustand, fall)), encoding="utf-8")
    ziel = tmp_path / "ausgabe"
    bericht = run_pipeline(eingabe, ziel)
    assert bericht.eq_proposals_l and bericht.eq_proposals_r
    pruefung = bericht.lr_sum_check
    assert (pruefung["status"] if pruefung is not None else None) == fall
    assert bericht.do_no_harm.is_released is freigabe
    if freigabe:
        assert bericht.do_no_harm.status is NoHarmStatus.SAFE
    else:
        assert bericht.do_no_harm.status is NoHarmStatus.INCONCLUSIVE
        assert "L+R-Summenpruefung" in bericht.do_no_harm.reason
        assert (fall or "FEHLT") in bericht.do_no_harm.reason
        assert not any(n.startswith("Do-No-Harm-Check bestanden (SAFE)") for n in bericht.notes)

    profil = json.loads((ziel / "kefplayer_profile.json").read_text(encoding="utf-8"))
    assert (BLOCKED_PROFILE_KEY not in profil) is freigabe
    export = json.loads((ziel / "filter_export_kef.json").read_text(encoding="utf-8"))
    assert export["approval"]["status"] == ("RELEASED" if freigabe else "BLOCKED")
    for seite in ("L", "R"):
        text = (ziel / f"rew_eq_{seite}.txt").read_text(encoding="utf-8")
        zeilen = [z for z in text.splitlines() if z.startswith("Filter")]
        assert zeilen
        assert all((": ON " if freigabe else ": OFF ") in z for z in zeilen)

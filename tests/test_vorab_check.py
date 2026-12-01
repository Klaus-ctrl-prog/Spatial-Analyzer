import numpy as np
import pytest

from spatial_analyzer import vorab_check as vc
from spatial_analyzer.rew_client import RewApiError, RewMeasurementMeta

FREQ = np.linspace(15.0, 500.0, 4000)


def flat(level=75.0):
    return FREQ, np.full(FREQ.size, level)


def with_dip(depth_db, center=90.0, width=6.0, level=75.0):
    return FREQ, level - depth_db * np.exp(-(((FREQ - center) / width) ** 2))


class TestSmoothing:
    def test_flat_curve_has_zero_std(self):
        std, mm = vc.band_std(*flat())
        assert std == pytest.approx(0.0, abs=1e-9) and mm == pytest.approx(0.0, abs=1e-9)

    def test_deeper_dip_gives_larger_std_and_maxmin(self):
        s1, m1 = vc.band_std(*with_dip(3))
        s2, m2 = vc.band_std(*with_dip(9))
        assert s2 > s1 > 0 and m2 > m1 > 0

    def test_smoothing_reduces_narrow_dip(self):
        _, mm = vc.band_std(*with_dip(20, width=0.5))
        assert mm < 10  # 1/6-Oktave glaettet einen sehr schmalen Einbruch deutlich

    def test_band_not_covered_raises(self):
        f = np.linspace(70, 500, 100)
        with pytest.raises(vc.VorabCheckError):
            vc.band_std(f, np.zeros(100))

    def test_mismatched_lengths_raise(self):
        with pytest.raises(vc.VorabCheckError):
            vc.band_std(FREQ, np.zeros(10))

    def test_nan_points_are_ignored(self):
        f, spl = flat()
        spl = spl.copy()
        spl[::50] = np.nan
        assert vc.band_std(f, spl)[0] == pytest.approx(0.0, abs=1e-9)


class TestPhaseCorrection:
    def test_clear_gain_chooses_ein(self):
        assert vc.evaluate_phase_correction([80.0, 80.2, 79.9], [77.0, 77.1, 76.9]).choose_ein

    def test_gain_below_2db_keeps_aus(self):
        assert not vc.evaluate_phase_correction([78.5, 78.6, 78.4], [77.0, 77.0, 77.0]).choose_ein

    def test_gain_within_twice_spread_keeps_aus(self):
        # Differenz 2,5 dB, Streuung 1,5 dB -> 2x = 3,0 dB
        assert not vc.evaluate_phase_correction([80.0, 81.5, 79.0], [77.5, 77.5, 77.5]).choose_ein

    def test_too_few_repeats_raise(self):
        with pytest.raises(vc.VorabCheckError):
            vc.evaluate_phase_correction([80.0], [77.0, 77.0])


C = vc.Combo


class TestStage2:
    def test_lowest_mean_std_wins(self):
        p01 = {C(80, "60", 135): (1.0, 4.0), C(90, "80", 135): (2.0, 4.0)}
        p04 = {C(80, "60", 135): (1.2, 4.0), C(90, "80", 135): (2.2, 4.0)}
        _, winner, _ = vc.choose_stage2(p01, p04)
        assert winner.combo == C(80, "60", 135)

    def test_tie_prefers_higher_hp(self):
        p01 = {C(80, "60", 135): (1.0, 4.0), C(90, "60", 135): (1.25, 4.0)}
        p04 = {C(80, "60", 135): (1.0, 4.0), C(90, "60", 135): (1.25, 4.0)}
        _, winner, _ = vc.choose_stage2(p01, p04)
        assert winner.combo.hp == 90

    def test_maxmin_constraint_excludes_candidate(self):
        # Kleinste Std, aber Max-Min 3 dB schlechter als der Bestwert -> unzulaessig
        p01 = {C(80, "60", 135): (0.5, 8.0), C(90, "80", 135): (1.5, 5.0)}
        p04 = {C(80, "60", 135): (0.5, 8.0), C(90, "80", 135): (1.5, 5.0)}
        _, winner, note = vc.choose_stage2(p01, p04)
        assert winner.combo == C(90, "80", 135) and "1 von 2" in note

    def test_only_combos_measured_at_both_positions_count(self):
        p01 = {C(80, "60", 135): (0.1, 1.0), C(90, "80", 135): (1.0, 1.0)}
        p04 = {C(90, "80", 135): (1.0, 1.0)}
        _, winner, _ = vc.choose_stage2(p01, p04)
        assert winner.combo == C(90, "80", 135)

    def test_nothing_at_both_positions_raises(self):
        with pytest.raises(vc.VorabCheckError):
            vc.choose_stage2({C(80, "60", 135): (1, 1)}, {})


class TestEvaluateEndToEnd:
    def _data(self):
        d = {
            "VC_PK_EIN_1": with_dip(0, level=80), "VC_PK_EIN_2": with_dip(0, level=80.1),
            "VC_PK_EIN_3": with_dip(0, level=79.9),
            "VC_PK_AUS_1": with_dip(0, level=77), "VC_PK_AUS_2": with_dip(0, level=77),
            "VC_PK_AUS_3": with_dip(0, level=77),
            "VC_S1_HP80_LP60_135": with_dip(6), "VC_S1_HP90_LP80_135": with_dip(2),
            "VC_S1_HP90_LPBYP_135": with_dip(4), "VC_S1_HP90_LP80_090": with_dip(3),
            "VC_S2_HP90_LP80_135_P01": with_dip(2), "VC_S2_HP90_LP80_135_P04": with_dip(2.5),
            "VC_S2_HP80_LP60_135_P01": with_dip(6), "VC_S2_HP80_LP60_135_P04": with_dip(6),
            "KC_HP90_LP80_135": with_dip(2), "KC_HP90_LPBYP_135": with_dip(5),
        }
        return d

    def test_full_run(self):
        out = []
        res = vc.evaluate(self._data(), out.append)
        assert res["pk"].choose_ein
        assert res["s1"][0].combo == C(90, "80", 135)
        assert res["s2"][1].combo == C(90, "80", 135)
        assert res["kc"][0].combo == C(90, "80", 135)
        text = "\n".join(out)
        assert "VORSCHLAG fuer Block 2 und 3: KEF HP 90 / Saxx LP 80 / 135 Grad" in text
        assert "Annahmen" in text and "Phasenkorrektur EIN" in text

    def test_partial_data_reports_missing_parts(self):
        out = []
        vc.evaluate({"VC_S1_HP80_LP60_135": with_dip(3)}, out.append)
        text = "\n".join(out)
        assert "keine VC_PK_*-Messungen" in text and "keine VC_S2_*-Messungen" in text

    def test_names_are_case_insensitive_and_bypass_parsed(self):
        res = vc.evaluate({"vc_s1_hp90_lpbyp_180": with_dip(3)}, lambda _: None)
        assert res["s1"][0].combo == C(90, "BYP", 180)


class _Client:
    def __init__(self, titles):
        self.titles = titles

    def list_measurements(self):
        return [RewMeasurementMeta(uuid=f"u{i}", title=t, is_sweep=True, raw={}) for i, t in enumerate(self.titles)]

    def get_frequency_response(self, uuid):
        f, s = with_dip(2)
        return {"freq_hz": f, "spl_db": s}


class TestFetchAndCli:
    def test_fetch_filters_by_schema(self):
        data = vc._fetch(_Client(["VC_S1_HP80_LP60_135", "B1_P01_L", "ZB_P01_L1", "KC_HP90_LP80_135"]), lambda _: None)
        assert set(data) == {"VC_S1_HP80_LP60_135", "KC_HP90_LP80_135"}

    def test_duplicate_names_raise(self):
        with pytest.raises(vc.VorabCheckError):
            vc._fetch(_Client(["VC_S1_HP80_LP60_135", "vc_s1_hp80_lp60_135"]), lambda _: None)

    def test_cli_no_measurements_returns_2(self, monkeypatch, capsys):
        monkeypatch.setattr("spatial_analyzer.rew_client.ReadOnlyRewClient", lambda **kw: _Client(["B1_P01_L"]))
        assert vc.main([]) == 2
        assert "Namensschema" in capsys.readouterr().out

    def test_cli_api_error_returns_1(self, monkeypatch, capsys):
        class Broken:
            def list_measurements(self):
                raise RewApiError("REW nicht erreichbar")

        monkeypatch.setattr("spatial_analyzer.rew_client.ReadOnlyRewClient", lambda **kw: Broken())
        assert vc.main([]) == 1
        assert "nicht moeglich" in capsys.readouterr().out

    def test_cli_success(self, monkeypatch):
        monkeypatch.setattr(
            "spatial_analyzer.rew_client.ReadOnlyRewClient",
            lambda **kw: _Client(["VC_S1_HP80_LP60_135", "VC_S2_HP80_LP60_135_P01", "VC_S2_HP80_LP60_135_P04"]),
        )
        assert vc.main([]) == 0


class TestReviewFixes:
    """Review PR #70."""

    def test_normalised_duplicates_raise(self):
        for a, b in (("VC_S1_HP90_LP60_090", "VC_S1_HP90_LP60_90"), ("VC_PK_EIN_1", "VC_PK_EIN_01"),
                     ("VC_S2_HP90_LP60_135_P01", "vc_s2_hp090_lp60_135_p01")):
            with pytest.raises(vc.VorabCheckError, match="doppelt"):
                vc._fetch(_Client([a, b]), lambda _: None)

    def test_misnamed_measurements_warn(self):
        out = []
        data = vc._fetch(_Client(["VC_S1_HP90_LP_LFE_135", "KC-HP90-LP80-135", "B1_P01_L"]), out.append)
        assert data == {}
        assert sum("passt nicht zum Namensschema" in line for line in out) == 2

    def test_partial_pk_does_not_abort(self):
        out = []
        res = vc.evaluate({"VC_PK_EIN_1": flat(80), "VC_PK_EIN_2": flat(80), "VC_S1_HP80_LP60_135": with_dip(3)},
                          out.append)
        text = "\n".join(out)
        assert "unvollstaendig" in text and "s1" in res and "Annahmen" in text

    def test_partial_stage2_does_not_abort_and_reports_single(self):
        out = []
        res = vc.evaluate({"VC_S2_HP90_LP80_135_P01": with_dip(2)}, out.append)
        assert "s2" not in res
        assert any("unvollstaendig" in line for line in out)
        _, _, note = vc.choose_stage2({C(90, "80", 135): (1, 1), C(80, "60", 135): (1, 1)},
                                      {C(90, "80", 135): (1, 1)})
        assert "nur an einer Position" in note

    def test_repeat_spread_p01_reported(self):
        out = []
        res = vc.evaluate({"VC_S1_HP90_LP80_135": with_dip(2), "VC_S2_HP90_LP80_135_P01": with_dip(3),
                           "VC_S2_HP90_LP80_135_P04": with_dip(3)}, out.append)
        assert res["repeat_p01"][0][1] > 0
        assert any("Wiederholstreuung P01" in line for line in out)

    def test_tie_with_same_hp_prefers_lower_std(self):
        p = {C(90, "60", 135): (1.2, 4.0), C(90, "80", 135): (1.0, 4.0), C(80, "60", 135): (1.5, 4.0)}
        _, winner, _ = vc.choose_stage2(p, p)
        assert winner.combo == C(90, "80", 135)

    def test_boundaries_tie_and_maxmin_inclusive(self):
        p = {C(80, "60", 135): (1.0, 4.0), C(90, "60", 135): (1.3, 5.5)}
        _, winner, note = vc.choose_stage2(p, p)
        assert winner.combo.hp == 90 and "2 von 2" in note

    def test_pk_exactly_2db_keeps_aus(self):
        assert not vc.evaluate_phase_correction([79.0, 79.0], [77.0, 77.0]).choose_ein

    @pytest.mark.parametrize("ppo", [24, 48, 96])
    def test_log_grid_input_like_rew(self, ppo):
        f = 15 * 2 ** (np.arange(int(np.log2(500 / 15) * ppo)) / ppo)
        spl = 75 - 6 * np.exp(-(((f - 90) / 6) ** 2))
        std, mm = vc.band_std(f, spl)
        assert 0.5 < std < 3 and 2 < mm < 7

    def test_all_nan_raises_cleanly(self):
        with pytest.raises(vc.VorabCheckError):
            vc.band_std(FREQ, np.full(FREQ.size, np.nan))

    def test_grid_ends_at_140(self):
        assert len(vc.smoothed_band(*flat(), (60.0, 140.0))) == int(round(np.log2(140 / 60) * 48)) + 1

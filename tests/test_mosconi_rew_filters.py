import pytest

from spatial_analyzer.adapters.mosconi_pico.rew_filters import RewFilterError, peq_from_rew_filters


def _f(i, fc, gain=-3.0, q=2.0, typ="PK", enabled=True):
    return {"index": i, "type": typ, "enabled": enabled, "frequency": fc, "gaindB": gain, "q": q}


def test_converts_and_sorts_and_skips_none_entries():
    bands, dropped = peq_from_rew_filters([_f(1, 500), {"index": 2, "type": "None", "enabled": True}, _f(3, 100)])
    assert [b["fc_hz"] for b in bands] == [100.0, 500.0] and dropped == []
    assert bands[0] == {"fc_hz": 100.0, "gain_db": -3.0, "q": 2.0}


def test_passband_drops_outside_with_half_octave_margin_and_reports():
    flt = [_f(1, 21, -12), _f(2, 90), _f(3, 150), _f(4, 2500), _f(5, 3500), _f(6, 19897, -12)]
    bands, dropped = peq_from_rew_filters(flt, passband_hz=(120, 2200))
    assert [b["fc_hz"] for b in bands] == [90.0, 150.0, 2500.0]  # 120/1,41 = 85; 2200*1,41 = 3111
    assert len(dropped) == 3 and "21 Hz" in dropped[0]


def test_exact_duplicates_dropped_once():
    bands, dropped = peq_from_rew_filters([_f(1, 19897, -12, 1.0), _f(2, 19897, -12, 1.0)])
    assert len(bands) == 1 and "Doppelter" in dropped[0]


def test_disabled_and_non_peaking_are_reported_not_used():
    bands, dropped = peq_from_rew_filters([_f(1, 100, enabled=False), _f(2, 200, typ="LS"), _f(3, 300)])
    assert [b["fc_hz"] for b in bands] == [300.0] and len(dropped) == 2


@pytest.mark.parametrize("args", [
    ("x",), ([1],), ([{"type": "PK", "enabled": True, "frequency": 1}],),
])
def test_invalid_lists(args):
    with pytest.raises(RewFilterError):
        peq_from_rew_filters(*args)


@pytest.mark.parametrize("pb", [(0, 100), (500, 100), (-1, 5)])
def test_invalid_passband(pb):
    with pytest.raises(RewFilterError):
        peq_from_rew_filters([], passband_hz=pb)

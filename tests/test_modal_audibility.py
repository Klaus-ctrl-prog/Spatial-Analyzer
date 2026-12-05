import pytest

from spatial_analyzer.modal_audibility import (
    KEINE_SCHWELLE,
    NICHT_BEWERTBAR,
    UEBER_SCHWELLE,
    UNSICHER,
    UNTER_SCHWELLE,
    einstufen,
    schwelle_s,
)
from spatial_analyzer.modal_fit import ModalComponent


def _mode(f, t60, ci=None, status="OK"):
    return ModalComponent(f, t60, ci, (1.0,), status)


def test_stuetzstellen_aus_dem_paper():
    assert schwelle_s(63) == pytest.approx(0.51)
    assert schwelle_s(125) == pytest.approx(0.30)
    assert schwelle_s(250) == pytest.approx(0.12)
    for f, t in ((32, 0.9), (63, 0.3), (100, 0.27), (150, 0.18), (200, 0.17)):
        assert schwelle_s(f, "kuenstlich") == pytest.approx(t)


def test_bereichsgrenzen():
    assert schwelle_s(55) == pytest.approx(0.51)  # 63-Hz-Schwelle gilt bis 63 Hz ...
    assert schwelle_s(35) == pytest.approx(schwelle_s(35, "kuenstlich"))  # ... nie unter der kuenstlichen
    assert schwelle_s(35) > 0.8
    assert schwelle_s(31) is None
    assert schwelle_s(float("nan")) is None
    assert schwelle_s(300) is None
    assert schwelle_s(25, "kuenstlich") is None
    assert schwelle_s(220, "kuenstlich") is None


def test_interpolation_monoton_fallend():
    vals = [schwelle_s(f) for f in range(63, 251, 5)]
    assert all(a >= b for a, b in zip(vals, vals[1:]))
    assert schwelle_s((63 * 125) ** 0.5) == pytest.approx(0.405)  # Mitte auf log(f)
    assert schwelle_s((63 * 100) ** 0.5, "kuenstlich") == pytest.approx(0.285)


def test_einstufung_mit_vertrauensintervall():
    assert einstufen(_mode(63, 0.3, (0.25, 0.35)))[0] == UNTER_SCHWELLE
    assert einstufen(_mode(63, 0.8, (0.7, 0.9)))[0] == UEBER_SCHWELLE
    assert einstufen(_mode(63, 0.5, (0.4, 0.6)))[0] == UNSICHER
    assert einstufen(_mode(63, 0.8, None))[0] == UEBER_SCHWELLE
    assert einstufen(_mode(63, 0.51, None))[0] == UNSICHER  # genau auf der Schwelle
    assert einstufen(_mode(63, 0.8, (0.7, 0.9)))[1] == pytest.approx(0.51)


def test_fail_closed():
    assert einstufen(_mode(63, 0.8, (0.7, 0.9), status="unstable"))[0] == NICHT_BEWERTBAR
    assert einstufen(_mode(300, 0.8, (0.7, 0.9)))[0] == KEINE_SCHWELLE
    assert einstufen(_mode(63, None))[0] == NICHT_BEWERTBAR
    assert einstufen(_mode(63, 0.0))[0] == NICHT_BEWERTBAR

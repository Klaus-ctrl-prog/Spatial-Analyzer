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
    assert schwelle_s(32, "kuenstlich") == pytest.approx(0.9)
    assert schwelle_s(200, "kuenstlich") == pytest.approx(0.17)


def test_bereichsgrenzen():
    assert schwelle_s(40) == pytest.approx(0.51)  # 63-Hz-Schwelle gilt bis 63 Hz
    assert schwelle_s(300) is None
    assert schwelle_s(25, "kuenstlich") is None
    assert schwelle_s(220, "kuenstlich") is None


def test_interpolation_monoton_fallend():
    vals = [schwelle_s(f) for f in range(63, 251, 5)]
    assert all(a >= b for a, b in zip(vals, vals[1:]))
    assert 0.30 < schwelle_s(90) < 0.51


def test_einstufung_mit_vertrauensintervall():
    assert einstufen(_mode(63, 0.3, (0.25, 0.35)))[0] == UNTER_SCHWELLE
    assert einstufen(_mode(63, 0.8, (0.7, 0.9)))[0] == UEBER_SCHWELLE
    assert einstufen(_mode(63, 0.5, (0.4, 0.6)))[0] == UNSICHER
    assert einstufen(_mode(63, 0.8, None))[0] == UEBER_SCHWELLE


def test_fail_closed():
    assert einstufen(_mode(63, 0.8, (0.7, 0.9), status="unstable"))[0] == NICHT_BEWERTBAR
    assert einstufen(_mode(300, 0.8, (0.7, 0.9)))[0] == KEINE_SCHWELLE

"""Gemeinsame Test-Einstellungen."""

import pytest


@pytest.fixture(autouse=True)
def _no_rew_port_probe(monkeypatch):
    """CLI-Tests sollen keine echten localhost-Ports nach REW absuchen (langsam,
    und ein lokal laufendes REW wuerde das Ergebnis beeinflussen)."""
    from spatial_analyzer import guided_session

    monkeypatch.setattr(guided_session, "find_rew_base_url", lambda *a, **k: None)

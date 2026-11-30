"""Synthetische Raumimpulsantworten mit bekannter Wahrheit (Paket A).

Jede IR ist eine Summe exponentiell abklingender Moden plus weissem
Rauschen. Frequenz, T60, Amplitude und Phase jeder Mode sind vorgegeben,
deshalb laesst sich jede Abklinganalyse gegen die exakte Wahrheit pruefen.
Das umfasst auch Negativkontrollen (Rauschen ohne Mode, abgeschnittene IR),
bei denen ein Verfahren KEINEN Wert liefern darf (Forschungsfragen 2, 6,
27, 28 der Projektliste vom 30.11.2026).

Nur fuer Tests, kein Teil des Kerns (Feature Freeze, AGENTS.md 4.1).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

FS = 48000.0
LN_1000 = np.log(1000.0)  # Amplitude faellt in T60 um 60 dB = Faktor 1000


@dataclass(frozen=True)
class Mode:
    freq_hz: float
    t60_s: float
    amplitude: float = 1.0
    phase_rad: float = 0.0


def third_octave_bandwidth_hz(center_hz: float) -> float:
    """Bandbreite des Terzfilters in `narrowband_decay_time` (Default 1/3 Oktave)."""
    k = 2.0 ** (1.0 / 6.0)
    return center_hz * (k - 1.0 / k)


def bt_product(center_hz: float, t60_s: float) -> float:
    """Bandbreite-Zeit-Produkt B*T60 des Terzfilters (Jacobsen & Rindel 1987)."""
    return third_octave_bandwidth_hz(center_hz) * t60_s


def modal_ir(
    modes: list[Mode],
    duration_s: float = 4.0,
    pre_delay_s: float = 0.1,
    noise_rms: float = 1e-6,
    seed: int = 0,
    fs: float = FS,
) -> np.ndarray:
    """IR = Summe der Moden ab `pre_delay_s` plus Rauschen (deterministisch per seed)."""
    n = int(round(duration_s * fs))
    start = int(round(pre_delay_s * fs))
    t = np.arange(n - start) / fs
    ir = np.random.default_rng(seed).normal(0.0, noise_rms, n)
    for m in modes:
        envelope = m.amplitude * np.exp(-LN_1000 * t / m.t60_s)
        ir[start:] += envelope * np.sin(2.0 * np.pi * m.freq_hz * t + m.phase_rad)
    return ir


def axial_mode_amplitude(order: int, position_m: float, length_m: float) -> float:
    """Druckamplitude einer axialen Mode an einer Position (Rechteckraum, cos-Form)."""
    return float(np.cos(order * np.pi * position_m / length_m))

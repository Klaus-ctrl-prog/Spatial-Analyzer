"""Paket D (PROTOTYP, nicht in der Pipeline): gemeinsamer Modalfit über alle Messpositionen.

Bezug: docs/SPECIFICATION.md Abschnitt 3.D.1 (Bassresonanz- & Abklinganalyse) und AGENTS.md
Abschnitt 0 (Paket D). Status: Prototyp auf synthetischen Daten mit bekannter Wahrheit
(tests/synthetic_rooms.py). Eine Einbindung in die Pipeline erfolgt erst nach Bestätigung an
realen Mehrpositionsmessungen (Freigabe Projektleiter).

Verfahren:
1. Komplexe Demodulation jeder IR um die Bandmitte `fc`, Tiefpass, Dezimierung.
2. Gemeinsame Pole aller Positionen per Mehrkanal-ESPRIT (Hankel-Matrizen der Positionen
   nebeneinander, gemeinsamer Signalraum). Modellordnung per BIC.
3. Komplexe Amplitude je Mode und Position per kleinste Quadrate (Vandermonde).
4. Fail-closed je Mode:
   - ausserhalb des Kernbands (Pole des Demodulationsfilters) -> verworfen
   - kein Abklingen oder T60 > 2x beobachteter Abschnitt -> "unobservable"
   - Signal-Rausch-Abstand der Mode < `min_snr_db` -> "low_snr"
   - weniger als `min_positions` Positionen -> "no_ci" (kein Bootstrap moeglich)
   - Bootstrap ueber Positionen instabil oder 90-%-Intervall breiter als
     `max_ci_rel_width` * T60 -> "unstable"
   - Pol wandert mit der Bandmitte (Fit bei fc +- Verschiebung findet ihn nicht an derselben
     Frequenz mit gleichem T60) -> "shift_artifact"

Synthetische Ergebnisse (30.11.2026, siehe tests/test_modal_fit.py): trennt die laenger
abklingende Nachbarmode (Grenze aus PR #53), bestimmt T60 auch bei B*T60 < 5 (Terzfilter-
Grenze aus PR #52), erkennt Druckknoten ueber die Positionsamplitude und liefert bei reinem
Rauschen keine Mode.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from scipy.signal import butter, sosfiltfilt

LN_1000 = math.log(1000.0)

DEFAULT_HALF_BANDWIDTH_HZ = 6.0
DEFAULT_START_OFFSET_S = 0.05
DEFAULT_DURATION_S = 1.2
DEFAULT_MAX_ORDER = 6
DEFAULT_CORE_FRACTION = 0.8
DEFAULT_MIN_SNR_DB = 20.0
DEFAULT_MIN_POSITIONS = 3
DEFAULT_N_BOOTSTRAP = 40
DEFAULT_MAX_CI_REL_WIDTH = 0.5
DEFAULT_NODE_THRESHOLD_DB = -20.0
# Verschiebetest: echte Moden bleiben bei verschobener Bandmitte an derselben absoluten
# Frequenz; Artefakte (z. B. Fensterkanten der IR, beobachtet an REW-Auto-Daten 30.11.2026:
# Pole immer bei fc +- 2,33 Hz) wandern mit.
DEFAULT_SHIFT_FRACTION = 0.25
DEFAULT_SHIFT_FREQ_TOL_HZ = 0.3
DEFAULT_SHIFT_T60_TOL = 0.15


@dataclass(frozen=True)
class ModalComponent:
    freq_hz: float
    t60_s: float | None
    t60_ci_s: tuple[float, float] | None
    amplitudes: tuple[float, ...]  # Betrag je Position (Eingabereihenfolge)
    status: str  # "OK" oder Grund der Verwerfung

    @property
    def ok(self) -> bool:
        return self.status == "OK"

    def node_positions(self, threshold_db: float = DEFAULT_NODE_THRESHOLD_DB) -> list[int]:
        """Positionen, an denen die Mode mindestens `-threshold_db` unter ihrem Maximum liegt."""
        peak = max(self.amplitudes) if self.amplitudes else 0.0
        if peak <= 0:
            return []
        return [
            i for i, a in enumerate(self.amplitudes)
            if a <= 0 or 20.0 * math.log10(a / peak) <= threshold_db
        ]


@dataclass(frozen=True)
class ModalFitResult:
    center_hz: float
    model_order: int
    n_positions: int
    components: tuple[ModalComponent, ...] = field(default_factory=tuple)

    @property
    def modes(self) -> tuple[ModalComponent, ...]:
        """Nur bestaetigte Moden (fail-closed)."""
        return tuple(c for c in self.components if c.ok)


def _demodulate(ir: np.ndarray, fs: float, fc: float, half_bw: float, fs_out: float) -> tuple[np.ndarray, float]:
    t = np.arange(ir.size) / fs
    x = ir * np.exp(-2j * np.pi * fc * t)
    cutoff = min(half_bw * 1.5, 0.45 * fs)
    sos = butter(6, cutoff, fs=fs, output="sos")
    y = sosfiltfilt(sos, x.real) + 1j * sosfiltfilt(sos, x.imag)
    step = max(1, int(round(fs / fs_out)))
    return y[::step], step / fs


def _esprit(segments: list[np.ndarray], order: int, rows: int) -> np.ndarray:
    blocks = [np.lib.stride_tricks.sliding_window_view(y, rows).T for y in segments]
    u, _s, _vh = np.linalg.svd(np.hstack(blocks), full_matrices=False)
    us = u[:, :order]
    phi = np.linalg.lstsq(us[:-1], us[1:], rcond=None)[0]
    return np.linalg.eigvals(phi)


def _amplitudes(segments: list[np.ndarray], poles: np.ndarray) -> tuple[np.ndarray, float]:
    n = segments[0].size
    v = np.vander(poles, n, increasing=True).T
    amps, rss = [], 0.0
    for y in segments:
        a = np.linalg.lstsq(v, y, rcond=None)[0]
        amps.append(a)
        rss += float(np.sum(np.abs(y - v @ a) ** 2))
    return np.array(amps), rss


def _best_order(segments: list[np.ndarray], max_order: int) -> tuple[int, np.ndarray, np.ndarray, float]:
    n, p = segments[0].size, len(segments)
    rows = n // 2
    best = None
    for k in range(1, max_order + 1):
        poles = _esprit(segments, k, rows)
        amps, rss = _amplitudes(segments, poles)
        n_obs = 2 * n * p
        bic = n_obs * math.log(max(rss, 1e-300) / n_obs) + (2 * k + 2 * k * p) * math.log(n_obs)
        if best is None or bic < best[0]:
            best = (bic, k, poles, amps, rss)
    return best[1], best[2], best[3], best[4]


def _prepare(impulse_responses, sample_interval_s, center_hz, half_bandwidth_hz, start_offset_s, duration_s, max_order):
    fs = 1.0 / sample_interval_s
    fs_out = 8.0 * half_bandwidth_hz
    segments: list[np.ndarray] = []
    starts = []
    dt = None
    for ir in impulse_responses:
        ir = np.asarray(ir, dtype=np.float64)
        y, dt = _demodulate(ir, fs, center_hz, half_bandwidth_hz, fs_out)
        start = int(round((np.argmax(np.abs(ir)) * sample_interval_s + start_offset_s) / dt))
        segments.append(y)
        starts.append(start)
    n = min(int(round(duration_s / dt)), min(y.size - s for y, s in zip(segments, starts)))
    if n < 8 * max_order:
        raise ValueError("Abschnitt zu kurz fuer den Modalfit")
    return [y[s:s + n] for y, s in zip(segments, starts)], dt, n


def _pole_table(poles: np.ndarray, center_hz: float, dt: float) -> list[tuple[float, float | None]]:
    out = []
    for z in poles:
        f = center_hz + float(np.angle(z)) / (2.0 * np.pi * dt)
        m = float(abs(z))
        out.append((f, LN_1000 * dt / (-math.log(m)) if 0 < m < 1 else None))
    return out


def fit_modes(
    impulse_responses: list[np.ndarray],
    sample_interval_s: float,
    center_hz: float,
    *,
    half_bandwidth_hz: float = DEFAULT_HALF_BANDWIDTH_HZ,
    start_offset_s: float = DEFAULT_START_OFFSET_S,
    duration_s: float = DEFAULT_DURATION_S,
    max_order: int = DEFAULT_MAX_ORDER,
    core_fraction: float = DEFAULT_CORE_FRACTION,
    min_snr_db: float = DEFAULT_MIN_SNR_DB,
    min_positions: int = DEFAULT_MIN_POSITIONS,
    n_bootstrap: int = DEFAULT_N_BOOTSTRAP,
    max_ci_rel_width: float = DEFAULT_MAX_CI_REL_WIDTH,
    seed: int = 0,
) -> ModalFitResult:
    """Gemeinsame Moden im Band `center_hz +- half_bandwidth_hz` ueber alle Positionen.

    Jede IR wird ab ihrem Betragsmaximum + `start_offset_s` fuer `duration_s` ausgewertet
    (gleiche Laenge fuer alle Positionen; kuerzere IRs verkuerzen den Abschnitt fuer alle).
    """
    if not impulse_responses:
        raise ValueError("keine Impulsantworten")
    if half_bandwidth_hz <= 0 or center_hz <= half_bandwidth_hz:
        raise ValueError("ungueltiges Band")
    segments, dt, n = _prepare(
        impulse_responses, sample_interval_s, center_hz, half_bandwidth_hz, start_offset_s, duration_s, max_order
    )
    observed_s = n * dt
    shift = DEFAULT_SHIFT_FRACTION * half_bandwidth_hz
    shifted_tables = []
    for fc_shift in (center_hz - shift, center_hz + shift):
        seg_s, dt_s, _n = _prepare(
            impulse_responses, sample_interval_s, fc_shift, half_bandwidth_hz, start_offset_s, duration_s, max_order
        )
        shifted_tables.append(_pole_table(_best_order(seg_s, max_order)[1], fc_shift, dt_s))

    order, poles, amps, rss = _best_order(segments, max_order)
    noise_var = rss / (n * len(segments))
    rng = np.random.default_rng(seed)
    boot = None
    if len(segments) >= min_positions:
        boot = []
        for _ in range(n_bootstrap):
            idx = rng.integers(0, len(segments), len(segments))
            boot.append(_best_order([segments[j] for j in idx], max_order)[1])

    components = []
    for i, z in enumerate(poles):
        freq = center_hz + float(np.angle(z)) / (2.0 * np.pi * dt)
        mags = tuple(float(abs(a)) for a in amps[:, i])
        if abs(freq - center_hz) > core_fraction * half_bandwidth_hz:
            continue  # Filterpol des Demodulators, keine Raumgroesse
        mag = float(abs(z))
        if mag >= 1.0:
            components.append(ModalComponent(freq, None, None, mags, "unobservable"))
            continue
        t60 = LN_1000 * dt / (-math.log(mag))
        if t60 > 2.0 * observed_s:
            components.append(ModalComponent(freq, None, None, mags, "unobservable"))
            continue
        energy = max(mags) ** 2 * float(np.sum(mag ** (2 * np.arange(n))))
        snr_db = 10.0 * math.log10(energy / (noise_var * n) + 1e-300)
        if snr_db < min_snr_db:
            components.append(ModalComponent(freq, t60, None, mags, "low_snr"))
            continue
        if not all(
            any(
                abs(f2 - freq) <= DEFAULT_SHIFT_FREQ_TOL_HZ and t2 is not None
                and abs(t2 - t60) <= DEFAULT_SHIFT_T60_TOL * t60
                for f2, t2 in table
            )
            for table in shifted_tables
        ):
            components.append(ModalComponent(freq, t60, None, mags, "shift_artifact"))
            continue
        if boot is None:
            components.append(ModalComponent(freq, t60, None, mags, "no_ci"))
            continue
        t_boot = []
        for b_poles in boot:
            cand = min(b_poles, key=lambda q: abs(center_hz + np.angle(q) / (2 * np.pi * dt) - freq))
            if abs(center_hz + np.angle(cand) / (2 * np.pi * dt) - freq) < 1.0 and abs(cand) < 1.0:
                t_boot.append(LN_1000 * dt / (-math.log(abs(cand))))
        if len(t_boot) < 0.8 * n_bootstrap:
            components.append(ModalComponent(freq, t60, None, mags, "unstable"))
            continue
        lo, hi = float(np.percentile(t_boot, 5)), float(np.percentile(t_boot, 95))
        status = "OK" if (hi - lo) <= max_ci_rel_width * t60 else "unstable"
        components.append(ModalComponent(freq, t60, (lo, hi), mags, status))
    components.sort(key=lambda c: c.freq_hz)
    return ModalFitResult(center_hz, order, len(segments), tuple(components))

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
from dataclasses import dataclass, field, replace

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
# Benchmark 30.11.2026 (docs/MODALFIT_IDENTIFIZIERBARKEIT.md):
MIN_OBSERVED_S = 0.5  # bei 0,25 s Fehlbestaetigungen, ab 0,5 s mit hoeherer Rate zuverlaessig
SHORT_WINDOW_OSR = 32.0
# Modenbreite 2,2/T60 muss ins Band passen (hb >= Faktor * Breite), sonst Band verbreitern
BAND_WIDTH_FACTOR = 1.0
MAX_HALF_BANDWIDTH_HZ = 20.0
BAND_MARGIN = 1.25  # Reserve beim Verbreitern (T60-Schaetzung streut)
# Gegenprobe mit breiterem Band (wie PR #53 mit zwei Filterbreiten): T60 muss uebereinstimmen
CROSS_BAND_FACTOR = 1.5
CROSS_FREQ_TOL_HZ = 0.3
CROSS_T60_TOL = 0.15


@dataclass(frozen=True)
class ModalComponent:
    freq_hz: float
    t60_s: float | None
    t60_ci_s: tuple[float, float] | None
    amplitudes: tuple[float, ...]  # Betrag je Position (Eingabereihenfolge)
    status: str  # "OK" oder Grund der Verwerfung
    # Komplexe Amplitude je Position im analytischen Signal (2*a*exp(j*2*pi*fc*t_ref)), d. h. die Mode
    # ist x_p(t) = Re{c_p * exp((-sigma + j*2*pi*f)*(t - t_ref_s))} fuer t >= t_ref_s (Zeit ab IR-Beginn).
    # Fuer Vorhersagen an anderen Positionen (Leave-One-Out); nur bei "OK"/"unstable" gesetzt.
    analytic_amplitudes: tuple[complex, ...] | None = None
    t_ref_s: float | None = None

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


def common_start_s(impulse_responses, sample_interval_s: float, start_offset_s: float = DEFAULT_START_OFFSET_S) -> float:
    """Gemeinsamer Analysebeginn: Median der Betragsmaxima (Direktschall) + `start_offset_s`."""
    peaks = [np.argmax(np.abs(np.asarray(ir, dtype=np.float64))) for ir in impulse_responses]
    return float(np.median(peaks)) * sample_interval_s + start_offset_s


def _prepare(impulse_responses, sample_interval_s, center_hz, half_bandwidth_hz, start_offset_s, duration_s, max_order):
    """Demodulierte, gleich lange Abschnitte aller Positionen.

    Gemeinsamer Start = Median der Betragsmaxima (Direktschall) + `start_offset_s`, damit eine
    einzelne Position ohne klares Maximum (z. B. Knoten + Rauschen) nicht den Abschnitt aller
    Positionen verkuerzt. Unter `MIN_OBSERVED_S` auswertbarer Laenge fail-closed (ValueError);
    reicht die Laenge bei Dezimierung auf 8*hb nicht fuer 8*max_order Stuetzstellen, wird auf
    `SHORT_WINDOW_OSR`*hb dezimiert (Benchmark 30.11.2026: 0,5 s funktioniert dann).
    """
    fs = 1.0 / sample_interval_s
    irs = [np.asarray(ir, dtype=np.float64) for ir in impulse_responses]
    t0 = common_start_s(irs, sample_interval_s, start_offset_s)
    available_s = min(ir.size * sample_interval_s - t0 for ir in irs)
    if min(duration_s, available_s) < MIN_OBSERVED_S:
        raise ValueError("Abschnitt zu kurz fuer den Modalfit")
    for osr in (8.0, SHORT_WINDOW_OSR):
        segments: list[np.ndarray] = []
        dt = None
        for ir in irs:
            y, dt = _demodulate(ir, fs, center_hz, half_bandwidth_hz, osr * half_bandwidth_hz)
            segments.append(y)
        start = int(round(t0 / dt))
        n = min(int(round(duration_s / dt)), min(y.size - start for y in segments))
        if n >= 8 * max_order:
            return [y[start:start + n] for y in segments], dt, n
    raise ValueError("Abschnitt zu kurz fuer den Modalfit")


def _pole_table(poles: np.ndarray, center_hz: float, dt: float) -> list[tuple[float, float | None]]:
    out = []
    for z in poles:
        f = center_hz + float(np.angle(z)) / (2.0 * np.pi * dt)
        m = float(abs(z))
        out.append((f, LN_1000 * dt / (-math.log(m)) if 0 < m < 1 else None))
    return out


def _fit(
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
    t_ref = int(round(common_start_s(impulse_responses, sample_interval_s, start_offset_s) / dt)) * dt
    phase_ref = np.exp(2j * np.pi * center_hz * t_ref)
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
        analytic = tuple(complex(2.0 * a * phase_ref) for a in amps[:, i])
        components.append(ModalComponent(freq, t60, (lo, hi), mags, status, analytic, t_ref))
    components.sort(key=lambda c: c.freq_hz)
    return ModalFitResult(center_hz, order, len(segments), tuple(components))


def _mode_width_hz(t60_s: float) -> float:
    """3-dB-Breite einer exponentiell abklingenden Mode: 6,91/(pi*T60) ~ 2,2/T60."""
    return LN_1000 / (math.pi * t60_s)


def fit_modes(
    impulse_responses: list[np.ndarray],
    sample_interval_s: float,
    center_hz: float,
    *,
    half_bandwidth_hz: float = DEFAULT_HALF_BANDWIDTH_HZ,
    auto_band: bool = True,
    **kwargs,
) -> ModalFitResult:
    """Gemeinsame Moden im Band `center_hz +- half_bandwidth_hz` ueber alle Positionen.

    Jede IR wird ab dem gemeinsamen Start (Median der Betragsmaxima + `start_offset_s`) fuer
    `duration_s` ausgewertet. Zusaetzliche Fail-closed-Stufen (Benchmark 30.11.2026):
    - `auto_band`: ist eine gefundene Mode breiter als das Band (2,2/T60 > hb), wird einmal
      mit verbreitertem Band (max. `MAX_HALF_BANDWIDTH_HZ`) neu gefittet.
    - Mode breiter als das endgueltige Band -> "band_too_narrow".
    - Gegenprobe mit `CROSS_BAND_FACTOR`-fach breiterem Band: Pol nicht wiedergefunden oder
      T60 weicht mehr als `CROSS_T60_TOL` ab -> "band_inconsistent".
    """
    hb = half_bandwidth_hz
    res = _fit(impulse_responses, sample_interval_s, center_hz, half_bandwidth_hz=hb, **kwargs)
    if auto_band:
        # low_snr-Pole (oft sehr kurz, Rauschen) duerfen das Band nicht aufblaehen
        widths = [_mode_width_hz(c.t60_s) for c in res.components if c.t60_s and c.status != "low_snr"]
        need = BAND_WIDTH_FACTOR * max(widths) if widths else 0.0
        if need > hb and hb < MAX_HALF_BANDWIDTH_HZ and center_hz > min(BAND_MARGIN * need, MAX_HALF_BANDWIDTH_HZ):
            hb = min(BAND_MARGIN * need, MAX_HALF_BANDWIDTH_HZ)
            res = _fit(impulse_responses, sample_interval_s, center_hz, half_bandwidth_hz=hb, **kwargs)
    if not res.modes:
        return res
    wide_hb = hb * CROSS_BAND_FACTOR
    cross = None
    if center_hz > wide_hb:
        try:
            seg, dt_w, _n = _prepare(
                impulse_responses, sample_interval_s, center_hz, wide_hb,
                kwargs.get("start_offset_s", DEFAULT_START_OFFSET_S),
                kwargs.get("duration_s", DEFAULT_DURATION_S),
                kwargs.get("max_order", DEFAULT_MAX_ORDER),
            )
            cross = _pole_table(_best_order(seg, kwargs.get("max_order", DEFAULT_MAX_ORDER))[1], center_hz, dt_w)
        except ValueError:
            cross = None
    out = []
    for c in res.components:
        if c.ok and _mode_width_hz(c.t60_s) > hb / BAND_WIDTH_FACTOR:
            c = replace(c, status="band_too_narrow")
        elif c.ok and (cross is None or not any(
            abs(f2 - c.freq_hz) <= CROSS_FREQ_TOL_HZ and t2 is not None
            and abs(t2 - c.t60_s) <= CROSS_T60_TOL * c.t60_s
            for f2, t2 in cross
        )):
            c = replace(c, status="band_inconsistent")
        out.append(c)
    return ModalFitResult(res.center_hz, res.model_order, res.n_positions, tuple(out))

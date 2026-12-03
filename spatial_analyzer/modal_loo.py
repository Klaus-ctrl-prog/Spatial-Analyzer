"""Paket D (PROTOTYP, nicht in der Pipeline): Leave-One-Out-Vorhersage nach Kontrollinstanz K1.
Bezug: docs/SPECIFICATION.md Abschnitt 3.D.1 (Bassresonanz- & Abklinganalyse).

Methode (festgelegt 30.11.2026 an fremden Daten, ISOBEL; vor der eigenen Wohnzimmer-Messung):
1. Zurueckgehaltene Position p weglassen; Modalfit (`fit_modes`, gleitende Baender) nur auf den
   uebrigen Positionen, einschliesslich Modellwahl. Doppelte Treffer benachbarter Baender
   (< `DEDUPE_HZ`) werden zusammengefasst.
2. Modenform je bestaetigter Mode: Kandidaten sind Rechteckraum-Moden innerhalb `SHAPE_REL_TOL`
   der Frequenz; gewaehlt wird die Form psi_n, deren Muster a_i ~ A * psi_n(x_i) die komplexen
   Amplituden der Trainingspositionen am besten erklaert (kleinste relative Restabweichung).
   Liegt diese ueber `MAX_SHAPE_RESIDUAL`, wird die Mode nicht vorhergesagt (fail-closed).
3. Vorhersage an p: c_k = A_k * psi_k(x_p); Spektrum des Ausklingteils ab dem gemeinsamen Start
   (`common_start_s` der Trainings-IRs) ueber `duration_s` (gekuerzt auf die kuerzeste IR, unter 0,5 s
   fail-closed) aus der Summe der Moden (geschlossene
   Form fuer endliche Dauer).
4. Messung: Spektrum desselben Ausklingteils der gemessenen IR an p.
5. Pegel in dB mit 1/12-Oktav-Glaettung (Energiemittel) an den Pruef-Frequenzen = Frequenzen ALLER
   bestaetigten Moden des Durchlaufs im Bereich `F_LO`-`F_HI`, auch ohne passende Form (Korrektur laut
   Kalibrierprotokoll 30.11.2026). Dieselbe Mode aus Nachbarbaendern zaehlt einmal. Fehler je Durchlauf = Median |Modell - Messung|;
   Basislinie = energetischer Mittelwert der Trainingspositionen.
6. K1 (Fassung 30.11.2026, Kontrollinstanz 3a): BESTANDEN, wenn der Median der Modellfehler ueber
   alle Durchlaeufe kleiner ist als der Median der Basislinienfehler UND <= 3 dB. Durchlaeufe mit
   < 2 vorhergesagten Moden gehen mit Modellfehler unendlich ein. NICHT BEWERTBAR, wenn der Fit
   ueber alle Positionen < 2 Moden im Bereich bestaetigt. Der Anteil der Durchlaeufe, in denen das
   Modell besser ist, wird nur berichtet (urspruengliche 75-%-Regel war bei 7-9 Durchlaeufen Zufall).

Grenze: Die Modenform setzt einen annaehernd quaderfoermigen Raum voraus (bekannte Masse,
Koordinaten je Position). Bewertet wird der Ausklingteil (ab Direktschall + Start-Offset), nicht
der Direktschall.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field

import numpy as np

from spatial_analyzer.modal_fit import (
    DEFAULT_DURATION_S,
    DEFAULT_START_OFFSET_S,
    LN_1000,
    ModalComponent,
    common_start_s,
    fit_modes,
)

C_SOUND = 343.0
F_LO, F_HI = 30.0, 150.0
DEDUPE_HZ = 0.4
SHAPE_REL_TOL = 0.05  # kalibriert an ISOBEL Listening Room (30.11.2026, Protokoll), vorher 0.08
MAX_SHAPE_RESIDUAL = 0.7
SMOOTH_POINTS = 15
K1_MAX_MEDIAN_DB = 3.0


@dataclass(frozen=True)
class LooParams:
    """Stellgroessen nach dem Modalfit (Kalibrierprotokoll, docs/MODALFIT_KALIBRIERUNG_PROTOKOLL.md)."""
    max_shape_residual: float = MAX_SHAPE_RESIDUAL
    shape_rel_tol: float = SHAPE_REL_TOL
    fallback: bool = False  # Moden ohne passende Form: an ihrer Frequenz Basislinie statt Modell


@dataclass(frozen=True)
class FoldFits:
    """Ergebnis der teuren Fit-Stufe (zwischenspeicherbar): Fit ueber alle Positionen und je Durchlauf."""
    full: tuple[ModalComponent, ...]
    folds: tuple[tuple[ModalComponent, ...], ...]
    meta: dict = field(default_factory=dict)


@dataclass(frozen=True)
class FoldResult:
    held_out: int
    n_modes: int
    test_freqs_hz: tuple[float, ...]
    model_err_db: float | None
    baseline_err_db: float | None

    @property
    def model_better(self) -> bool:
        return (self.model_err_db is not None and self.baseline_err_db is not None
                and self.n_modes >= 2 and self.model_err_db < self.baseline_err_db)


@dataclass(frozen=True)
class K1Result:
    verdict: str  # BESTANDEN / NICHT BESTANDEN / NICHT BEWERTBAR
    share_model_better: float  # nur berichtet
    median_model_err_db: float | None  # inf, wenn mind. die Haelfte der Durchlaeufe nicht vorhersagbar
    median_baseline_err_db: float | None
    folds: tuple[FoldResult, ...]


def rect_modes(room: tuple[float, float, float], fmax: float, c: float = C_SOUND):
    """Rechteckraum-Moden (f, (nx, ny, nz)) bis `fmax`."""
    maxn = [int(2 * fmax * length / c) + 1 for length in room]
    out = []
    for n in itertools.product(*(range(m + 1) for m in maxn)):
        if any(n):
            f = c / 2 * math.sqrt(sum((a / b) ** 2 for a, b in zip(n, room)))
            if f <= fmax:
                out.append((f, n))
    return sorted(out)


def mode_shape(n, pos, room) -> float:
    return math.prod(math.cos(a * math.pi * x / length) for a, x, length in zip(n, pos, room))


def _dedupe_tol_hz(m) -> float:
    """Gleiche Mode aus Nachbarbaendern: max(DEDUPE_HZ, 0,3 * Modenbreite 2,2/T60)."""
    return max(DEDUPE_HZ, 0.3 * LN_1000 / (math.pi * m.t60_s))


def fit_all_bands(irs, sample_interval_s, centers, f_lo=F_LO, f_hi=F_HI, map_fn=map, **kwargs):
    """Bestaetigte Moden aller Baender im Bereich. Treffer verschiedener Baender innerhalb der
    Toleranz (`_dedupe_tol_hz`) gelten als dieselbe Mode (schmalstes CI gewinnt); Moden aus
    demselben Band werden nie zusammengefasst (dort sind sie bereits getrennt aufgeloest)."""
    def one(fc):
        try:
            return list(fit_modes(irs, sample_interval_s, fc, **kwargs).modes)
        except ValueError:
            return []
    tagged = [(m, b) for b, ms in enumerate(map_fn(one, centers)) for m in ms if f_lo <= m.freq_hz <= f_hi]
    tagged.sort(key=lambda mb: mb[0].freq_hz)
    out: list[tuple] = []
    for m, b in tagged:
        if out:
            prev, prev_bands = out[-1]
            if b not in prev_bands and abs(m.freq_hz - prev.freq_hz) < max(_dedupe_tol_hz(m), _dedupe_tol_hz(prev)):
                width = lambda c: c.t60_ci_s[1] - c.t60_ci_s[0]  # noqa: E731
                out[-1] = (m if width(m) < width(prev) else prev, prev_bands | {b})
                continue
        out.append((m, {b}))
    return [m for m, _ in out]


def assign_shape(mode, positions, room, candidates, params: LooParams = LooParams()):
    """(n, A, Restabweichung) der am besten passenden Rechteckmode oder None."""
    a = np.array(mode.analytic_amplitudes)
    best = None
    for f, n in candidates:
        if abs(f - mode.freq_hz) > params.shape_rel_tol * mode.freq_hz:
            continue
        psi = np.array([mode_shape(n, p, room) for p in positions])
        den = float(np.sum(psi ** 2))
        if den < 1e-6:
            continue
        amp = complex(np.sum(psi * a) / den)
        resid = float(np.linalg.norm(a - amp * psi) / max(np.linalg.norm(a), 1e-300))
        if best is None or resid < best[2]:
            best = (n, amp, resid)
    if best is None or best[2] > params.max_shape_residual:
        return None
    return best


def _smooth_freqs(f0: float) -> np.ndarray:
    return f0 * 2.0 ** np.linspace(-1 / 24, 1 / 24, SMOOTH_POINTS)


def measured_tail_power(ir, sample_interval_s, t_start, duration_s, freqs) -> np.ndarray:
    """1/12-Oktav-geglaettete Leistung |X|^2 des Ausklingteils [t_start, t_start+duration) je Frequenz."""
    i0 = int(round(t_start / sample_interval_s))
    n = min(int(round(duration_s / sample_interval_s)), len(ir) - i0)
    x = np.asarray(ir[i0:i0 + n], dtype=np.float64)
    tt = np.arange(n) * sample_interval_s
    out = []
    for f0 in freqs:
        fs_ = _smooth_freqs(f0)
        spec = np.exp(-2j * np.pi * np.outer(fs_, tt)) @ x * sample_interval_s
        out.append(float(np.mean(np.abs(spec) ** 2)))
    return np.array(out)


def predicted_tail_power(modes, amps, t_start, duration_s, freqs) -> np.ndarray:
    """Wie `measured_tail_power`, aber aus der Modensumme mit komplexen Amplituden `amps` (Bezug je
    Mode: deren t_ref_s). Positiver Frequenzanteil: X(f) = sum 1/2 * c * (e^{sD} - 1)/s."""
    out = []
    for f0 in freqs:
        fs_ = _smooth_freqs(f0)
        spec = np.zeros(fs_.size, dtype=complex)
        for m, c in zip(modes, amps):
            sigma = LN_1000 / m.t60_s
            c0 = c * np.exp((-sigma + 2j * np.pi * m.freq_hz) * (t_start - m.t_ref_s))
            s = -sigma + 2j * np.pi * (m.freq_hz - fs_)
            spec += 0.5 * c0 * (np.exp(s * duration_s) - 1.0) / s
        out.append(float(np.mean(np.abs(spec) ** 2)))
    return np.array(out)


def _db_err(p_a, p_b) -> float:
    return float(np.median(np.abs(10 * np.log10(np.maximum(p_a, 1e-300) / np.maximum(p_b, 1e-300)))))


def fit_folds(irs, sample_interval_s, centers, *, duration_s=DEFAULT_DURATION_S, map_fn=map,
              **fit_kwargs) -> FoldFits:
    """Teure Stufe: Modalfit ueber alle Positionen und je zurueckgehaltener Position."""
    fit_kwargs.setdefault("duration_s", duration_s)
    full = fit_all_bands(irs, sample_interval_s, centers, map_fn=map_fn, **fit_kwargs)
    folds = []
    if len(full) >= 2:
        for i in range(len(irs)):
            train = [ir for j, ir in enumerate(irs) if j != i]
            folds.append(tuple(fit_all_bands(train, sample_interval_s, centers, map_fn=map_fn, **fit_kwargs)))
    return FoldFits(tuple(full), tuple(folds),
                    {"duration_s": duration_s,
                     "start_offset_s": fit_kwargs.get("start_offset_s", DEFAULT_START_OFFSET_S)})


def predict_folds(irs, positions, room, sample_interval_s, fits: FoldFits,
                  params: LooParams = LooParams()) -> K1Result:
    """Billige Stufe: Vorhersage je Durchlauf aus (zwischengespeicherten) Fits und K1-Urteil.

    Pruef-Frequenzen sind ALLE bestaetigten Moden des Durchlaufs (Kontrollinstanz 3a), unabhaengig
    von den Stellgroessen. Moden ohne passende Form fehlen im Modell; bei `fallback` wird an ihrer
    Frequenz die Basislinie eingesetzt."""
    if len(fits.full) < 2:
        return K1Result("NICHT BEWERTBAR", 0.0, None, None, ())
    duration_s = fits.meta.get("duration_s", DEFAULT_DURATION_S)
    start_offset_s = fits.meta.get("start_offset_s", DEFAULT_START_OFFSET_S)
    candidates = rect_modes(room, F_HI * (1 + params.shape_rel_tol) + 5)
    out = []
    for i, modes in enumerate(fits.folds):
        train = [ir for j, ir in enumerate(irs) if j != i]
        train_pos = [p for j, p in enumerate(positions) if j != i]
        freqs = [m.freq_hz for m in modes]
        shaped, amps, has_shape = [], [], []
        for m in modes:
            shape = assign_shape(m, train_pos, room, candidates, params)
            has_shape.append(shape is not None)
            if shape is not None:
                shaped.append(m)
                amps.append(shape[1] * mode_shape(shape[0], positions[i], room))
        if len(freqs) < 2:
            out.append(FoldResult(i, len(shaped), tuple(freqs), None, None))
            continue
        t_start = common_start_s(train, sample_interval_s, start_offset_s)
        # gleiche Fensterlaenge fuer Messung, Basislinie und Vorhersage; zu kurze IRs -> fail-closed
        duration = min([duration_s] + [len(ir) * sample_interval_s - t_start for ir in irs])
        if duration < 0.5:
            raise ValueError("IR zu kurz fuer den Ausklingteil")
        meas = measured_tail_power(irs[i], sample_interval_s, t_start, duration, freqs)
        base = np.mean([measured_tail_power(ir, sample_interval_s, t_start, duration, freqs) for ir in train],
                       axis=0)
        pred = predicted_tail_power(shaped, amps, t_start, duration, freqs)
        if params.fallback:
            pred = np.where(np.array(has_shape), pred, base)
        out.append(FoldResult(i, len(shaped), tuple(freqs), _db_err(pred, meas), _db_err(base, meas)))
    return k1_verdict(out)


def loo_k1(irs, positions, room, sample_interval_s, centers, *, duration_s=DEFAULT_DURATION_S,
           map_fn=map, params: LooParams = LooParams(), **fit_kwargs) -> K1Result:
    """Leave-One-Out ueber alle Positionen und K1-Urteil (siehe Moduldoc)."""
    fits = fit_folds(irs, sample_interval_s, centers, duration_s=duration_s, map_fn=map_fn, **fit_kwargs)
    return predict_folds(irs, positions, room, sample_interval_s, fits, params)


def component_to_dict(m: ModalComponent) -> dict:
    return {"freq_hz": m.freq_hz, "t60_s": m.t60_s, "t60_ci_s": list(m.t60_ci_s) if m.t60_ci_s else None,
            "amplitudes": list(m.amplitudes), "status": m.status, "t_ref_s": m.t_ref_s,
            "analytic": [[c.real, c.imag] for c in m.analytic_amplitudes] if m.analytic_amplitudes else None}


def component_from_dict(d: dict) -> ModalComponent:
    return ModalComponent(d["freq_hz"], d["t60_s"], tuple(d["t60_ci_s"]) if d["t60_ci_s"] else None,
                          tuple(d["amplitudes"]), d["status"],
                          tuple(complex(r, i) for r, i in d["analytic"]) if d["analytic"] else None,
                          d["t_ref_s"])


def fits_to_dict(fits: FoldFits) -> dict:
    return {"full": [component_to_dict(m) for m in fits.full],
            "folds": [[component_to_dict(m) for m in f] for f in fits.folds], "meta": fits.meta}


def fits_from_dict(d: dict) -> FoldFits:
    return FoldFits(tuple(component_from_dict(m) for m in d["full"]),
                    tuple(tuple(component_from_dict(m) for m in f) for f in d["folds"]), d.get("meta", {}))


def k1_verdict(folds) -> K1Result:
    """K1-Urteil aus den Durchlaeufen (Fassung 30.11.2026)."""
    folds = tuple(folds)
    if not folds:
        return K1Result("NICHT BEWERTBAR", 0.0, None, None, folds)
    share = sum(f.model_better for f in folds) / len(folds)
    model = [f.model_err_db if (f.model_err_db is not None and f.n_modes >= 2) else math.inf for f in folds]
    base = [f.baseline_err_db for f in folds if f.baseline_err_db is not None]
    med_model = float(np.median(model))
    med_base = float(np.median(base)) if base else None
    ok = med_base is not None and med_model < med_base and med_model <= K1_MAX_MEDIAN_DB
    return K1Result("BESTANDEN" if ok else "NICHT BESTANDEN", share, med_model, med_base, folds)

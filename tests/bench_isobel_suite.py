"""ISOBEL-Benchmark-Suite fuer Paket D (Leave-One-Out nach K1), mehrere Raeume.

Protokoll: docs/MODALFIT_KALIBRIERUNG_PROTOKOLL.md. Daten: ISOBEL Sound Field Dataset (Kristoffersen
et al. 2021, arXiv:2102.06455, DOI 10.5281/zenodo.4501339, CC BY 4.0). Die Daten liegen nur im
lokalen Cache-Verzeichnis (ausserhalb des Repos) und werden per HTTP-Range aus der ZIP geladen.

    python -m tests.bench_isobel_suite download  <cache>   # IRs der Positionssaetze (~100 MB)
    python -m tests.bench_isobel_suite fit       <cache>   # Modalfits je Durchlauf (Stunden, Cache)
    python -m tests.bench_isobel_suite calibrate <cache>   # nur Einstell-Raum, 24 Kombinationen
    python -m tests.bench_isobel_suite blind     <cache>   # Testraeume: neuer Standard + alte Einstellung
    python -m tests.bench_isobel_suite reference <cache>   # Referenzwerte schreiben (tests/benchmarks)
    python -m tests.bench_isobel_suite compare   <cache>   # aktueller Stand gegen Referenzwerte

Von Hand starten, nicht in CI (Netzwerk, Laufzeit, Speicher). Parallelitaet begrenzt (`WORKERS`).
"""

from __future__ import annotations

import io
import itertools
import json
import os
import sys
import zipfile
from multiprocessing import Pool

import numpy as np
import scipy.io as sio

from spatial_analyzer.modal_loo import (
    LooParams,
    fit_all_bands,
    fits_from_dict,
    component_to_dict,
    predict_folds,
)
from tests.bench_isobel_realroom import URL, HttpRangeFile

FS = 48000.0
CENTERS = [float(c) for c in np.arange(28.0, 149.0, 4.0)]
WORKERS = 6
SEED = 20261130
OLD_DEFAULT = LooParams(max_shape_residual=0.7, shape_rel_tol=0.08, fallback=False)
GRID = [LooParams(r, t, fb) for r, t, fb in itertools.product((0.4, 0.55, 0.7, 1.0), (0.05, 0.08, 0.12),
                                                                 (False, True))]
REFERENCE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "benchmarks", "isobel_reference.json")

ROOMS = {
    "listening": {"prefix": "Listening Room/ListeningRoom_SoundField_IRs/source_1/h_100/",
                  "dims": (4.14, 7.80, 2.78), "z": 1.0, "role": "einstellen", "draws": 3},
    "roomb": {"prefix": "Room B/RoomB_SoundField_IRs/source_1/h_100/",
              "dims": (4.16, 6.46, 2.30), "z": 1.0, "role": "blind 1 (Haupttest)", "draws": 1},
    "vrlab": {"prefix": "VR Lab/VRLab_SoundField_IRs/source_1/h_100/",
              "dims": (6.98, 8.12, 3.03), "z": 1.0, "role": "blind 2", "draws": 1},
    "product": {"prefix": "Product Room/ProductRoom_SoundField_IRs/source_1/h_130/",
                "dims": (9.13, 12.03, 2.60), "z": 1.3, "role": "blind 3", "draws": 1},
}


def grid_xyz(room: str, ix: int, iy: int) -> tuple[float, float, float]:
    lx, ly, _ = ROOMS[room]["dims"]
    return (ix - 1) * lx / 31, (iy - 1) * ly / 31, ROOMS[room]["z"]


def _zone(room: str, d: int):
    """Hoerflaeche 1,2 x 1,0 m. Listening Room wie bench_isobel_realroom, sonst generisch mittig in x,
    ab 15 % der Laenge in y (Protokoll)."""
    lx, ly, _ = ROOMS[room]["dims"]
    if room == "listening":
        return 1.4, 2.6, 1.0 + 0.6 * d, 2.0 + 0.6 * d
    return lx / 2 - 0.6, lx / 2 + 0.6, 0.15 * ly + 0.6 * d, 0.15 * ly + 1.0 + 0.6 * d


def _position_sets(room: str, avail) -> dict:
    lx, ly, _ = ROOMS[room]["dims"]
    rng = np.random.default_rng(SEED)

    def pick(cond, k):
        cand = [p for p in sorted(avail) if cond(*grid_xyz(room, *p)[:2])]
        return [cand[i] for i in rng.choice(len(cand), size=k, replace=False)]

    def inner(x, y):
        return 0.5 <= x <= lx - 0.5 and 0.5 <= y <= ly - 0.5

    sets = {}
    for d in range(ROOMS[room]["draws"]):
        x0, x1, y0, y1 = _zone(room, d)
        sofa = pick(lambda x, y: x0 <= x <= x1 and y0 <= y <= y1, 7)
        sets[f"raumA{d}"] = pick(inner, 7)
        sets[f"raumB{d}"] = pick(inner, 7)
        extra = pick(lambda x, y: inner(x, y) and not (x0 - 0.2 <= x <= x1 + 0.2 and y <= y1 + 1.4), 2)
        sets[f"sofa{d}+2"] = sofa + extra
    return sets


def download(cache: str) -> None:
    raw = HttpRangeFile(URL)
    z = zipfile.ZipFile(io.BufferedReader(raw, buffer_size=1 << 20))
    names = set(z.namelist())
    plan = {}
    for room, cfg in ROOMS.items():
        avail = {}
        for name in names:
            if name.startswith(cfg["prefix"]) and name.endswith(".mat"):
                parts = name[len(cfg["prefix"]):-4].split("_")
                avail[(int(parts[1]), int(parts[3]))] = name
        sets = _position_sets(room, avail)
        plan[room] = {k: [list(p) for p in v] for k, v in sets.items()}
        with open(os.path.join(cache, "plan.json"), "w", encoding="utf-8") as f:
            json.dump(plan, f, indent=1)
        os.makedirs(os.path.join(cache, room), exist_ok=True)
        for p in sorted({p for v in sets.values() for p in v}):
            path = os.path.join(cache, room, f"ir_{p[0]}_{p[1]}.mat")
            if not os.path.exists(path):
                with z.open(avail[p]) as s, open(path, "wb") as d:
                    d.write(s.read())
        print(room, "Positionen:", len({tuple(p) for v in sets.values() for p in v}), "HTTP:", raw.requests)


def _load(cache: str, room: str, positions):
    return [sio.loadmat(os.path.join(cache, room, f"ir_{p[0]}_{p[1]}.mat"))["ImpulseResponse"][:, 0]
            for p in positions]


def _plan(cache: str) -> dict:
    with open(os.path.join(cache, "plan.json"), encoding="utf-8") as f:
        return {r: {k: [tuple(p) for p in v] for k, v in s.items()} for r, s in json.load(f).items()}


def _fit_job(args):
    cache, room, set_name, positions, fold = args
    out = os.path.join(cache, "fits", f"{room}__{set_name}__{fold}.json")
    if os.path.exists(out):
        return out
    irs = _load(cache, room, positions)
    if fold >= 0:
        irs = [ir for j, ir in enumerate(irs) if j != fold]
    modes = fit_all_bands(irs, 1 / FS, CENTERS)
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump([component_to_dict(m) for m in modes], f)
    os.replace(tmp, out)
    return out


def fit(cache: str) -> None:
    os.makedirs(os.path.join(cache, "fits"), exist_ok=True)
    jobs = [(cache, room, s, pos, fold)
            for room, sets in _plan(cache).items() for s, pos in sets.items() for fold in range(-1, len(pos))]
    with Pool(WORKERS) as pool:
        for k, _ in enumerate(pool.imap_unordered(_fit_job, jobs), 1):
            if k % 20 == 0:
                print(f"{k}/{len(jobs)} Fits", flush=True)


def _fits(cache: str, room: str, set_name: str, n: int):
    def read(fold):
        with open(os.path.join(cache, "fits", f"{room}__{set_name}__{fold}.json"), encoding="utf-8") as f:
            return json.load(f)
    return fits_from_dict({"full": read(-1), "folds": [read(i) for i in range(n)] if len(read(-1)) >= 2 else [],
                           "meta": {}})


def evaluate_room(cache: str, room: str, params: LooParams) -> dict:
    out = {}
    for set_name, positions in _plan(cache)[room].items():
        irs = _load(cache, room, positions)
        pts = [grid_xyz(room, *p) for p in positions]
        r = predict_folds(irs, pts, ROOMS[room]["dims"], 1 / FS, _fits(cache, room, set_name, len(positions)),
                          params)
        out[set_name] = {"verdict": r.verdict, "median_model_db": r.median_model_err_db,
                         "median_baseline_db": r.median_baseline_err_db, "share_model_better": r.share_model_better,
                         # je Durchlauf; None = unendlich (weniger als 2 Moden), wie in k1_verdict
                         "fold_model_db": [f.model_err_db if (f.model_err_db is not None and f.n_modes >= 2) else None
                                           for f in r.folds]}
    return out


def _fmt(res: dict) -> str:
    def f(x):
        return "-" if x is None else ("inf" if x == float("inf") else f"{x:.2f}")
    return "\n".join(f"  {k:9s} {v['verdict']:16s} Modell {f(v['median_model_db'])} dB, Basis "
                     f"{f(v['median_baseline_db'])} dB, besser in {v['share_model_better']:.0%}"
                     for k, v in res.items())


def _score(res: dict):
    passed = sum(v["verdict"] == "BESTANDEN" for v in res.values())
    # Protokoll: Median der Modellfehler ueber alle Durchlaeufe (gepoolt), nicht Median der Satz-Mediane
    errs = [float("inf") if e is None else e for v in res.values() for e in v["fold_model_db"]]
    return passed, float(np.median(errs)) if errs else float("inf")


def calibrate(cache: str) -> None:
    rows = []
    for params in GRID:
        res = evaluate_room(cache, "listening", params)
        passed, med = _score(res)
        dist = (abs(params.max_shape_residual - 0.7) + abs(params.shape_rel_tol - 0.08)
                + (1.0 if params.fallback else 0.0))
        rows.append((params, passed, med, dist))
        print(f"{params}: bestanden {passed}/{len(res)}, Median Modell {med:.2f} dB", flush=True)
    best = sorted(rows, key=lambda r: (-r[1], r[2], r[3]))[0]
    print(f"\nGEWAEHLT (Auswahlregel Protokoll): {best[0]} -> bestanden {best[1]}, Median {best[2]:.2f} dB")


def blind(cache: str) -> None:
    for label, params in (("neuer Standard", LooParams()), ("alte Einstellung", OLD_DEFAULT)):
        print(f"\n##### {label}: {params}")
        for room in ROOMS:
            res = evaluate_room(cache, room, params)
            passed, med = _score(res)
            print(f"{room} ({ROOMS[room]['role']}): bestanden {passed}/{len(res)}, Median Modell {med:.2f} dB")
            print(_fmt(res))


def reference(cache: str) -> None:
    data = {"params": vars(LooParams()), "rooms": {room: evaluate_room(cache, room, LooParams()) for room in ROOMS}}
    os.makedirs(os.path.dirname(REFERENCE), exist_ok=True)
    with open(REFERENCE, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=1, sort_keys=True)
    print("geschrieben:", REFERENCE)


def compare(cache: str) -> None:
    with open(REFERENCE, encoding="utf-8") as f:
        ref = json.load(f)["rooms"]
    for room in ROOMS:
        now = evaluate_room(cache, room, LooParams())
        for s, v in now.items():
            old = ref.get(room, {}).get(s)
            if old is None:
                print(f"{room}/{s}: neu"); continue
            a, b = old["median_model_db"], v["median_model_db"]
            delta = None if a is None or b is None else b - a
            tag = "gleich" if delta is not None and abs(delta) < 0.05 else ("BESSER" if delta is not None and delta < 0
                                                                            else "SCHLECHTER")
            print(f"{room}/{s}: {old['verdict']} -> {v['verdict']}, Modell {a} -> {b} dB [{tag}]")


if __name__ == "__main__":
    command, directory = sys.argv[1], sys.argv[2]
    os.makedirs(directory, exist_ok=True)
    {"download": download, "fit": fit, "calibrate": calibrate, "blind": blind,
     "reference": reference, "compare": compare}[command](directory)

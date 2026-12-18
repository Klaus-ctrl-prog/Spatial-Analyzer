"""Paket D an echten Raumdaten: ISOBEL Sound Field Dataset, Listening Room (Aalborg Universitaet).

Daten: Kristoffersen et al. (2021), "Deep Sound Field Reconstruction in Real Rooms: Introducing the
ISOBEL Sound Field Dataset", arXiv:2102.06455, DOI 10.5281/zenodo.4501339, Lizenz CC BY 4.0.
Die Daten werden NICHT ins Repo uebernommen. `download` liest per HTTP-Range nur die benoetigten
Dateien (ca. 33 MB) aus der 39-GB-ZIP auf Zenodo in ein frei gewaehltes Verzeichnis.

Raum 4,14 x 7,80 x 2,78 m (rechteckig, Wandabsorber entfernt), 32x32-Raster (Schritt 4,14/31 x
7,80/31 m, Raender an den Waenden), Quelle 1 = 10"-Tieftoener in der Ecke (0,17 / 7,53 / 0,2 m),
Mikrofonhoehe 1,0 m, IR 65536 Samples @ 48 kHz.

    python -m tests.bench_isobel_realroom download <verzeichnis>
    python -m tests.bench_isobel_realroom eval <verzeichnis>
    python -m tests.bench_isobel_realroom loo <verzeichnis>     (Leave-One-Out nach K1, ca. 20 min)

Ergebnisse: docs/MODALFIT_ISOBEL.md. Heruntergeladene Daten sind fremd: nur lesen (scipy.io.loadmat).
"""

from __future__ import annotations

import http.client
import io
import itertools
import json
import math
import os
import sys
import time
import urllib.error
import urllib.request
import zipfile
from multiprocessing import Pool

import numpy as np
import scipy.io as sio

from spatial_analyzer.modal_fit import fit_modes
from spatial_analyzer.modal_loo import loo_k1

URL = "https://zenodo.org/records/4501339/files/ISOBEL_SF_Dataset.zip?download=1"
HEADERS = {"User-Agent": "research-client"}
PREFIX = "Listening Room/ListeningRoom_SoundField_IRs/source_1/h_100/"
ROOM = (4.14, 7.80, 2.78)
SRC = (0.17, 7.53, 0.2)
Z_MIC = 1.0
FS = 48000.0
CENTERS = [float(c) for c in np.arange(20.0, 121.0, 4.0)]
SEED = 20261130


class HttpRangeFile(io.RawIOBase):
    """Datei-Objekt auf eine entfernte Datei; jede Leseoperation ist ein HTTP-Range-Request."""

    def __init__(self, url: str):
        with urllib.request.urlopen(urllib.request.Request(url, method="HEAD", headers=HEADERS)) as r:
            self.size = int(r.headers["Content-Length"])
        self.url, self.pos, self.requests = url, 0, 0

    def readable(self): return True
    def seekable(self): return True
    def tell(self): return self.pos

    def seek(self, off, whence=0):
        self.pos = {0: off, 1: self.pos + off, 2: self.size + off}[whence]
        return self.pos

    def readinto(self, b):
        if self.pos >= self.size:
            return 0
        end = min(self.pos + len(b), self.size) - 1
        req = urllib.request.Request(self.url, headers={**HEADERS, "Range": f"bytes={self.pos}-{end}"})
        data = b""
        for attempt in range(5):  # Zenodo liefert gelegentlich unvollstaendig: Teil behalten, Rest neu
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    data = r.read()
                break
            except http.client.IncompleteRead as e:
                if e.partial:
                    data = e.partial
                    break
            except (urllib.error.URLError, OSError):
                pass
            time.sleep(2 * (attempt + 1))
        if not data:
            raise OSError(f"Range-Abruf ab {self.pos} nach 5 Versuchen fehlgeschlagen")
        self.requests += 1
        b[:len(data)] = data
        self.pos += len(data)
        return len(data)


def grid_xy(ix: int, iy: int) -> tuple[float, float]:
    return (ix - 1) * ROOM[0] / 31, (iy - 1) * ROOM[1] / 31


def download(target: str) -> None:
    raw = HttpRangeFile(URL)
    z = zipfile.ZipFile(io.BufferedReader(raw, buffer_size=1 << 20))
    avail = {}
    for name in z.namelist():
        if name.startswith(PREFIX) and name.endswith(".mat"):
            parts = name[len(PREFIX):-4].split("_")  # idxX_11_idxY_19
            avail[(int(parts[1]), int(parts[3]))] = name
    rng = np.random.default_rng(SEED)

    def pick(cond, k):
        cand = [p for p in sorted(avail) if cond(*grid_xy(*p))]
        return [cand[i] for i in rng.choice(len(cand), size=k, replace=False)]

    def inner(x, y):
        return 0.5 <= x <= ROOM[0] - 0.5 and 0.5 <= y <= ROOM[1] - 0.5

    sets = {}
    for d in range(3):
        # "Sofa": 1,2 x 1,0 m Flaeche auf der der Eckquelle gegenueberliegenden Raumseite
        sets[f"sofa{d}"] = pick(lambda x, y, d=d: 1.4 <= x <= 2.6 and 1.0 + 0.6 * d <= y <= 2.0 + 0.6 * d, 7)
        sets[f"raumA{d}"] = pick(inner, 7)
        sets[f"raumB{d}"] = pick(inner, 7)
        sets[f"extra{d}"] = pick(lambda x, y: inner(x, y) and not (1.2 <= x <= 2.8 and y <= 3.4), 2)
    with open(os.path.join(target, "sets.json"), "w", encoding="utf-8") as f:
        json.dump({k: [list(p) for p in v] for k, v in sets.items()}, f)
    for p in sorted({p for v in sets.values() for p in v}):
        path = os.path.join(target, f"ir_{p[0]}_{p[1]}.mat")
        if not os.path.exists(path):
            with z.open(avail[p]) as s, open(path, "wb") as d:
                d.write(s.read())
    print("HTTP-Requests:", raw.requests)


def _theoretical_modes(fmax: float = 135.0):
    out = []
    for n in itertools.product(range(5), range(8), range(4)):
        if n != (0, 0, 0):
            f = 343.0 / 2 * math.sqrt(sum((a / b) ** 2 for a, b in zip(n, ROOM)))
            if f <= fmax:
                out.append((f, n))
    return sorted(out)


def _psi(n, p) -> float:
    return math.prod(math.cos(a * math.pi * c / b) for a, c, b in zip(n, p, ROOM))


def _job(args):
    target, name, positions, fc = args
    irs = [sio.loadmat(os.path.join(target, f"ir_{p[0]}_{p[1]}.mat"))["ImpulseResponse"][:, 0]
           for p in positions]
    try:
        res = fit_modes(irs, 1 / FS, fc)
    except ValueError:
        return name, []
    return name, [(c.freq_hz, c.t60_s, c.amplitudes) for c in res.modes]


def _dedupe(modes):
    out = []
    for m in sorted(modes, key=lambda m: m[0]):
        if not out or abs(m[0] - out[-1][0]) >= 0.4:
            out.append(m)
    return out


def _match(a, ref) -> bool:
    return any(abs(a[0] - x[0]) < 0.5 and abs(a[1] - x[1]) <= 0.15 * x[1] for x in ref)


def evaluate(target: str) -> None:
    with open(os.path.join(target, "sets.json"), encoding="utf-8") as f:
        sets = {k: [tuple(p) for p in v] for k, v in json.load(f).items()}
    combos = {}
    for d in range(3):
        combos[f"sofa{d}"] = sets[f"sofa{d}"]
        combos[f"sofa{d}+2"] = sets[f"sofa{d}"] + sets[f"extra{d}"]
        combos[f"raumA{d}"] = sets[f"raumA{d}"]
        combos[f"raumB{d}"] = sets[f"raumB{d}"]
    with Pool() as pool:
        results = pool.map(_job, [(target, k, v, fc) for k, v in combos.items() for fc in CENTERS], chunksize=2)
    found = {k: [] for k in combos}
    for name, modes in results:
        found[name] += modes
    found = {k: _dedupe(v) for k, v in found.items()}
    theo = _theoretical_modes()
    print("Theoretische Moden <=125 Hz:", ", ".join(f"{f:.1f}{n}" for f, n in theo if f <= 125))
    for d in range(3):
        a, b = found[f"raumA{d}"], found[f"raumB{d}"]
        print(f"\n=== Ziehung {d} ===")
        for k in (f"raumA{d}", f"raumB{d}", f"sofa{d}", f"sofa{d}+2"):
            print(f"{k}: {len(found[k])} Moden: " + ", ".join(f"{f:.1f}/{t:.2f}" for f, t, _ in found[k]))
        print(f"Reproduzierbar A->B: {sum(_match(m, b) for m in a)}/{len(a)}; "
              f"B->A: {sum(_match(m, a) for m in b)}/{len(b)}")
        for k in (f"sofa{d}", f"sofa{d}+2"):
            s = found[k]
            print(f"{k}: in Raum-Saetzen bestaetigt {sum(_match(m, a + b) for m in s)}/{len(s)}")
    print("\n=== Benennung (Raum-Saetze): naechste Rechteckmode +-8 %, Korrelation |Amplitude| vs |psi| ===")
    rows = []
    for k in [f"raum{s}{d}" for d in range(3) for s in "AB"]:
        pts = [(*grid_xy(*p), Z_MIC) for p in combos[k]]
        for f, t, amps in found[k]:
            best = None
            for ft, n in theo:
                if abs(ft - f) > 0.08 * f:
                    continue
                v = np.array([abs(_psi(n, p) * _psi(n, SRC)) for p in pts])
                amp = np.array(amps)
                if v.std() < 1e-9 or amp.std() < 1e-12:
                    continue
                r = float(np.corrcoef(v, amp)[0, 1])
                if best is None or r > best[0]:
                    best = (r, ft, n)
            rows.append((k, f, t, best))
    print(f"Muster-Korrelation >= 0,8: {sum(1 for r in rows if r[3] and r[3][0] >= 0.8)}/{len(rows)}")
    for k, f, t, best in sorted(rows, key=lambda r: r[1]):
        tail = f"{best[1]:.1f} Hz {best[2]} r={best[0]:.2f}" if best else "kein Kandidat"
        print(f"  {k:7s} {f:6.1f} Hz T60 {t:.2f} s -> {tail}")


LOO_CENTERS = [float(c) for c in np.arange(28.0, 149.0, 4.0)]


def _loo_job(args):
    target, name, positions = args
    irs = [sio.loadmat(os.path.join(target, f"ir_{p[0]}_{p[1]}.mat"))["ImpulseResponse"][:, 0]
           for p in positions]
    pts = [(*grid_xy(*p), Z_MIC) for p in positions]
    return name, loo_k1(irs, pts, ROOM, 1 / FS, LOO_CENTERS)


def leave_one_out(target: str) -> None:
    """K1 (Kontrollinstanz 3a) auf 7er-Raum-Saetzen und 9er-Saetzen (Sofa-Flaeche + 2 Raumpositionen)."""
    with open(os.path.join(target, "sets.json"), encoding="utf-8") as f:
        sets = {k: [tuple(p) for p in v] for k, v in json.load(f).items()}
    jobs = []
    for d in range(3):
        jobs += [(target, f"raumA{d}", sets[f"raumA{d}"]), (target, f"raumB{d}", sets[f"raumB{d}"]),
                 (target, f"sofa{d}+2", sets[f"sofa{d}"] + sets[f"extra{d}"])]
    with Pool(len(jobs)) as pool:
        results = pool.map(_loo_job, jobs)
    for name, r in results:
        med = f"{r.median_model_err_db:.2f}" if r.median_model_err_db is not None else "-"
        bmed = f"{r.median_baseline_err_db:.2f}" if r.median_baseline_err_db is not None else "-"
        print(f"{name:9s} {r.verdict:16s} Median Modell {med} dB, Median Basislinie {bmed} dB "
              f"(Modell besser in {r.share_model_better:.0%} der Durchlaeufe)")
        for fo in r.folds:
            me = f"{fo.model_err_db:.2f}" if fo.model_err_db is not None else "-"
            be = f"{fo.baseline_err_db:.2f}" if fo.baseline_err_db is not None else "-"
            print(f"    Pos {fo.held_out}: {fo.n_modes} Moden, Modell {me} dB, Basis {be} dB")


if __name__ == "__main__":
    command, directory = sys.argv[1], sys.argv[2]
    os.makedirs(directory, exist_ok=True)
    {"download": download, "eval": evaluate, "loo": leave_one_out}[command](directory)

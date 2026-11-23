"""gm/Id lookup tables for nfet_01v8 and pfet_01v8.

The gm/Id method sizes a transistor from what it has to do, not from W
and L directly. You pick an efficiency gm/Id (how much transconductance
each microamp buys: high in weak inversion, low in strong inversion) and a
length L (gain against speed). The table then gives the current density
Id/W, the intrinsic gain gm/gds and the transit frequency fT. W follows as
Id / (Id/W).

The tables come from DC sweeps of one transistor (W = 5 um) in ngspice:
|Vgs| from 0 to 1.8 V for each L and each |Vds| of the grid, source and
bulk tied to the rail. Everything is stored with positive signs, so the
NMOS and PMOS tables read the same way.
"""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import ngspice, pdk

W_REF_UM = 5.0  # width of the characterised device
L_GRID_UM = (0.15, 0.2, 0.3, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0)
VDS_GRID = (0.3, 0.6, 0.9)  # |Vds| in V
VGS_STEP = 0.005  # V
VDD = 1.8

DEVICES = {"nfet": "sky130_fd_pr__nfet_01v8", "pfet": "sky130_fd_pr__pfet_01v8"}
_PARAMS = ("gm", "gds", "cgg", "vdsat")
FIELDS = ("device", "l_um", "vds", "vgs", "id_a", "gm", "gds", "cgg", "vdsat")


class LookupError_(ValueError):
    """The requested point is outside the table."""


def _sweep_netlist(device: str, l_um: float, vds: float, w_um: float) -> str:
    model = DEVICES[device]
    if device == "nfet":
        body = [
            f"XM d g 0 0 {model} W={w_um} L={l_um} nf=1",
            "Vgs g 0 0",
            f"Vds d 0 {vds}",
        ]
    else:
        # Source and bulk at VDD; "Vgs vdd g x" holds V(vdd) - V(g) = x = |Vgs|.
        body = [
            f"XM d g vdd vdd {model} W={w_um} L={l_um} nf=1",
            f"VDD vdd 0 {VDD}",
            "Vgs vdd g 0",
            f"Vds vdd d {vds}",
        ]
    return "\n".join([f"* gm/Id sweep {device} L={l_um} |Vds|={vds}", '.lib "models.lib" tt',
                      *body, ".end"]) + "\n"


def sweep(device: str, l_um: float, vds: float, w_um: float = W_REF_UM,
          section: str = "tt") -> dict[str, np.ndarray]:
    """DC sweep of |Vgs| at fixed |Vds|; returns positive Id, gm, gds, cgg, vdsat."""
    if device not in DEVICES:
        raise ValueError(f"device must be one of {tuple(DEVICES)}")
    prefix = f"@m.xm.m{DEVICES[device]}"
    vectors = [f"{prefix}[{p}]" for p in _PARAMS] + ["i(vds)"]
    commands = "save " + " ".join(vectors) + f"\ndc Vgs 0 {VDD} {VGS_STEP}"
    data = ngspice.run(_sweep_netlist(device, l_um, vds, w_um).replace(" tt\n", f" {section}\n"),
                       commands, vectors, model_lib=pdk.model_library(section))
    # Vds is "d to 0" for the NMOS (current flows into d through the device,
    # i(vds) negative) and "vdd to d" for the PMOS (current leaves vdd
    # through the source, i(vds) positive); abs() covers both.
    return {
        "vgs": data["scale"],
        "id_a": np.abs(data["i(vds)"]),
        **{p: np.abs(data[f"{prefix}[{p}]"]) for p in _PARAMS},
    }


def build_table(out_csv: Path, workers: int = 8) -> Path:
    """Sweep every (device, L, |Vds|) of the grid and write one CSV."""
    from concurrent.futures import ThreadPoolExecutor

    jobs = [(d, l, v) for d in DEVICES for l in L_GRID_UM for v in VDS_GRID]
    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(lambda j: sweep(*j), jobs))
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with open(out_csv, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(FIELDS)
        for (d, l, v), r in zip(jobs, results):
            for k in range(len(r["vgs"])):
                w.writerow([d, l, v, f"{r['vgs'][k]:.4f}", *(f"{r[p][k]:.6e}"
                            for p in ("id_a", "gm", "gds", "cgg", "vdsat"))])
    return out_csv


@dataclass(frozen=True)
class Point:
    """One operating point read from the table, for W = W_REF_UM."""
    gm_id: float  # 1/V
    vgs: float  # |Vgs| in V
    id_w: float  # A per um of width
    gm_gds: float  # intrinsic gain (V/V)
    ft_hz: float  # gm / (2 pi Cgg)
    vdsat: float  # V


class GmIdTable:
    """Interpolates the CSV written by `build_table`."""

    def __init__(self, csv_path: Path):
        self._curves: dict[tuple[str, float, float], dict[str, np.ndarray]] = {}
        rows: dict[tuple[str, float, float], list[list[float]]] = {}
        with open(csv_path, newline="") as f:
            for r in csv.DictReader(f):
                key = (r["device"], float(r["l_um"]), float(r["vds"]))
                rows.setdefault(key, []).append(
                    [float(r[k]) for k in ("vgs", "id_a", "gm", "gds", "cgg", "vdsat")])
        for key, values in rows.items():
            a = np.array(values)
            vgs, id_a, gm, gds, cgg, vdsat = a.T
            with np.errstate(divide="ignore", invalid="ignore"):
                gm_id = gm / id_a
            # gm/Id peaks in weak inversion and then falls as Vgs rises.
            # Only a strictly decreasing branch can be inverted. The PMOS
            # model has a small bump (about 0.05 1/V) on that branch, around
            # |Vgs| = 0.4-0.93 V depending on L, so I start after the last
            # point where the curve rises again. For the PMOS this caps the
            # usable gm/Id at 14-17.5 1/V (docs/j1-hand-design.md).
            valid = id_a > 1e-12
            rising = np.nonzero(valid[1:] & (np.diff(gm_id) >= 0))[0]
            k0 = int(rising[-1]) + 1 if rising.size else int(np.argmax(valid))
            sl = slice(k0, None)
            self._curves[key] = {
                "gm_id": gm_id[sl], "vgs": vgs[sl], "id_w": id_a[sl] / W_REF_UM,
                "gm_gds": gm[sl] / gds[sl], "ft_hz": gm[sl] / (2 * math.pi * cgg[sl]),
                "vdsat": vdsat[sl],
            }

    def keys(self) -> list[tuple[str, float, float]]:
        return sorted(self._curves)

    def curve(self, device: str, l_um: float, vds: float) -> dict[str, np.ndarray]:
        key = (device, float(l_um), float(vds))
        if key not in self._curves:
            raise LookupError_(f"no curve for {key}; L grid {L_GRID_UM}, |Vds| grid {VDS_GRID}")
        return self._curves[key]

    def at(self, device: str, l_um: float, vds: float, gm_id: float) -> Point:
        """Operating point at a given gm/Id (on the decreasing branch)."""
        c = self.curve(device, l_um, vds)
        lo, hi = float(c["gm_id"].min()), float(c["gm_id"].max())
        if not lo <= gm_id <= hi:
            raise LookupError_(f"gm/Id = {gm_id} outside [{lo:.2f}, {hi:.2f}] for "
                               f"{device} L={l_um} |Vds|={vds}")
        # np.interp needs increasing x: the branch decreases, so reverse it.
        x = c["gm_id"][::-1]

        def interp(name: str) -> float:
            return float(np.interp(gm_id, x, c[name][::-1]))

        return Point(gm_id=gm_id, vgs=interp("vgs"), id_w=interp("id_w"),
                     gm_gds=interp("gm_gds"), ft_hz=interp("ft_hz"), vdsat=interp("vdsat"))

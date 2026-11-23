"""J1: does a table measured at W = 5 um hold for other widths?

The gm/Id method assumes that, at a given gm/Id and L, the current density
Id/W and the intrinsic gain gm/gds do not depend on W. In the sky130 models
the threshold depends on W (narrow- and wide-width terms), so I check it:
same sweep at W = 1, 2.95, 20 and 100 um, compared with W = 5 um at
gm/Id = 12 and 18. Also writes the ratio Cgg / (Cox W L) of long devices,
a sanity check of the capacitances used for fT.

Writes results/j1/width_scaling.csv. Run from the repository root:

    python experiments/j1_width_check.py
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opamp_bench import gmid  # noqa: E402

OUT = ROOT / "results" / "j1"
WIDTHS_UM = (1.0, 2.95, 20.0, 100.0)
CASES = {"nfet": (0.5, 1.0), "pfet": (0.5, 0.75, 1.0)}
GM_ID = (12.0, 18.0)
VDS = 0.6
EPS_OX = 3.9 * 8.854e-12  # F/m
TOX_M = 4.148e-9  # sw_tox_lv_nom in models_global.spice


def branch_value(sweep: dict, w_um: float, gm_id: float, field: str) -> float:
    """Value of Id/W, gm/gds or Vgs at `gm_id`, on the decreasing branch."""
    gi = sweep["gm"] / np.maximum(sweep["id_a"], 1e-30)
    valid = sweep["id_a"] > 1e-12
    rising = np.nonzero(valid[1:] & (np.diff(gi) >= 0))[0]
    k0 = rising[-1] + 1 if rising.size else 0
    if not gi[k0:].min() <= gm_id <= gi[k0:].max():
        return float("nan")
    values = {"id_w": sweep["id_a"] / w_um, "gm_gds": sweep["gm"] / sweep["gds"],
              "vgs": sweep["vgs"]}[field]
    return float(np.interp(gm_id, gi[k0:][::-1], values[k0:][::-1]))


def main() -> None:
    rows = []
    for device, lengths in CASES.items():
        for l in lengths:
            ref = gmid.sweep(device, l, VDS, w_um=gmid.W_REF_UM)
            for w in WIDTHS_UM:
                s = gmid.sweep(device, l, VDS, w_um=w)
                for g in GM_ID:
                    r = {f: branch_value(s, w, g, f) / branch_value(ref, gmid.W_REF_UM, g, f)
                         for f in ("id_w", "gm_gds")}
                    dvgs = branch_value(s, w, g, "vgs") - branch_value(ref, gmid.W_REF_UM, g, "vgs")
                    rows.append({"device": device, "l_um": l, "w_um": w, "gm_id": g,
                                 "id_w_ratio": r["id_w"], "gm_gds_ratio": r["gm_gds"],
                                 "dvgs_mv": dvgs * 1e3})
                    print(f"{device} L={l} W={w:g} gm/Id={g:g}: Id/W x{r['id_w']:.3f}, "
                          f"gm/gds x{r['gm_gds']:.3f}, dVgs {dvgs*1e3:+.0f} mV")
    cox = EPS_OX / TOX_M
    for device in CASES:
        for l in (2.0, 4.0):
            s = gmid.sweep(device, l, 0.9, w_um=gmid.W_REF_UM)
            ratio = s["cgg"][-1] / (cox * gmid.W_REF_UM * 1e-6 * l * 1e-6)
            rows.append({"device": device, "l_um": l, "w_um": gmid.W_REF_UM, "gm_id": "",
                         "id_w_ratio": "", "gm_gds_ratio": "", "dvgs_mv": "",
                         "cgg_over_cox_wl": ratio})
            print(f"{device} L={l}: Cgg / (Cox W L) at |Vgs| = 1.8 V = {ratio:.3f}")
    fields = ["device", "l_um", "w_um", "gm_id", "id_w_ratio", "gm_gds_ratio", "dvgs_mv",
              "cgg_over_cox_wl"]
    with open(OUT / "width_scaling.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()

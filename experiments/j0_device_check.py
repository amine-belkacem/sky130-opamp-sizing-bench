"""J0: can I trust the reduced model library for corners and Monte Carlo?

Checks on one nfet_01v8 and one pfet_01v8 at |Vgs| = |Vds| = 0.9 V:

1. the five process corners, reduced library vs the PDK's own library;
2. global process variation (mc): the same seeds on both libraries must
   give the same currents (the full library costs 10 s per run, so 40 draws);
3. local mismatch (tt_mm): the spread of the drain current against a
   prediction from the model equations, for a minimum-size device and a
   larger one, 1000 draws each.

The mismatch prediction: the model adds to the threshold a Gaussian term
of standard deviation A / sqrt(W L) (A = 3.356 mV um for the NMOS,
5.856 mV um for the PMOS, models_global.spice). For the NMOS the PDK then
multiplies the whole threshold shift by a geometry factor k_geom; for the
PMOS it does not. Linearising, sigma(Id) = |dId/dVth| * sigma(Vth), and I
get dId/dVth by shifting the corner threshold parameter by +/-1 mV.

Writes CSV files in results/j0/. Run from the repository root:

    python experiments/j0_device_check.py
"""

from __future__ import annotations

import csv
import math
import statistics
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opamp_bench import devices, ngspice, pdk  # noqa: E402
from opamp_bench.seeds import draw_seeds  # noqa: E402

OUT = ROOT / "results" / "j0"
WORKERS = 8  # one ngspice process per core on my PC
MASTER_SEED = 2026
N_MC_FULL = 40
N_MISMATCH = 1000
SIZES = [(1.0, 0.15), (4.0, 1.0)]  # (W, L) in um: minimum length, then a larger device
A_VTH = {"nfet": 3.356e-3, "pfet": 5.856e-3}  # V*um
DVTH_STEP = 1e-3  # V, for the numerical derivative


def k_geom(device: str, w: float, l: float) -> float:
    """Geometry factor the PDK applies to the threshold shift (delvto)."""
    if device == "nfet":
        return (0.008 * 8 / l + 0.992) * (0.035 * 7 / w + 0.965) * (0.001 * 56 / (w * l) + 0.999)
    return (0.0230 * 8 / l + 0.9770) * (0.028 * 7 / w + 0.972) * (0.0005 * 56 / (w * l) + 0.9995)


def currents_with_vth_shift(w: float, l: float, shift: float) -> dict[str, float]:
    """tt currents with the corner threshold parameter of both devices moved by `shift`."""
    net = devices.pair_netlist("tt", w_um=w, l_um=l).replace(
        ".end\n",
        f".param sw_vth0_sky130_fd_pr__nfet_01v8={shift}\n"
        f".param sw_vth0_sky130_fd_pr__pfet_01v8={shift}\n.end\n",
    )
    d = ngspice.run(net, "op", ["i(vdn0)", "i(vdp0)"], model_lib=pdk.model_library("tt"))
    return {"nfet": -float(d["i(vdn0)"][0]), "pfet": float(d["i(vdp0)"][0])}


def predicted_spread(w: float, l: float) -> dict[str, float]:
    """Relative sigma of the drain current due to mismatch, from the equations."""
    i0 = currents_with_vth_shift(w, l, 0.0)
    up = currents_with_vth_shift(w, l, +DVTH_STEP)
    dn = currents_with_vth_shift(w, l, -DVTH_STEP)
    out = {}
    for d in ("nfet", "pfet"):
        # The shift above went through k_geom for both devices: divide it out
        # to get the sensitivity to the threshold shift itself.
        did_dvth = (up[d] - dn[d]) / (2 * DVTH_STEP) / k_geom(d, w, l)
        sigma_vth = A_VTH[d] / math.sqrt(w * l)
        if d == "nfet":
            sigma_vth *= k_geom(d, w, l)
        out[d] = abs(did_dvth) * sigma_vth / i0[d]
        out[f"{d}_sigma_vth_mv"] = sigma_vth * 1e3
    return out


def parallel(fn, seeds):
    with ThreadPoolExecutor(WORKERS) as pool:
        return list(pool.map(fn, seeds))


def write_csv(name: str, rows: list[dict]) -> None:
    with open(OUT / name, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    full_lib = pdk.full_library()

    # 1. corners
    rows = []
    for corner in pdk.CORNERS:
        red = devices.pair_currents(corner)
        ref = devices.pair_currents(corner, library=full_lib)
        for d in ("nfet", "pfet"):
            rows.append({"corner": corner, "device": d, "id_reduced_a": red[d][0],
                         "id_full_pdk_a": ref[d][0], "rel_diff": red[d][0] / ref[d][0] - 1})
    write_csv("device_corners.csv", rows)
    print(f"corners: worst |reduced/PDK - 1| = {max(abs(r['rel_diff']) for r in rows):.1e}")

    # 2. process Monte Carlo, draw by draw
    seeds = draw_seeds(MASTER_SEED, N_MC_FULL)
    red = parallel(lambda s: devices.pair_currents("mc", seed=s), seeds)
    ref = parallel(lambda s: devices.pair_currents("mc", library=full_lib, seed=s), seeds)
    rows = [{"seed": s, "device": d, "id_reduced_a": a[d][0], "id_full_pdk_a": b[d][0]}
            for s, a, b in zip(seeds, red, ref) for d in ("nfet", "pfet")]
    write_csv("device_mc_process.csv", rows)
    same = sum(r["id_reduced_a"] == r["id_full_pdk_a"] for r in rows)
    print(f"process MC: {same}/{len(rows)} draws identical between the two libraries")
    tt = devices.pair_currents("tt")
    for d in ("nfet", "pfet"):
        ids = [r["id_reduced_a"] for r in rows if r["device"] == d]
        print(f"  {d}: mean {statistics.mean(ids)*1e6:.3f} uA (tt {tt[d][0]*1e6:.3f}), "
              f"sigma {statistics.stdev(ids)/tt[d][0]*100:.1f} % of tt")

    # 3. mismatch against the hand prediction
    seeds = draw_seeds(MASTER_SEED + 1, N_MISMATCH)
    summary = []
    for w, l in SIZES:
        pred = predicted_spread(w, l)
        i0 = devices.pair_currents("tt", w_um=w, l_um=l)
        draws = parallel(lambda s: devices.pair_currents("tt_mm", seed=s, w_um=w, l_um=l), seeds)
        for d in ("nfet", "pfet"):
            rel = [x[d][0] / i0[d][0] - 1 for x in draws]
            measured = statistics.stdev(rel)
            # Standard error of a sample standard deviation: sigma / sqrt(2 (n - 1)).
            se = measured / math.sqrt(2 * (len(rel) - 1))
            summary.append({"w_um": w, "l_um": l, "device": d, "n": len(rel),
                            "sigma_vth_mv": pred[f"{d}_sigma_vth_mv"],
                            "predicted_rel_sigma": pred[d], "measured_rel_sigma": measured,
                            "measured_se": se, "ratio": measured / pred[d]})
            print(f"mismatch W={w} L={l} {d}: sigma(Vth) {pred[f'{d}_sigma_vth_mv']:.2f} mV, "
                  f"sigma(Id) predicted {pred[d]*100:.2f} %, measured {measured*100:.2f} "
                  f"+/- {se*100:.2f} %, ratio {measured/pred[d]:.3f}")
    write_csv("device_mismatch.csv", summary)


if __name__ == "__main__":
    main()

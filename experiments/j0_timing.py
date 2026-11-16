"""J0: how long does one simulation take? (requirement R2)

The answer sets the budget of the whole benchmark, so I measure it before
writing any optimiser:

- one transistor pair, operating point, with the PDK's full library and with
  the reduced library (this is where the 10 s per run came from);
- a two-stage Miller op-amp, operating point + AC sweep (1 Hz to 1 GHz,
  50 points per decade), run one after the other, then 8 at a time.

The op-amp sizes below are placeholders I picked so the circuit biases
correctly. It is not the J1 design and its metrics mean nothing yet; only
the time matters here.

Writes results/j0/timing.csv and results/j0/timing_samples.csv. Run from
the repository root:

    python experiments/j0_timing.py
"""

from __future__ import annotations

import csv
import os
import platform
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opamp_bench import devices, ngspice, pdk  # noqa: E402
from opamp_bench.measure import ac_metrics  # noqa: E402

OUT = ROOT / "results" / "j0"
N_FULL = 5  # the full library is slow; 5 runs are enough to see it
N_SEQ = 100  # R2: mean and standard deviation over 100 simulations
N_PAR = 400
WORKERS = 8

AC_SWEEP = "ac dec 50 1 1e9"

PLACEHOLDER_OPAMP = """* placeholder two-stage Miller op-amp (J0 timing only, not a design)
.lib "models.lib" tt
VDD vdd 0 1.8
Ib vdd nb 20u
XM8 nb nb 0 0 sky130_fd_pr__nfet_01v8 W=4 L=1
XM5 tail nb 0 0 sky130_fd_pr__nfet_01v8 W=4 L=1
XM1 x inn tail 0 sky130_fd_pr__nfet_01v8 W=8 L=0.5
XM2 y inp tail 0 sky130_fd_pr__nfet_01v8 W=8 L=0.5
XM3 x x vdd vdd sky130_fd_pr__pfet_01v8 W=4 L=0.5
XM4 y x vdd vdd sky130_fd_pr__pfet_01v8 W=4 L=0.5
XM6 out y vdd vdd sky130_fd_pr__pfet_01v8 W=32 L=0.5
XM7 out nb 0 0 sky130_fd_pr__nfet_01v8 W=16 L=1
Cc y out 1p
CL out 0 2p
* DC: unity-gain feedback through 1 GOhm; AC: 1 F grounds the inverting
* input, so the sweep sees the open loop above a few nHz.
Vinp inp 0 dc 0.9 ac 1
Rfb out inn 1G
Cfb inn 0 1
.end
"""


def timed(fn) -> float:
    t0 = time.perf_counter()
    fn()
    return time.perf_counter() - t0


def run_opamp():
    return ngspice.run(PLACEHOLDER_OPAMP, f"op\n{AC_SWEEP}", ["v(out)"],
                       model_lib=pdk.model_library("tt"), complex_vectors=True)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    full_lib = pdk.full_library()
    pdk.model_library("tt")  # build the cache outside the timed runs

    samples: dict[str, list[float]] = {
        "pair_op_full_pdk": [timed(lambda: devices.pair_currents("tt", library=full_lib))
                             for _ in range(N_FULL)],
        "pair_op_reduced": [timed(lambda: devices.pair_currents("tt")) for _ in range(N_SEQ)],
        "opamp_op_ac_reduced": [timed(run_opamp) for _ in range(N_SEQ)],
    }

    t0 = time.perf_counter()
    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(lambda _: run_opamp(), range(N_PAR)))
    wall = time.perf_counter() - t0

    rows = []
    for name, ts in samples.items():
        rows.append({"case": name, "n": len(ts), "mean_s": statistics.mean(ts),
                     "std_s": statistics.stdev(ts), "min_s": min(ts), "max_s": max(ts)})
    rows.append({"case": f"opamp_op_ac_reduced_{WORKERS}_parallel_per_sim", "n": N_PAR,
                 "mean_s": wall / N_PAR, "std_s": "", "min_s": "", "max_s": ""})

    with open(OUT / "timing.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    with open(OUT / "timing_samples.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["case", "run", "seconds"])
        for name, ts in samples.items():
            w.writerows([name, k, t] for k, t in enumerate(ts))

    m = ac_metrics(*(lambda d: (d["scale"], d["v(out)"]))(run_opamp()))
    print(f"machine: {platform.processor()} | {os.cpu_count()} logical cores | "
          f"ngspice {ngspice.version()} | Python {platform.python_version()}")
    for r in rows:
        std = f" +/- {r['std_s']:.3f}" if r["std_s"] != "" else ""
        print(f"{r['case']:42s} n={r['n']:4d}  {r['mean_s']:.3f}{std} s")
    print(f"placeholder op-amp (sanity only): A0 {m.dc_gain_db:.1f} dB, "
          f"f_u {m.ugf_hz/1e6:.2f} MHz, PM {m.phase_margin_deg:.1f} deg")


if __name__ == "__main__":
    main()

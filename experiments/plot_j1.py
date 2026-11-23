"""Figures of J1 from the CSV files in results/j1/ (no simulation here).

    python experiments/plot_j1.py
"""

from __future__ import annotations

import csv
import math
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opamp_bench import gmid  # noqa: E402
from opamp_bench.measure import ac_metrics  # noqa: E402

RES = ROOT / "results" / "j1"
FIG = RES / "figures"

# Series order of the project palette (blue and orange only as a last resort).
SERIES = ["#1baf7a", "#6250d6", "#e87ba4", "#eda100", "#008300"]
GREY = "#8a8986"
L_SHOWN = (0.15, 0.5, 1.0, 2.0, 4.0)
SPEC = {"dc_gain_db": 65.0, "ugf_hz": 15e6, "phase_margin_deg": 60.0}


def gmid_curves() -> None:
    table = gmid.GmIdTable(RES / "gmid_table.csv")
    fig, axes = plt.subplots(2, 3, figsize=(12, 7), sharex=True)
    panels = [("id_w", "Id/W (A/µm)", True), ("gm_gds", "gm/gds (V/V)", True),
              ("ft_hz", "fT (Hz)", True)]
    for row, device in enumerate(("nfet", "pfet")):
        for col, (field, label, log) in enumerate(panels):
            ax = axes[row, col]
            for l, color in zip(L_SHOWN, SERIES):
                c = table.curve(device, l, 0.9)
                ax.plot(c["gm_id"], c[field], color=color, lw=1.6, label=f"L = {l:g} µm")
            ax.set_yscale("log" if log else "linear")
            ax.set_ylabel(label)
            ax.grid(alpha=0.3, which="both")
            ax.set_title(f"{device}_01v8, |Vds| = 0.9 V", fontsize=10)
            if row == 1:
                ax.set_xlabel("gm/Id (1/V)")
    axes[0, 0].legend(fontsize=8, frameon=False)
    fig.suptitle("sky130 gm/Id tables (W = 5 µm, tt, 27 °C)", fontsize=11)
    fig.tight_layout()
    fig.savefig(FIG / "j1_gmid_tables.png", dpi=150)
    plt.close(fig)


def bode() -> None:
    with open(RES / "hand_design_bode.csv", newline="") as f:
        rows = list(csv.DictReader(f))
    freq = np.array([float(r["freq_hz"]) for r in rows])
    gain = np.array([complex(float(r["gain_re"]), float(r["gain_im"])) for r in rows])
    m = ac_metrics(freq, gain)
    mag = 20 * np.log10(np.abs(gain))
    phase = np.degrees(np.unwrap(np.angle(gain)))
    phase -= 180.0 * round(phase[0] / 180.0)

    fig, (a1, a2) = plt.subplots(2, 1, figsize=(8, 6), sharex=True)
    a1.semilogx(freq, mag, color=SERIES[0], lw=1.8, label="hand design, simulated (tt, 27 °C)")
    a1.axhline(SPEC["dc_gain_db"], color=GREY, ls="--", lw=1)
    a1.text(1.3, SPEC["dc_gain_db"] - 7, f"spec A0 ≥ {SPEC['dc_gain_db']:g} dB", color=GREY, fontsize=9)
    a1.axhline(0, color="black", lw=0.6)
    a1.axvline(SPEC["ugf_hz"], color=GREY, ls="--", lw=1)
    a1.text(SPEC["ugf_hz"] * 0.55, -45, "spec f_u ≥ 15 MHz", color=GREY, fontsize=9, ha="right")
    a1.plot([m.ugf_hz], [0], "o", color=SERIES[1])
    a1.annotate(f"A0 = {m.dc_gain_db:.1f} dB", (1, m.dc_gain_db), (30, m.dc_gain_db + 4), fontsize=9)
    a1.annotate(f"f_u = {m.ugf_hz/1e6:.2f} MHz", (m.ugf_hz, 0), (m.ugf_hz * 2, 15), fontsize=9,
                arrowprops={"arrowstyle": "-", "color": SERIES[1]})
    a1.set_ylabel("|A| (dB)")
    a1.set_ylim(-60, 95)
    a1.grid(alpha=0.3, which="both")
    a1.legend(fontsize=8, frameon=False, loc="lower left")

    a2.semilogx(freq, phase, color=SERIES[0], lw=1.8)
    a2.axhline(-180 + SPEC["phase_margin_deg"], color=GREY, ls="--", lw=1)
    a2.text(1.3, -180 + SPEC["phase_margin_deg"] + 4, "phase at f_u must stay above -120° (PM ≥ 60°)",
            color=GREY, fontsize=9)
    phase_u = -180 + m.phase_margin_deg
    a2.plot([m.ugf_hz], [phase_u], "o", color=SERIES[1])
    a2.annotate(f"PM = {m.phase_margin_deg:.1f}°", (m.ugf_hz, phase_u), (m.ugf_hz * 2, phase_u + 25),
                fontsize=9, arrowprops={"arrowstyle": "-", "color": SERIES[1]})
    a2.set_ylabel("phase (°)")
    a2.set_xlabel("frequency (Hz)")
    a2.set_ylim(-270, 10)
    a2.grid(alpha=0.3, which="both")
    fig.suptitle("Open-loop response of the hand design (2 simulations used)", fontsize=11)
    fig.tight_layout()
    fig.savefig(FIG / "j1_hand_design_bode.png", dpi=150)
    plt.close(fig)
    if not math.isfinite(m.phase_margin_deg):
        raise RuntimeError("phase margin is not finite")


def main() -> None:
    FIG.mkdir(parents=True, exist_ok=True)
    gmid_curves()
    bode()
    print(f"figures written to {FIG}")


if __name__ == "__main__":
    main()

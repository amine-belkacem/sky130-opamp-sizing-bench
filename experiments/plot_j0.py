"""Figures of J0 from the CSV files in results/j0/ (no simulation here).

    python experiments/plot_j0.py
"""

from __future__ import annotations

import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results" / "j0"
FIG = RES / "figures"

# Project palette: blue and orange only as a last resort.
TEAL, PURPLE, GREY = "#1baf7a", "#6250d6", "#8a8986"


def read(name: str) -> list[dict]:
    with open(RES / name, newline="") as f:
        return list(csv.DictReader(f))


def time_per_sim() -> None:
    rows = {r["case"]: r for r in read("timing.csv")}
    cases = [
        ("pair_op_full_pdk", "1 NMOS + 1 PMOS, op\nPDK full library", GREY),
        ("pair_op_reduced", "1 NMOS + 1 PMOS, op\nreduced library", TEAL),
        ("opamp_op_ac_reduced", "op-amp, op + AC\nreduced library", TEAL),
        ("opamp_op_ac_reduced_8_parallel_per_sim", "op-amp, op + AC\n8 in parallel (per sim)", PURPLE),
    ]
    fig, ax = plt.subplots(figsize=(7.5, 3.6))
    for y, (key, label, color) in enumerate(cases):
        r = rows[key]
        mean = float(r["mean_s"])
        err = float(r["std_s"]) if r["std_s"] else None
        ax.barh(y, mean, color=color, xerr=err, capsize=3)
        txt = f"{mean:.3f} s" + (f" ± {err:.3f}" if err else "") + f"  (n={r['n']})"
        ax.text(mean * 1.6 if not err else (mean + err) * 1.3, y, txt, va="center", fontsize=9)
    ax.set_yticks(range(len(cases)), [c[1] for c in cases], fontsize=9)
    ax.invert_yaxis()
    ax.set_xscale("log")
    ax.set_xlim(0.01, 200)
    ax.set_xlabel("wall-clock time per simulation (s, log scale)")
    ax.set_title("ngspice 47, sky130 1.8 V devices, Windows 11, 8 logical cores", fontsize=10)
    ax.grid(axis="x", which="both", alpha=0.3)
    fig.tight_layout()
    fig.savefig(FIG / "j0_time_per_sim.png", dpi=150)
    plt.close(fig)


def mismatch() -> None:
    rows = read("device_mismatch.csv")
    labels, pred, meas, se = [], [], [], []
    for r in rows:
        labels.append(f"{r['device']}\nW={float(r['w_um']):g} L={float(r['l_um']):g} µm")
        pred.append(float(r["predicted_rel_sigma"]) * 100)
        meas.append(float(r["measured_rel_sigma"]) * 100)
        se.append(float(r["measured_se"]) * 100)
    x = range(len(rows))
    fig, ax = plt.subplots(figsize=(7.5, 3.8))
    width = 0.38
    ax.bar([i - width / 2 for i in x], pred, width, color=PURPLE, label="predicted from the model equations")
    ax.bar([i + width / 2 for i in x], meas, width, color=TEAL, yerr=se, capsize=3,
           label=f"measured, {rows[0]['n']} draws (± standard error)")
    for i in x:
        ax.text(i - width / 2, pred[i] + 0.3, f"{pred[i]:.2f}", ha="center", fontsize=8)
        ax.text(i + width / 2, meas[i] + se[i] + 0.3, f"{meas[i]:.2f}", ha="center", fontsize=8)
    ax.set_xticks(list(x), labels, fontsize=9)
    ax.set_ylabel("σ(Id) / Id from mismatch (%)")
    ax.set_title("Local mismatch, |Vgs| = |Vds| = 0.9 V, section tt_mm", fontsize=10)
    ax.legend(fontsize=8, frameon=False)
    ax.set_ylim(0, max(pred + meas) * 1.2)
    fig.tight_layout()
    fig.savefig(FIG / "j0_mismatch.png", dpi=150)
    plt.close(fig)


def main() -> None:
    FIG.mkdir(parents=True, exist_ok=True)
    time_per_sim()
    mismatch()
    print(f"figures written to {FIG}")


if __name__ == "__main__":
    main()

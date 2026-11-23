"""gm/Id tables: consistency with fresh sweeps and physical bounds.

Hand values used below:
- Thermal voltage at 27 C: UT = kT/q = 1.380649e-23 x 300.15 / 1.602177e-19
  = 25.87 mV, so 1/UT = 38.66 1/V. In weak inversion gm/Id = 1/(n UT) with
  a slope factor n > 1, so no device can exceed 38.66 1/V.
- Oxide capacitance: Cox = 3.9 x 8.854e-12 / 4.148e-9 = 8.32 fF/um^2. A long
  device in saturation has Cgg ~ 2/3 Cox W L plus overlaps, so between
  0.6 and 0.85 Cox W L (I measured 0.69 to 0.77, results/j1/width_scaling.csv).
"""

from pathlib import Path

import numpy as np
import pytest

from opamp_bench import gmid, pdk

pytestmark = [pytest.mark.ngspice, pytest.mark.pdk]

TABLE = Path(__file__).resolve().parents[1] / "results" / "j1" / "gmid_table.csv"
INV_UT = 1.602177e-19 / (1.380649e-23 * 300.15)  # 38.66 1/V


@pytest.fixture(scope="module")
def table():
    try:
        pdk.combined_dir()
    except pdk.PdkNotFoundError as exc:
        pytest.skip(str(exc))
    return gmid.GmIdTable(TABLE)


def test_table_matches_a_fresh_sweep(table):
    # The CSV keeps 7 significant digits: allow 1e-6 relative.
    fresh = gmid.sweep("nfet", 0.5, 0.6)
    import csv
    with open(TABLE, newline="") as f:
        stored = [r for r in csv.DictReader(f)
                  if r["device"] == "nfet" and float(r["l_um"]) == 0.5 and float(r["vds"]) == 0.6]
    for k in (100, 150, 250, 360):
        got, expected = float(stored[k]["id_a"]), fresh["id_a"][k]
        assert got == pytest.approx(expected, rel=1e-6), (
            f"ECHEC Id table Vgs={stored[k]['vgs']}: obtenu={got!r}, attendu={expected!r}")


def test_every_branch_is_strictly_decreasing(table):
    for key in table.keys():
        g = table.curve(*key)["gm_id"]
        assert np.all(np.diff(g) < 0), f"ECHEC branche non monotone pour {key}"


def test_gm_over_id_stays_below_one_over_ut(table):
    for key in table.keys():
        top = float(table.curve(*key)["gm_id"].max())
        assert 10.0 < top < INV_UT, (
            f"ECHEC gm/Id max {key}: obtenu={top:.2f}, attendu entre 10 et {INV_UT:.2f}")


def test_longer_channel_gives_more_intrinsic_gain(table):
    # Channel-length modulation weakens with L: gm/gds must rise from 0.15 to 1 um.
    for device in ("nfet", "pfet"):
        short = table.at(device, 0.15, 0.9, 10.0).gm_gds
        long = table.at(device, 1.0, 0.9, 10.0).gm_gds
        assert long > 3 * short, (
            f"ECHEC gm/gds {device}: obtenu L=1 {long:.0f} contre L=0.15 {short:.0f}, attendu > 3x")


def test_gate_capacitance_of_long_devices(table):
    cox = 3.9 * 8.854e-12 / 4.148e-9
    for device in ("nfet", "pfet"):
        s = gmid.sweep(device, 4.0, 0.9)
        ratio = s["cgg"][-1] / (cox * 5e-6 * 4e-6)
        assert 0.6 < ratio < 0.85, f"ECHEC Cgg/(Cox W L) {device}: obtenu={ratio:.3f}, attendu 0.6-0.85"


def test_lookup_outside_the_table_is_refused(table):
    with pytest.raises(gmid.LookupError_):
        table.at("pfet", 1.0, 0.9, 30.0)  # above the usable PMOS range
    with pytest.raises(gmid.LookupError_):
        table.at("nfet", 0.33, 0.9, 12.0)  # L not on the grid

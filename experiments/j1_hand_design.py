"""J1: hand design of the two-stage Miller op-amp with the gm/Id tables.

Every choice below is mine and written as a constant with its reason; the
script only does the arithmetic from the tables and prints each step, so
the numbers in docs/j1-hand-design.md can be regenerated.

Each simulation I run to check or tune the design is logged in
results/j1/hand_design_log.csv (requirement R3: "with the number of
simulations I used"). Iterations are explicit: ITERATIONS lists what I
changed after each run and why.

    python experiments/j1_hand_design.py
"""

from __future__ import annotations

import csv
import json
import math
import sys
from dataclasses import dataclass, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opamp_bench import gmid, opamp  # noqa: E402

OUT = ROOT / "results" / "j1"
TABLE = OUT / "gmid_table.csv"

# Specification (docs/requirements.md) and my design targets with margin.
SPEC = {"dc_gain_db": 65.0, "ugf_hz": 15e6, "phase_margin_deg": 60.0, "power_w": 250e-6}


@dataclass(frozen=True)
class Choices:
    """What a designer decides. Everything else follows from the tables."""
    gbw_target_hz: float = 18e6  # 20 % above the spec: the hand formulas are first order
    tail_mirror_factor: float = 1.0  # I(M5) / (W5/W8 x IB); 1 = ideal mirror
    cc_f: float = 0.6e-12  # Miller cap: 0.3 CL, large against the gate cap of M6
    gmid_1: float = 18.0  # input pair in moderate inversion: gm per uA, and low Vgs
    l1_um: float = 0.5  # pair: L = 0.5 already gives gm/gds ~ 110
    gmid_3: float = 12.0  # mirror load: stronger inversion than the pair (matching, noise)
    l3_um: float = 0.75  # PMOS gm/gds ~ 280 at L = 0.75
    gm6_over_gm1: float = 15.0  # RHP zero at 15 GBW, second pole far enough (see below)
    vds_1: float = 0.6  # |Vds| of the pair, read from the nearest table column
    vds_3: float = 0.9  # |Vds| of the diode-connected mirror (= |Vgs| ~ 1.1 V)
    vds_7: float = 0.9  # M7 sits at the 0.9 V output


ITERATIONS: list[tuple[str, dict, str]] = [
    ("first hand design", {}, "values computed from the tables"),
    ("correct the tail mirror and aim at f_u",
     {"tail_mirror_factor": 0.910, "gbw_target_hz": 19.3e6},
     "run 1: f_u 15.19 MHz, only 1.3 % above spec. Two causes in the operating point: "
     "M5 sits at Vds 0.19 V against 0.67 V for M8 and delivers 91.0 % of the mirrored "
     "current (gm1 63.0 uS instead of 67.9), and the second pole pulls f_u below GBW: "
     "f_u = GBW / sqrt(1 + (f_u/p2)^2), so 18 MHz at p2 = 46.6 MHz needs GBW = 19.3 MHz"),
]


def design(c: Choices, table: gmid.GmIdTable, show: bool = True) -> tuple[opamp.Sizing, dict]:
    say = print if show else (lambda *a, **k: None)
    two_pi = 2 * math.pi

    # Step 1. Input pair: GBW = gm1 / (2 pi Cc)  =>  gm1.
    gm1 = two_pi * c.gbw_target_hz * c.cc_f
    p1 = table.at("nfet", c.l1_um, c.vds_1, c.gmid_1)
    i1 = gm1 / c.gmid_1
    w1 = i1 / p1.id_w
    say(f"1. gm1 = 2 pi x {c.gbw_target_hz/1e6:g} MHz x {c.cc_f*1e12:g} pF = {gm1*1e6:.2f} uS")
    say(f"   gm/Id = {c.gmid_1:g} -> I1 = {i1*1e6:.3f} uA, I5 = 2 I1 = {2*i1*1e6:.3f} uA; "
        f"nominal I5 = 2 I1 / {c.tail_mirror_factor:.3f} = {2*i1/c.tail_mirror_factor*1e6:.3f} uA")
    say(f"   table nfet L={c.l1_um} |Vds|={c.vds_1}: Id/W = {p1.id_w*1e6:.3f} uA/um, "
        f"Vgs = {p1.vgs:.3f} V, gm/gds = {p1.gm_gds:.0f}, Vdsat = {p1.vdsat:.3f} V")
    say(f"   W1 = I1 / (Id/W) = {w1:.3f} um")

    # Step 2. Mirror load: same current as the pair, chosen gm/Id and L.
    p3 = table.at("pfet", c.l3_um, c.vds_3, c.gmid_3)
    w3 = i1 / p3.id_w
    a1 = 1 / (1 / p1.gm_gds + (c.gmid_3 / c.gmid_1) / p3.gm_gds)
    say(f"2. table pfet L={c.l3_um} |Vds|={c.vds_3}: Id/W = {p3.id_w*1e6:.3f} uA/um, "
        f"|Vgs| = {p3.vgs:.3f} V, gm/gds = {p3.gm_gds:.0f}")
    say(f"   W3 = {w3:.3f} um;  A1 = 1 / (1/(gm/gds)1 + (gm/Id)3/((gm/Id)1 (gm/gds)3)) "
        f"= {a1:.1f} ({20*math.log10(a1):.1f} dB)")

    # Headroom of the tail: V(tail) = Vcm - Vgs1 must stay above Vdsat5.
    v_tail = opamp.VCM_V - p1.vgs
    v_x = opamp.VDD_V - p3.vgs
    say(f"   V(tail) ~ {opamp.VCM_V} - {p1.vgs:.3f} = {v_tail:.3f} V, "
        f"V(x) ~ 1.8 - {p3.vgs:.3f} = {v_x:.3f} V, |Vds1| ~ {v_x - v_tail:.3f} V")

    # Step 3. Second stage: same gm/Id and L as the mirror, so |Vgs6| = |Vgs4|
    # and the first stage sees no systematic offset (W6/W4 = 2 I7/I5).
    gm6 = c.gm6_over_gm1 * gm1
    i7 = gm6 / c.gmid_3
    w6 = i7 / p3.id_w
    cgg6 = gm6 / (two_pi * p3.ft_hz)
    say(f"3. gm6 = {c.gm6_over_gm1:g} gm1 = {gm6*1e6:.1f} uS -> I7 = {i7*1e6:.2f} uA, "
        f"W6 = {w6:.2f} um (W6/W3 = {w6/w3:.2f} = 2 I7/I5 = {2*i7/(2*i1):.2f})")
    say(f"   Cgg6 = gm6 / (2 pi fT) = {gm6*1e6:.1f} uS / (2 pi x {p3.ft_hz/1e9:.3f} GHz) "
        f"= {cgg6*1e15:.0f} fF")

    # M7 mirrors M8: its current density is set by the bias (IB/W8 at L = 1 um).
    density = opamp.IB_A / opamp.W8_UM
    c7 = table.curve("nfet", opamp.L_BIAS_UM, c.vds_7)
    gmid_7 = float(_interp_by_density(c7, density, "gm_id"))
    gmgds_7 = float(_interp_by_density(c7, density, "gm_gds"))
    a2 = 1 / (1 / p3.gm_gds + (gmid_7 / c.gmid_3) / gmgds_7)
    say(f"   M7 at IB/W8 = {density*1e6:.3f} uA/um: gm/Id = {gmid_7:.1f}, gm/gds = {gmgds_7:.0f}; "
        f"A2 = {a2:.1f} ({20*math.log10(a2):.1f} dB)")

    # Step 4. Frequency response with the gate cap of M6 at node y (C1):
    # p2 = gm6 Cc / (2 pi (C1 C2 + Cc (C1 + C2))), z = gm6 / (2 pi Cc).
    c1, c2 = cgg6, opamp.CL_F
    p2 = gm6 * c.cc_f / (two_pi * (c1 * c2 + c.cc_f * (c1 + c2)))
    z = gm6 / (two_pi * c.cc_f)
    pm = 90 - math.degrees(math.atan(c.gbw_target_hz / p2)) - math.degrees(math.atan(c.gbw_target_hz / z))
    power = opamp.VDD_V * (opamp.IB_A + 2 * i1 + i7)
    a0_db = 20 * math.log10(a1 * a2)
    say(f"4. p2 = {p2/1e6:.1f} MHz, z = {z/1e6:.1f} MHz, PM = 90 - atan(GBW/p2) - atan(GBW/z) "
        f"= {pm:.1f} deg")
    say(f"   A0 = {a0_db:.1f} dB, P = 1.8 V x ({opamp.IB_A*1e6:g} + {2*i1*1e6:.2f} + "
        f"{i7*1e6:.2f}) uA = {power*1e6:.1f} uW")

    sizing = opamp.Sizing(w1=round(w1, 2), l1=c.l1_um, w3=round(w3, 2), l3=c.l3_um,
                          w6=round(w6, 2), l6=c.l3_um, cc=c.cc_f,
                          i5=round(2 * i1 / c.tail_mirror_factor, 9), i7=round(i7, 9))
    predicted = {"dc_gain_db": a0_db, "ugf_hz": c.gbw_target_hz, "phase_margin_deg": pm,
                 "power_w": power, "p2_hz": p2, "z_hz": z, "v_tail": v_tail, "v_x": v_x}
    return sizing, predicted


def _interp_by_density(curve, density, field):
    import numpy as np
    # Id/W increases along the branch (gm/Id decreases): interpolate on it.
    return np.interp(density, curve["id_w"], curve[field])


def meets(metrics: dict) -> dict[str, bool]:
    return {
        "dc_gain_db": metrics["dc_gain_db"] >= SPEC["dc_gain_db"],
        "ugf_hz": metrics["ugf_hz"] >= SPEC["ugf_hz"],
        "phase_margin_deg": metrics["phase_margin_deg"] >= SPEC["phase_margin_deg"],
        "power_w": metrics["power_w"] <= SPEC["power_w"],
    }


def main() -> None:
    table = gmid.GmIdTable(TABLE)
    choices = Choices()
    log = []
    for k, (label, change, reason) in enumerate(ITERATIONS, start=1):
        choices = replace(choices, **change)
        print(f"\n=== iteration {k}: {label} ({reason})")
        sizing, pred = design(choices, table)
        r = opamp.simulate(sizing)
        sim = {"dc_gain_db": r.ac.dc_gain_db, "ugf_hz": r.ac.ugf_hz,
               "phase_margin_deg": r.ac.phase_margin_deg, "power_w": r.power_w}
        ok = meets(sim)
        print(f"   simulated tt 27 C: A0 {sim['dc_gain_db']:.1f} dB, f_u {sim['ugf_hz']/1e6:.2f} MHz, "
              f"PM {sim['phase_margin_deg']:.1f} deg, P {sim['power_w']*1e6:.1f} uW, "
              f"min sat. margin {r.min_saturation_margin_v*1e3:.0f} mV -> "
              f"{'meets the spec' if all(ok.values()) else 'FAILS ' + str([k for k, v in ok.items() if not v])}")
        print(f"   nodes: {', '.join(f'{n} {v:.3f} V' for n, v in r.nodes.items())}")
        log.append({"iteration": k, "label": label, "reason": reason, **opamp.as_dict(sizing),
                    **{f"pred_{n}": v for n, v in pred.items()}, **{f"sim_{n}": v for n, v in sim.items()},
                    "min_sat_margin_v": r.min_saturation_margin_v, "meets_spec": all(ok.values())})

    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "hand_design_log.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(log[0]))
        w.writeheader()
        w.writerows(log)
    final = log[-1]
    with open(OUT / "hand_design_bode.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["freq_hz", "gain_re", "gain_im"])
        w.writerows([fr, g.real, g.imag] for fr, g in zip(r.freq_hz, r.gain))
    (OUT / "hand_design.json").write_text(json.dumps(
        {"sizing": {k: final[k] for k in opamp.as_dict(sizing)},
         "simulations_used": len(log), "meets_spec_tt": final["meets_spec"]}, indent=2))
    print(f"\n{len(log)} simulation(s) used; final design meets the spec at tt: {final['meets_spec']}")


if __name__ == "__main__":
    main()

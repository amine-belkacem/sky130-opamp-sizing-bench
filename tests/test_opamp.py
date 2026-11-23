"""The op-amp netlist, its testbench and the hand design (requirement R3).

Hand values:
- W5 = W8 x I5 / IB: with I5 = 10 uA, IB = 10 uA, W8 = 8 um -> W5 = 8 um;
  with I7 = 25 uA -> W7 = 8 x 2.5 = 20 um.
- Supply current: the gates draw nothing and the 1 GOhm feedback carries
  0.9 V / 1 GOhm = 0.9 nA, so I(VDD) = I(M8) + I(M5) + I(M7) to about 1e-5.
- Two-stage gain: A0 = gm2/(gds2+gds4) x gm6/(gds6+gds7) with the gm and gds
  of the same run; the AC sweep must agree within 0.1 dB.
- Any extra pole can only pull the unity-gain frequency below
  GBW = gm2 / (2 pi Cc), so f_u <= GBW.
"""

import json
from pathlib import Path

import pytest

from opamp_bench import opamp, pdk

ROOT = Path(__file__).resolve().parents[1]
HAND = json.loads((ROOT / "results" / "j1" / "hand_design.json").read_text())
SPEC = {"dc_gain_db": 65.0, "ugf_hz": 15e6, "phase_margin_deg": 60.0, "power_w": 250e-6}


def hand_sizing() -> opamp.Sizing:
    return opamp.Sizing(**{k: v for k, v in HAND["sizing"].items() if k not in ("w5", "w7")})


def base(**changes) -> opamp.Sizing:
    values = dict(w1=3, l1=0.5, w3=4, l3=0.75, w6=60, l6=0.75, cc=0.6e-12, i5=10e-6, i7=25e-6)
    values.update(changes)
    return opamp.Sizing(**values)


def test_tail_and_sink_widths_follow_the_currents():
    s = base()
    expected_w5, expected_w7 = 8.0, 20.0
    assert s.w5 == pytest.approx(expected_w5), f"ECHEC W5: obtenu={s.w5}, attendu={expected_w5}"
    assert s.w7 == pytest.approx(expected_w7), f"ECHEC W7: obtenu={s.w7}, attendu={expected_w7}"
    net = opamp.netlist(s)
    assert "XM5 tail nb 0 0 sky130_fd_pr__nfet_01v8 W=8 L=1" in net, "ECHEC ligne M5 absente"


@pytest.mark.parametrize("change, message", [
    ({"w1": 0.3}, "w1"), ({"l6": 0.1}, "l6"), ({"cc": 0.0}, "cc"), ({"i5": 1e-7}, "W5"),
])
def test_invalid_sizes_are_refused(change, message):
    with pytest.raises(ValueError, match=message):
        base(**change)


@pytest.fixture(scope="module")
def hand_run():
    try:
        pdk.combined_dir()
    except pdk.PdkNotFoundError as exc:
        pytest.skip(str(exc))
    s = hand_sizing()
    return s, opamp.simulate(s)


@pytest.mark.ngspice
@pytest.mark.pdk
def test_hand_design_meets_the_spec_at_tt(hand_run):
    _, r = hand_run
    got = {"dc_gain_db": r.ac.dc_gain_db, "ugf_hz": r.ac.ugf_hz,
           "phase_margin_deg": r.ac.phase_margin_deg, "power_w": r.power_w}
    for k in ("dc_gain_db", "ugf_hz", "phase_margin_deg"):
        assert got[k] >= SPEC[k], f"ECHEC {k}: obtenu={got[k]:.4g}, attendu>={SPEC[k]:.4g}"
    assert got["power_w"] <= SPEC["power_w"], (
        f"ECHEC puissance: obtenu={got['power_w']:.4g} W, attendu<={SPEC['power_w']:.4g} W")


@pytest.mark.ngspice
@pytest.mark.pdk
def test_supply_current_is_the_sum_of_the_three_branches(hand_run):
    _, r = hand_run
    expected = sum(r.devices[m]["id"] for m in ("m8", "m5", "m7"))
    supply = r.power_w / opamp.VDD_V
    assert supply == pytest.approx(expected, rel=1e-4), (
        f"ECHEC I(VDD): obtenu={supply:.6e} A, attendu={expected:.6e} A")


@pytest.mark.ngspice
@pytest.mark.pdk
def test_ac_gain_matches_the_small_signal_formula(hand_run):
    s, r = hand_run
    ss = opamp.small_signal(s, r)
    assert r.ac.dc_gain_db == pytest.approx(ss.dc_gain_db, abs=0.1), (
        f"ECHEC A0: obtenu={r.ac.dc_gain_db:.3f} dB, attendu={ss.dc_gain_db:.3f} dB")
    assert 0.8 * ss.gbw_hz <= r.ac.ugf_hz <= ss.gbw_hz, (
        f"ECHEC f_u: obtenu={r.ac.ugf_hz:.4g} Hz, attendu entre 0.8 et 1 x {ss.gbw_hz:.4g} Hz")


@pytest.mark.ngspice
@pytest.mark.pdk
def test_unity_gain_bias_and_saturation(hand_run):
    _, r = hand_run
    assert r.nodes["out"] == pytest.approx(opamp.VCM_V, abs=0.01), (
        f"ECHEC V(out): obtenu={r.nodes['out']:.4f} V, attendu={opamp.VCM_V} V +/- 10 mV")
    assert r.min_saturation_margin_v > 0.05, (
        f"ECHEC saturation: marge mini obtenue={r.min_saturation_margin_v*1e3:.0f} mV, attendu>50 mV")

"""The ngspice runner and the AC metrics on circuits with known answers.

No PDK here: ideal R, C and controlled sources only, so this runs in the
fast CI job.

RC low-pass, R = 1 kOhm, C = 159.155 nF
  fc = 1 / (2 pi R C) = 1 / (2 pi * 1e3 * 159.155e-9) = 1000.0 Hz
  at f = fc: |H| = 1/sqrt(2) = 0.707107, phase = -45 deg

Ideal two-stage amplifier made of transconductors:
  stage 1: gm1 = 1 mS into R1 = 10 kOhm  -> gain 10,  C1 sets p1 = 1 kHz
           C1 = 1 / (2 pi * 10e3 * 1e3) = 15.9155 nF
  stage 2: gm2 = 10 mS into R2 = 10 kOhm -> gain 100, C2 sets p2 = 10 MHz
           C2 = 1 / (2 pi * 10e3 * 10e6) = 1.59155 pF
  A0 = 1000 (60 dB), and from tests/test_measure.py:
  f_u = 995.085 kHz, PM = 84.375 deg
"""

import numpy as np
import pytest

from opamp_bench import ngspice
from opamp_bench.measure import ac_metrics

pytestmark = pytest.mark.ngspice

AC_SWEEP = "ac dec 50 1 1e9"

RC = """* RC low-pass
V1 in 0 dc 0 ac 1
R1 in out 1k
C1 out 0 159.15494309189535n
.end
"""

TWO_STAGE = """* ideal two-stage amplifier
Vin in 0 dc 0 ac 1
G1 0 n1 in 0 1m
R1 n1 0 10k
C1 n1 0 15.915494309189534n
G2 0 out n1 0 10m
R2 out 0 10k
C2 out 0 1.5915494309189534p
.end
"""


def check(name, got, expected, rel=None, abs_=None):
    ok = got == pytest.approx(expected, rel=rel, abs=abs_)
    assert ok, f"ECHEC {name}: obtenu={got!r}, attendu={expected!r}"


def test_version_is_recent_enough():
    v = ngspice.version()
    assert v >= ngspice.MIN_VERSION, f"ECHEC version: obtenu={v}, attendu>={ngspice.MIN_VERSION}"


def test_rc_low_pass_at_its_corner_frequency():
    data = ngspice.run(RC, AC_SWEEP, ["v(out)"], complex_vectors=True)
    freq, h = data["scale"], data["v(out)"]
    k = int(np.argmin(np.abs(freq - 1000.0)))
    check("frequence du point", freq[k], 1000.0, rel=1e-9)
    check("|H(fc)|", abs(h[k]), 1 / np.sqrt(2), rel=1e-6)
    check("phase(fc)", np.degrees(np.angle(h[k])), -45.0, abs_=1e-4)


def test_two_stage_metrics_match_hand_values():
    data = ngspice.run(TWO_STAGE, AC_SWEEP, ["v(out)"], complex_vectors=True)
    m = ac_metrics(data["scale"], data["v(out)"])
    check("gain DC", m.dc_gain_db, 60.0, abs_=1e-3)
    check("f_u", m.ugf_hz, 995_085.0, rel=1e-3)
    check("marge de phase", m.phase_margin_deg, 84.375, abs_=0.05)


def test_netlist_error_is_raised():
    broken = RC.replace("R1 in out 1k", "R1 in out")  # resistor without a value
    with pytest.raises(ngspice.SimulationError):
        ngspice.run(broken, AC_SWEEP, ["v(out)"], complex_vectors=True)


def test_unknown_vector_is_raised():
    with pytest.raises(ngspice.SimulationError):
        ngspice.run(RC, AC_SWEEP, ["v(nowhere)"], complex_vectors=True)


def test_deck_must_end_with_end_card():
    with pytest.raises(ValueError, match=".end"):
        ngspice.build_deck("* no end\nR1 a 0 1k\n", "op", ["v(a)"])


def test_seed_must_be_positive():
    with pytest.raises(ValueError, match="positive"):
        ngspice.run(RC, "op", ["v(out)"], seed=0)

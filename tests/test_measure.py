"""AC metric extraction on analytic transfer functions (no SPICE).

Expected values, computed by hand:

One pole, A(f) = A0 / (1 + j f/p1), A0 = 1000, p1 = 1 kHz
  |A| = 1  <=>  1 + (f/p1)^2 = A0^2  <=>  f = p1 * sqrt(A0^2 - 1)
  f_u = 1000 * sqrt(999 999) = 999 999.5 Hz
  PM  = 180 - atan(f_u/p1) = 180 - (90 - atan(1/999.9995))
      = 90 + 0.057296 = 90.0573 deg

Two poles, p1 = 1 kHz, p2 = 10 MHz (r = p2/p1 = 1e4), x = f/p1, u = x^2
  A0^2 = (1 + u)(1 + u/r^2)  =>  u^2/r^2 + u (1 + 1/r^2) + 1 - A0^2 = 0
  u = 9.90194e11, x = 995 085  =>  f_u = 995.085 kHz
  PM = 180 - atan(995.085) - atan(0.0995085)
     = 180 - 89.9424 - 5.6827 = 84.375 deg
"""

import numpy as np
import pytest

from opamp_bench.measure import (
    MeasurementError,
    ac_metrics,
    dc_gain_db,
    unity_gain_frequency,
)

A0 = 1000.0
P1 = 1e3
P2 = 10e6

# Same grid as the simulations: 50 points per decade from 1 Hz to 1 GHz.
FREQ = np.logspace(0, 9, 9 * 50 + 1)


def one_pole(f):
    return A0 / (1 + 1j * f / P1)


def two_pole(f):
    return A0 / ((1 + 1j * f / P1) * (1 + 1j * f / P2))


def check(name, got, expected, rel=None, abs_=None):
    ok = got == pytest.approx(expected, rel=rel, abs=abs_)
    assert ok, f"ECHEC {name}: obtenu={got!r}, attendu={expected!r}"


def test_dc_gain_is_60_db():
    # 20 log10(1000) = 60 dB; at 1 Hz the pole at 1 kHz costs 4e-6 dB.
    check("gain DC", dc_gain_db(FREQ, one_pole(FREQ)), 60.0, abs_=1e-4)


def test_one_pole_unity_gain_and_margin():
    m = ac_metrics(FREQ, one_pole(FREQ))
    check("f_u un pole", m.ugf_hz, 999_999.5, rel=1e-4)
    check("PM un pole", m.phase_margin_deg, 90.0573, abs_=0.01)


def test_two_pole_unity_gain_and_margin():
    m = ac_metrics(FREQ, two_pole(FREQ))
    check("f_u deux poles", m.ugf_hz, 995_085.0, rel=1e-3)
    check("PM deux poles", m.phase_margin_deg, 84.375, abs_=0.05)


def test_margin_does_not_depend_on_input_polarity():
    # Measuring from the inverting input multiplies A by -1 (phase 180 deg).
    m = ac_metrics(FREQ, -two_pole(FREQ))
    check("PM entree inverseuse", m.phase_margin_deg, 84.375, abs_=0.05)


def test_coarse_sweep_stays_close():
    # 10 points per decade: the log-linear interpolation of |A| must stay
    # within 1 % on the unity-gain frequency.
    coarse = np.logspace(0, 9, 9 * 10 + 1)
    check("f_u grille grossiere", unity_gain_frequency(coarse, two_pole(coarse)),
          995_085.0, rel=1e-2)


def test_gain_that_never_reaches_0_db_is_reported():
    with pytest.raises(MeasurementError, match="never reaches 0 dB"):
        unity_gain_frequency(FREQ[:200], two_pole(FREQ[:200]))  # stops at 10 kHz


def test_gain_below_0_db_at_start_is_reported():
    with pytest.raises(MeasurementError, match="already below 0 dB"):
        unity_gain_frequency(FREQ, 0.5 * np.ones_like(FREQ, dtype=complex))


def test_unsorted_frequencies_are_rejected():
    with pytest.raises(MeasurementError, match="strictly increasing"):
        dc_gain_db(FREQ[::-1], one_pole(FREQ[::-1]))


def test_nan_in_gain_is_rejected():
    gain = one_pole(FREQ)
    gain[10] = np.nan
    with pytest.raises(MeasurementError, match="NaN"):
        ac_metrics(FREQ, gain)

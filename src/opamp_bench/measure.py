"""Open-loop metrics from an AC sweep: DC gain, unity-gain frequency, phase margin.

The functions take the frequency vector and the complex open-loop gain
A(jf) = v(out) / v(in), so they can be tested on analytic transfer
functions before any SPICE is involved.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


class MeasurementError(ValueError):
    """The sweep does not contain what the metric needs."""


@dataclass(frozen=True)
class AcMetrics:
    dc_gain_db: float
    ugf_hz: float  # unity-gain frequency (GBW for a one-dominant-pole amp)
    phase_margin_deg: float


def _check(freq: np.ndarray, gain: np.ndarray) -> None:
    if freq.ndim != 1 or freq.shape != gain.shape:
        raise MeasurementError("frequency and gain must be 1-D arrays of the same length")
    if len(freq) < 2:
        raise MeasurementError("need at least two frequency points")
    if np.any(np.diff(freq) <= 0) or freq[0] <= 0:
        raise MeasurementError("frequencies must be positive and strictly increasing")
    if not np.all(np.isfinite(gain)):
        raise MeasurementError("gain contains NaN or infinite values")


def dc_gain_db(freq: np.ndarray, gain: np.ndarray) -> float:
    """Gain at the lowest swept frequency, in dB.

    The sweep must start well below the dominant pole (1 Hz in this
    project, for poles around 1 kHz), otherwise this underestimates A0.
    """
    _check(freq, gain)
    return 20.0 * math.log10(abs(gain[0]))


def unity_gain_frequency(freq: np.ndarray, gain: np.ndarray) -> float:
    """First frequency where |A| falls through 1 (0 dB).

    Between two sweep points I interpolate linearly in (log f, dB), which
    is exact for a -20 dB/decade slope and close enough elsewhere with a
    fine sweep (tests/test_measure.py bounds the error).
    """
    _check(freq, gain)
    mag_db = 20.0 * np.log10(np.abs(gain))
    if mag_db[0] <= 0.0:
        raise MeasurementError(f"gain is already below 0 dB at {freq[0]:g} Hz")
    below = np.nonzero(mag_db <= 0.0)[0]
    if below.size == 0:
        raise MeasurementError(f"gain never reaches 0 dB below {freq[-1]:g} Hz")
    k = below[0]
    lf0, lf1 = math.log10(freq[k - 1]), math.log10(freq[k])
    m0, m1 = mag_db[k - 1], mag_db[k]
    return 10.0 ** (lf0 + (0.0 - m0) * (lf1 - lf0) / (m1 - m0))


def phase_margin_deg(freq: np.ndarray, gain: np.ndarray) -> float:
    """180 degrees plus the phase of A at the unity-gain frequency.

    The phase is unwrapped, then shifted by the multiple of 180 degrees
    nearest to its value at the lowest frequency, so the result does not
    depend on whether the amplifier was measured from its inverting or
    non-inverting input.

    I first subtracted the phase at the lowest frequency itself. That is
    wrong: at 1 Hz a 1 kHz pole has already turned the phase by -0.057
    degrees, and the margin came out 0.057 degrees too high
    (tests/test_measure.py caught it).
    """
    ugf = unity_gain_frequency(freq, gain)
    phase = np.degrees(np.unwrap(np.angle(gain)))
    phase -= 180.0 * round(phase[0] / 180.0)
    phase_at_ugf = float(np.interp(math.log10(ugf), np.log10(freq), phase))
    return 180.0 + phase_at_ugf


def ac_metrics(freq: np.ndarray, gain: np.ndarray) -> AcMetrics:
    freq = np.asarray(freq, dtype=float)
    gain = np.asarray(gain, dtype=complex)
    return AcMetrics(
        dc_gain_db=dc_gain_db(freq, gain),
        ugf_hz=unity_gain_frequency(freq, gain),
        phase_margin_deg=phase_margin_deg(freq, gain),
    )

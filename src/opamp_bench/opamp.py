"""Two-stage Miller op-amp on sky130 and its open-loop testbench.

Topology (classic, no nulling resistor):

            VDD ---+-----------+-------------+
                   |           |             |
                  M3 (diode)  M4            M6 (PMOS common source)
                   |           |             |
                   x --------- y ---- Cc --- out --- CL
                   |           |             |
          inn --- M1          M2 --- inp    M7 (sink, mirrors M8)
                   |           |             |
                   +-- tail ---+             |
                        |                    |
                       M5 (tail, mirrors M8) |
                        |                    |
            GND --------+--------------------+

  M1/M2 NMOS input pair, M3/M4 PMOS mirror load, M5 NMOS tail,
  M6 PMOS second stage, M7 NMOS current sink, M8 NMOS diode fed by IB.

NMOS input, because the sky130 PMOS threshold is about 1 V: a PMOS pair at
a 0.9 V common mode would need its source above the 1.8 V rail.

The design variables (`Sizing`) are the 9 numbers a designer actually
chooses: W and L of the pair, the mirror and M6, the Miller capacitor and
the two branch currents. The bias network is fixed (IB = 10 uA into M8,
W8 = 8 um, L = 1 um for M5, M7, M8) and the tail and sink widths follow
from the currents: W5 = W8 * I5 / IB and W7 = W8 * I7 / IB.

The testbench measures the open loop with a DC feedback path: 1 GOhm from
the output to the inverting input, and 1 F from that input to ground. At DC
the amplifier is a unity-gain buffer, so it biases itself at the common
mode whatever its offset. Above a few nHz the 1 F capacitor grounds the
inverting input and the AC sweep sees the open-loop gain.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

from . import ngspice, pdk
from .measure import AcMetrics, ac_metrics

# Fixed bias network.
IB_A = 10e-6
W8_UM = 8.0
L_BIAS_UM = 1.0

# Testbench.
VDD_V = 1.8
VCM_V = 0.9
CL_F = 2e-12
AC_SWEEP = "ac dec 50 1 1e9"

# Smallest width and length the 1.8 V devices accept (sky130 design rules).
W_MIN_UM = 0.42
L_MIN_UM = 0.15

NFET = "sky130_fd_pr__nfet_01v8"
PFET = "sky130_fd_pr__pfet_01v8"
TRANSISTORS = {  # name -> model
    "m1": NFET, "m2": NFET, "m3": PFET, "m4": PFET,
    "m5": NFET, "m6": PFET, "m7": NFET, "m8": NFET,
}
_OP_PARAMS = ("id", "gm", "gds", "vds", "vdsat")


@dataclass(frozen=True)
class Sizing:
    """The 9 design variables. Lengths and widths in um."""
    w1: float  # input pair M1, M2
    l1: float
    w3: float  # mirror load M3, M4
    l3: float
    w6: float  # second stage M6
    l6: float
    cc: float  # Miller capacitor (F)
    i5: float  # tail current (A), set by the M5/M8 width ratio
    i7: float  # second-stage current (A), set by the M7/M8 width ratio

    def __post_init__(self) -> None:
        for name in ("w1", "w3", "w6"):
            if not getattr(self, name) >= W_MIN_UM:
                raise ValueError(f"{name} = {getattr(self, name)} um is below {W_MIN_UM} um")
        for name in ("l1", "l3", "l6"):
            if not getattr(self, name) >= L_MIN_UM:
                raise ValueError(f"{name} = {getattr(self, name)} um is below {L_MIN_UM} um")
        for name in ("cc", "i5", "i7"):
            if not getattr(self, name) > 0:
                raise ValueError(f"{name} must be positive")
        for name, w in (("W5", self.w5), ("W7", self.w7)):
            if w < W_MIN_UM:
                raise ValueError(f"{name} = {w:.3f} um is below {W_MIN_UM} um (current too small)")

    @property
    def w5(self) -> float:
        return W8_UM * self.i5 / IB_A

    @property
    def w7(self) -> float:
        return W8_UM * self.i7 / IB_A


@dataclass(frozen=True)
class Conditions:
    """Where the circuit is simulated: process section, temperature, supply."""
    section: str = "tt"
    temp_c: float = 27.0
    vdd: float = VDD_V


@dataclass(frozen=True)
class Result:
    ac: AcMetrics
    power_w: float
    nodes: dict[str, float]
    devices: dict[str, dict[str, float]]  # per transistor: id, gm, gds, vds, vdsat (abs values)
    freq_hz: tuple[float, ...] = ()  # the AC sweep itself, kept for plots
    gain: tuple[complex, ...] = ()

    @property
    def min_saturation_margin_v(self) -> float:
        """Smallest |Vds| - Vdsat over the 8 transistors (negative = in triode)."""
        return min(d["vds"] - d["vdsat"] for d in self.devices.values())


def netlist(s: Sizing, cond: Conditions = Conditions()) -> str:
    def fet(name, d, g, src, b, model, w, l):
        return f"X{name.upper()} {d} {g} {src} {b} {model} W={w:.6g} L={l:.6g} nf=1"

    lines = [
        f"* two-stage Miller op-amp, {cond.section}, {cond.temp_c} C, VDD = {cond.vdd} V",
        f'.lib "{ngspice.MODEL_LIB_NAME}" {cond.section}',
        f".temp {cond.temp_c}",
        f"VDD vdd 0 {cond.vdd}",
        f"IB vdd nb {IB_A}",
        fet("m8", "nb", "nb", "0", "0", NFET, W8_UM, L_BIAS_UM),
        fet("m5", "tail", "nb", "0", "0", NFET, s.w5, L_BIAS_UM),
        fet("m1", "x", "inn", "tail", "0", NFET, s.w1, s.l1),
        fet("m2", "y", "inp", "tail", "0", NFET, s.w1, s.l1),
        fet("m3", "x", "x", "vdd", "vdd", PFET, s.w3, s.l3),
        fet("m4", "y", "x", "vdd", "vdd", PFET, s.w3, s.l3),
        fet("m6", "out", "y", "vdd", "vdd", PFET, s.w6, s.l6),
        fet("m7", "out", "nb", "0", "0", NFET, s.w7, L_BIAS_UM),
        f"CC y out {s.cc:.6g}",
        f"CL out 0 {CL_F}",
        f"VIN inp 0 dc {VCM_V * cond.vdd / VDD_V:.6g} ac 1",
        "RFB out inn 1G",
        "CFB inn 0 1",
        ".end",
    ]
    return "\n".join(lines) + "\n"


def _op_vectors() -> list[str]:
    vecs = ["i(vdd)", "v(out)", "v(x)", "v(y)", "v(tail)", "v(nb)"]
    for name, model in TRANSISTORS.items():
        vecs += [f"@m.x{name}.m{model}[{p}]" for p in _OP_PARAMS]
    return vecs


def simulate(s: Sizing, cond: Conditions = Conditions(), seed: int | None = None) -> Result:
    """One ngspice run: operating point, then the open-loop AC sweep."""
    op_vecs = _op_vectors()
    op, ac = ngspice.run_steps(
        netlist(s, cond),
        [ngspice.Step("op", tuple(op_vecs)),
         ngspice.Step(AC_SWEEP, ("v(out)",), complex_vectors=True)],
        model_lib=pdk.model_library(cond.section),
        seed=seed,
    )
    devices = {
        name: {p: abs(float(op[f"@m.x{name}.m{model}[{p}]"][0])) for p in _OP_PARAMS}
        for name, model in TRANSISTORS.items()
    }
    nodes = {n: float(op[f"v({n})"][0]) for n in ("out", "x", "y", "tail", "nb")}
    # VDD supplies current, so the current into its + node is negative.
    power = cond.vdd * -float(op["i(vdd)"][0])
    return Result(ac=ac_metrics(ac["scale"], ac["v(out)"]), power_w=power,
                  nodes=nodes, devices=devices,
                  freq_hz=tuple(float(f) for f in ac["scale"]),
                  gain=tuple(complex(g) for g in ac["v(out)"]))


@dataclass(frozen=True)
class SmallSignal:
    """First-order predictions from the operating point of the same run."""
    dc_gain_db: float
    gbw_hz: float
    p2_hz: float  # non-dominant pole, gm6 / (2 pi CL) with Cc acting as a short
    z_hz: float  # right-half-plane zero, gm6 / (2 pi Cc)


def small_signal(s: Sizing, r: Result) -> SmallSignal:
    """Textbook two-stage formulas, evaluated with the simulated gm and gds.

    A0  = gm2 / (gds2 + gds4) * gm6 / (gds6 + gds7)
    GBW = gm2 / (2 pi Cc)
    p2  = gm6 / (2 pi CL)   (Cc much larger than the parasitics at y)
    z   = gm6 / (2 pi Cc)
    """
    d = r.devices
    a1 = d["m2"]["gm"] / (d["m2"]["gds"] + d["m4"]["gds"])
    a2 = d["m6"]["gm"] / (d["m6"]["gds"] + d["m7"]["gds"])
    return SmallSignal(
        dc_gain_db=20 * math.log10(a1 * a2),
        gbw_hz=d["m2"]["gm"] / (2 * math.pi * s.cc),
        p2_hz=d["m6"]["gm"] / (2 * math.pi * CL_F),
        z_hz=d["m6"]["gm"] / (2 * math.pi * s.cc),
    )


def as_dict(s: Sizing) -> dict[str, float]:
    return asdict(s) | {"w5": s.w5, "w7": s.w7}


def predicted_phase_margin_deg(ss: SmallSignal) -> float:
    """PM = 90 - atan(GBW/p2) - atan(GBW/z), for the textbook comparison."""
    return 90.0 - math.degrees(math.atan(ss.gbw_hz / ss.p2_hz)) \
        - math.degrees(math.atan(ss.gbw_hz / ss.z_hz))


"""Small decks on single transistors, used to check the model library.

They are not part of the op-amp: they answer "does the library I load
behave like the PDK?" before any optimiser trusts it.
"""

from __future__ import annotations

from pathlib import Path

from . import ngspice

VDD = 1.8  # V, nominal supply of the 1.8 V devices
BIAS = 0.9  # V, |Vgs| = |Vds| = VDD / 2 for the check
FULL_LIBRARY_TIMEOUT_S = 300


def lib_line(section: str, library: Path | None = None) -> str:
    """`.lib` line for a deck: the reduced library copied as models.lib by
    the runner, or an absolute path to the PDK's own library."""
    if library is None:
        return f'.lib "{ngspice.MODEL_LIB_NAME}" {section}'
    path = Path(library).as_posix()
    if " " in path:
        raise ValueError(f"ngspice cannot include a path with spaces: {path}")
    return f'.lib "{path}" {section}'


def pair_netlist(section: str, library: Path | None = None, w_um: float = 1.0,
                 l_um: float = 0.15, copies: int = 1) -> str:
    """NMOS and PMOS biased at |Vgs| = |Vds| = 0.9 V, `copies` of each.

    Identical copies only differ when the mismatch switch is on, which is
    how the mismatch section is tested.
    """
    if copies < 1:
        raise ValueError("copies must be at least 1")
    lines = [f"* nfet/pfet 01v8 check, section {section}", lib_line(section, library)]
    for k in range(copies):
        lines += [
            f"XN{k} dn{k} g 0 0 sky130_fd_pr__nfet_01v8 W={w_um} L={l_um} nf=1",
            f"XP{k} dp{k} gp vdd vdd sky130_fd_pr__pfet_01v8 W={w_um} L={l_um} nf=1",
            f"Vdn{k} dn{k} 0 {BIAS}",
            f"Vdp{k} dp{k} 0 {VDD - BIAS}",
        ]
    lines += [f"VDD vdd 0 {VDD}", f"Vg g 0 {BIAS}", f"Vgp gp 0 {VDD - BIAS}", ".end"]
    return "\n".join(lines) + "\n"


def pair_currents(section: str, library: Path | None = None, seed: int | None = None,
                  copies: int = 1, **sizes: float) -> dict[str, list[float]]:
    """Drain currents in amperes, positive into the drain for the NMOS and
    out of it for the PMOS."""
    netlist = pair_netlist(section, library, copies=copies, **sizes)
    vectors = [f"i(vdn{k})" for k in range(copies)] + [f"i(vdp{k})" for k in range(copies)]
    model_lib = None
    timeout_s = ngspice.DEFAULT_TIMEOUT_S
    if library is None:
        from . import pdk
        model_lib = pdk.model_library(section)
    else:
        # The full PDK library takes about 10 s to parse on an idle PC. In
        # one full test run on a busy machine everything ran 5x slower and two
        # reference runs failed with a SimulationError, most likely the 60 s
        # limit (the message was cut). Reference runs get more time.
        timeout_s = FULL_LIBRARY_TIMEOUT_S
    data = ngspice.run(netlist, "op", vectors, model_lib=model_lib, seed=seed,
                       timeout_s=timeout_s)
    # A source current is positive flowing into its + node, so the NMOS
    # drain current shows up negative in Vdn.
    return {
        "nfet": [-float(data[f"i(vdn{k})"][0]) for k in range(copies)],
        "pfet": [float(data[f"i(vdp{k})"][0]) for k in range(copies)],
    }

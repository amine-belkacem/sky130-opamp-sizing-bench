"""SkyWater 130 nm PDK location and the reduced model library.

The full ngspice library of the PDK (combined/sky130.lib.spice) defines every
device of the process: 5 V and 20 V transistors, SONOS cells, RF parts,
diodes, resistors... Loading it costs about 10 s per ngspice process on my
PC, for a circuit that only uses the two 1.8 V transistors. With 120 000
simulations planned, that alone would be two weeks of loading.

So I build a single flat file that keeps only what nfet_01v8 and pfet_01v8
need, section by section (corners, mismatch, process Monte Carlo), in the
same order as the PDK. tests/test_pdk_models.py checks that it gives the
same currents as the full library at every corner.
"""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass
from pathlib import Path

# open_pdks commit of the sky130 build fetched with ciel (tools/fetch_pdk.py).
# Every number in this repository was produced with this exact version.
PDK_VERSION = "e7a6777d157a9d94c7ac757457b9e4309e9e9000"

DEVICES = ("sky130_fd_pr__nfet_01v8", "sky130_fd_pr__pfet_01v8")

# Process corners: typical, slow/fast for NMOS then PMOS.
CORNERS = ("tt", "ss", "ff", "sf", "fs")

# Sections of the reduced library that add random variation.
#   tt_mm : typical corner + local mismatch (one draw per transistor)
#   mc    : global process variation (one draw per die, shared by all devices)
#   mc_mm : both at once. The PDK has no such section, but the two switches
#           are independent parameters, so setting both is legitimate.
STATISTICAL_SECTIONS = ("tt_mm", "mc", "mc_mm")

_INCLUDE = re.compile(r'^\s*\.include\s+"?([^"\s]+)"?\s*$', re.IGNORECASE)


class PdkNotFoundError(FileNotFoundError):
    """The PDK is not where the code expects it."""


def pdk_root() -> Path:
    """Folder that holds ciel's store (SKY130_PDK_ROOT, else ~/pdks)."""
    return Path(os.environ.get("SKY130_PDK_ROOT", Path.home() / "pdks"))


def combined_dir(root: Path | None = None) -> Path:
    """libs.tech/combined of the pinned sky130A version."""
    root = root or pdk_root()
    path = (
        root / "ciel" / "sky130" / "versions" / PDK_VERSION
        / "sky130A" / "libs.tech" / "combined"
    )
    if not (path / "sky130.lib.spice").is_file():
        raise PdkNotFoundError(
            f"sky130A {PDK_VERSION[:7]} not found under {root} "
            "(run tools/fetch_pdk.py or set SKY130_PDK_ROOT)"
        )
    return path


def full_library(root: Path | None = None) -> Path:
    """The PDK's own combined library, used as the reference in tests."""
    return combined_dir(root) / "sky130.lib.spice"


def _flatten(path: Path, out: list[str]) -> None:
    """Append `path` to `out`, inlining parameter includes.

    Includes of device model files (.pm3.spice, .model.spice) are dropped:
    in parameters/montecarlo.spice they pull in SONOS, RF and resistor
    models that the op-amp never instantiates.
    """
    out.append(f"* ---- from {path.parent.name}/{path.name}")
    for line in path.read_text().splitlines():
        match = _INCLUDE.match(line)
        if not match:
            out.append(line)
            continue
        target = match.group(1)
        if target.endswith((".pm3.spice", ".model.spice")):
            out.append(f"* (reduced library) skipped: {line.strip()}")
            continue
        _flatten((path.parent / target).resolve(), out)


@dataclass(frozen=True)
class _Section:
    name: str
    fet_parameters: str  # corner of continuous/parameters_fet_<corner>.spice
    mismatch: int  # MC_MM_SWITCH
    process: int  # MC_PR_SWITCH


def _sections() -> list[_Section]:
    sections = [_Section(c, c, 0, 0) for c in CORNERS]
    sections += [
        _Section("tt_mm", "tt", 1, 0),
        _Section("mc", "tt", 0, 1),
        _Section("mc_mm", "tt", 1, 1),
    ]
    return sections


def _section_text(combined: Path, section: _Section) -> list[str]:
    cont = combined / "continuous"
    lines = [
        f".lib {section.name}",
        f".param MC_MM_SWITCH={section.mismatch}",
        f".param MC_PR_SWITCH={section.process}",
        ".param corner_factor=1",
        ".param process_mc_factor=1",
        ".param mismatch_factor=1",
    ]
    # Same order as the PDK's own sections: parameters, global models,
    # devices, then (Monte Carlo only) the critical and montecarlo files.
    for name in (
        f"parameters_fet_{section.fet_parameters}.spice",
        "parameters_res_nom.spice",
        "parameters_cap_nom.spice",
        "models_global.spice",
    ):
        _flatten(cont / name, lines)
    for device in DEVICES:
        _flatten(cont / "models_fet" / f"{device}.spice", lines)
    if section.process:
        _flatten(combined / "parameters" / "critical.spice", lines)
        _flatten(combined / "parameters" / "montecarlo.spice", lines)
    lines.append(f".endl {section.name}")
    return lines


SECTIONS = CORNERS + STATISTICAL_SECTIONS


def build_model_library(out_path: Path, section: str, root: Path | None = None) -> Path:
    """Write the reduced library of one section to `out_path` and return it.

    One file per section: a deck only reads the section it uses, so it
    does not have to parse the other seven (about 650 kB each).
    """
    by_name = {s.name: s for s in _sections()}
    if section not in by_name:
        raise ValueError(f"unknown section {section!r}, expected one of {SECTIONS}")
    combined = combined_dir(root)
    lines = [
        "* Reduced SkyWater sky130 library: nfet_01v8 and pfet_01v8 only.",
        f"* Section {section}, generated by opamp_bench.pdk from open_pdks {PDK_VERSION}.",
        "* The model files are (c) The SkyWater PDK Authors, Apache-2.0.",
        "* Do not edit: rebuild with opamp_bench.pdk.build_model_library().",
        "",
        *_section_text(combined, by_name[section]),
        "",
    ]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines))
    return out_path


def _cache_dir() -> Path:
    return Path(__file__).resolve().parents[2] / ".cache" / "models"


def model_library(section: str = "tt", root: Path | None = None) -> Path:
    """Path of the reduced library for `section`, built on first use.

    The file name carries a hash of this module, so editing the reduction
    rules can never leave a stale library in the cache.
    """
    digest = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:10]
    path = _cache_dir() / f"sky130_1v8_{PDK_VERSION[:7]}_{digest}_{section}.lib"
    if not path.is_file():
        build_model_library(path, section, root)
    return path

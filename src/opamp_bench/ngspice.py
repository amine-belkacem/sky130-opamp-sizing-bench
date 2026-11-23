"""Run ngspice in batch mode and return vectors as numpy arrays.

Each call runs one ngspice process in its own temporary folder. That costs
a process start per simulation, but a crash or a hung analysis can never
take the optimiser down with it, and runs can go in parallel without
sharing any state. The design comes from the runner I wrote for my current
profiler project (autorange-current-profiler), adapted for the PDK.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

# Model libraries are copied next to the deck under this name, so netlists
# say `.lib "models.lib" tt` whatever the path of the repository is
# (ngspice does not accept spaces in include paths, and mine has some).
MODEL_LIB_NAME = "models.lib"

# Windows exception codes start at 0xC0000000. The ngspice process itself
# died (heap corruption 0xC0000374 seen in my previous project): run the
# same deck once more. Errors reported by ngspice stay fatal.
WINDOWS_EXCEPTION_CODE = 0xC0000000
CRASH_RETRIES = 1

# A run longer than this is a hung simulation, not a slow one.
DEFAULT_TIMEOUT_S = 60

# Results in this repository were produced with ngspice 47.
MIN_VERSION = 47

_ERROR_PATTERN = re.compile(r"^\s*(error|fatal)\b", re.IGNORECASE | re.MULTILINE)
# ngspice only warns when it drops a malformed element line, then simulates
# without that part. A typo would silently remove a transistor.
_IGNORED_LINE_PATTERN = re.compile(r"not a valid .* line, ignored", re.IGNORECASE)
# An analysis that gives up half way still writes the rows it reached.
_ABORTED_PATTERN = re.compile(r"simulation\(s\) aborted|timestep too small", re.IGNORECASE)
# The op point did not converge: the data would be garbage.
_NO_CONVERGENCE = re.compile(r"no convergence|gmin stepping failed.*source stepping failed",
                             re.IGNORECASE | re.DOTALL)

# Read before the netlist. Same settings as the PDK's spinit, except threads:
# I parallelise over processes, so each ngspice gets one thread.
_SPICEINIT = """\
set ngbehavior=hsa
set skywaterpdk
set ng_nomodcheck
set num_threads=1
option noinit
option klu
"""


class SimulationError(RuntimeError):
    """ngspice failed, printed an error or did not write the expected data."""


def find_ngspice() -> Path:
    """Locate the console ngspice executable.

    Order: the NGSPICE environment variable, the PATH, then the folder where
    I unpack the Windows archive (~/ngspice/Spice64/bin).
    """
    from_env = os.environ.get("NGSPICE")
    if from_env:
        path = Path(from_env)
        if path.is_file():
            return path
        raise FileNotFoundError(f"NGSPICE points to {path}, which does not exist")

    # On Windows the console build is ngspice_con.exe; ngspice.exe opens a GUI.
    for name in ("ngspice_con", "ngspice"):
        found = shutil.which(name)
        if found:
            return Path(found)

    default_windows = Path.home() / "ngspice" / "Spice64" / "bin" / "ngspice_con.exe"
    if default_windows.is_file():
        return default_windows

    raise FileNotFoundError("ngspice not found: install it, add it to PATH or set NGSPICE")


def version() -> int:
    """Major version of the ngspice found by `find_ngspice` (e.g. 47)."""
    proc = subprocess.run(
        [str(find_ngspice()), "--version"], capture_output=True, text=True, timeout=30
    )
    match = re.search(r"ngspice-(\d+)", proc.stdout + proc.stderr)
    if not match:
        raise SimulationError(f"cannot read the ngspice version from:\n{proc.stdout}")
    return int(match.group(1))


@dataclass(frozen=True)
class Step:
    """One analysis and the vectors to dump after it.

    `commands` are ngspice control lines (e.g. "op" or "ac dec 50 1 1e9").
    After them, `vectors` are written to their own file, so an operating
    point and an AC sweep can come out of the same ngspice process.
    """
    commands: str
    vectors: tuple[str, ...]
    complex_vectors: bool = False


def _data_file(k: int) -> str:
    return f"vectors{k}.txt"


def build_deck_steps(netlist: str, steps: list[Step]) -> str:
    """Insert a .control block that runs each step and dumps its vectors."""
    lines = netlist.rstrip().splitlines()
    if not lines or lines[-1].strip().lower() != ".end":
        raise ValueError("the netlist must end with a .end line")
    if not steps:
        raise ValueError("give at least one analysis step")
    control = [
        ".control",
        "set wr_singlescale",  # one scale column instead of one per vector
        "set wr_vecnames",  # header line with the vector names
        "set numdgt=12",  # enough digits to compare against hand values
    ]
    for k, step in enumerate(steps):
        if not step.vectors:
            raise ValueError("ask for at least one vector")
        control += [*step.commands.strip().splitlines(),
                    f"wrdata {_data_file(k)} {' '.join(step.vectors)}"]
    control += ["quit", ".endc"]
    return "\n".join(lines[:-1] + control + [".end", ""])


def build_deck(netlist: str, commands: str, vectors: list[str]) -> str:
    """Single-analysis version of `build_deck_steps`."""
    return build_deck_steps(netlist, [Step(commands, tuple(vectors))])


def parse_wrdata(text: str, complex_vectors: bool = False) -> dict[str, np.ndarray]:
    """Parse a wrdata file written with wr_singlescale and wr_vecnames.

    For an AC analysis wrdata writes two columns per vector (real, imaginary);
    `complex_vectors=True` folds them back into one complex array.
    """
    lines = text.strip().splitlines()
    if len(lines) < 2:
        raise SimulationError("wrdata file holds no data rows")

    names = [n.lower() for n in lines[0].split()]
    rows = np.array([[float(x) for x in line.split()] for line in lines[1:]])
    if rows.ndim != 2:
        raise SimulationError("wrdata rows have different lengths")

    if not complex_vectors:
        if rows.shape[1] != len(names):
            raise SimulationError(f"{len(names)} names but {rows.shape[1]} columns")
        data = {name: rows[:, i] for i, name in enumerate(names)}
        data["scale"] = rows[:, 0]
        return data

    # wrdata writes the scale once, then the real and imaginary parts of
    # each vector under the same name twice: "frequency v(out) v(out)".
    if (len(names) - 1) % 2 or rows.shape[1] != len(names):
        raise SimulationError(f"unexpected complex layout: {names}")
    data = {"scale": rows[:, 0]}
    for k in range(1, len(names), 2):
        if names[k] != names[k + 1]:
            raise SimulationError(f"real/imaginary columns do not match: {names}")
        data[names[k]] = rows[:, k] + 1j * rows[:, k + 1]
    return data


def run(
    netlist: str,
    commands: str,
    vectors: list[str],
    model_lib: Path | None = None,
    seed: int | None = None,
    complex_vectors: bool = False,
    timeout_s: float = DEFAULT_TIMEOUT_S,
) -> dict[str, np.ndarray]:
    """Run `commands` on `netlist` and return the requested vectors.

    The result maps each lowercase vector name, plus "scale", to an array.
    See `run_steps` for the arguments.
    """
    step = Step(commands, tuple(vectors), complex_vectors)
    return run_steps(netlist, [step], model_lib, seed, timeout_s)[0]


def run_steps(
    netlist: str,
    steps: list[Step],
    model_lib: Path | None = None,
    seed: int | None = None,
    timeout_s: float = DEFAULT_TIMEOUT_S,
) -> list[dict[str, np.ndarray]]:
    """Run several analyses in one ngspice process, one result per step.

    `model_lib` is copied next to the deck as models.lib.
    `seed` fixes ngspice's random generator (agauss draws of the Monte
    Carlo and mismatch sections), so a sample can be re-simulated exactly.
    """
    exe = find_ngspice()
    if seed is not None:
        if seed < 1:
            raise ValueError("ngspice seeds must be positive integers")
        # `set rndseed` in .spiceinit is documented but had no effect on the
        # agauss() draws in my runs (same seed, two different currents).
        # `.option seed` in the netlist does reproduce them.
        body = netlist.rstrip().splitlines()
        netlist = "\n".join(body[:-1] + [f".option seed={seed}", body[-1]]) + "\n"
    deck = build_deck_steps(netlist, steps)

    with tempfile.TemporaryDirectory(prefix="opamp_ngspice_") as tmp:
        workdir = Path(tmp)
        if model_lib is not None:
            model_lib = Path(model_lib)
            if not model_lib.is_file():
                raise FileNotFoundError(f"model library {model_lib} is missing")
            shutil.copyfile(model_lib, workdir / MODEL_LIB_NAME)

        (workdir / ".spiceinit").write_text(_SPICEINIT)

        deck_path = workdir / "deck.cir"
        deck_path.write_text(deck)

        for _attempt in range(1 + CRASH_RETRIES):
            try:
                proc = subprocess.run(
                    [str(exe), "-b", deck_path.name],
                    cwd=workdir,
                    capture_output=True,
                    text=True,
                    timeout=timeout_s,
                )
            except subprocess.TimeoutExpired as exc:
                raise SimulationError(f"ngspice did not finish within {timeout_s} s") from exc
            log = proc.stdout + proc.stderr
            crashed = proc.returncode >= WINDOWS_EXCEPTION_CODE and not _ERROR_PATTERN.search(log)
            if not crashed:
                break
        else:
            raise SimulationError(
                f"ngspice crashed {1 + CRASH_RETRIES} times (exit code {proc.returncode:#x})"
            )

        ignored = _IGNORED_LINE_PATTERN.search(log)
        if ignored:
            raise SimulationError(f"ngspice dropped a netlist line ({ignored.group(0)}):\n{log}")
        bad = (
            proc.returncode != 0
            or _ERROR_PATTERN.search(log)
            or _ABORTED_PATTERN.search(log)
            or _NO_CONVERGENCE.search(log)
        )
        if bad:
            raise SimulationError(f"ngspice failed (exit code {proc.returncode}):\n{log.strip()}")

        results = []
        for k, step in enumerate(steps):
            data_path = workdir / _data_file(k)
            if not data_path.is_file():
                raise SimulationError(f"ngspice wrote no {data_path.name}:\n{log.strip()}")
            results.append(parse_wrdata(data_path.read_text(), step.complex_vectors))
        return results

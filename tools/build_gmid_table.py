"""Rebuild results/j1/gmid_table.csv (60 DC sweeps, a few seconds).

    python tools/build_gmid_table.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opamp_bench import gmid  # noqa: E402


def main() -> None:
    t0 = time.perf_counter()
    out = gmid.build_table(ROOT / "results" / "j1" / "gmid_table.csv")
    n = len(gmid.DEVICES) * len(gmid.L_GRID_UM) * len(gmid.VDS_GRID)
    print(f"{n} sweeps in {time.perf_counter() - t0:.1f} s -> {out}")


if __name__ == "__main__":
    main()

"""Seeds for ngspice Monte Carlo runs.

My first mismatch check used seeds 1, 2, ..., 200 and the current spread
came out 6 to 10 % below the value I predicted from the model equations.
With 1000 seeds drawn from a master generator it lands within 2.5 % of the
prediction (docs/j0-environment.md). I did not dig into why consecutive
seeds behaved worse; I simply stopped using them. Every Monte Carlo run in
this repository takes its seeds from here, so a whole campaign is
reproduced from one master seed.
"""

from __future__ import annotations

import numpy as np

# ngspice takes a positive C int as seed.
_MAX_SEED = 2**31 - 1


def draw_seeds(master_seed: int, n: int) -> list[int]:
    """`n` distinct positive seeds derived from `master_seed`."""
    if n < 1:
        raise ValueError("n must be at least 1")
    rng = np.random.default_rng(master_seed)
    seeds: list[int] = []
    seen: set[int] = set()
    while len(seeds) < n:
        s = int(rng.integers(1, _MAX_SEED))
        if s not in seen:
            seen.add(s)
            seeds.append(s)
    return seeds

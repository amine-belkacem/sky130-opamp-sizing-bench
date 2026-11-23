# sky130-opamp-sizing-bench

Can an optimiser size an analog circuit better than I can by hand, and does its circuit survive process variation?

This repository compares sizing methods for a two-stage Miller op-amp on the open SkyWater 130 nm process, at an **equal number of ngspice simulations**. The methods are random search, Bayesian optimisation and CMA-ES, with reinforcement learning to come. Every solution is then checked at the process corners and with Monte Carlo, and compared with a hand design done with gm/Id tables.

The two questions are frozen in [docs/requirements.md](docs/requirements.md) before any optimisation was run:
- **H1.** Does putting the corners inside the optimisation loop (5 simulations per candidate) beat optimising at the nominal corner, at the same budget, in final yield?
- **H2.** Does searching in (gm/Id, L) instead of (W, L) make every optimiser faster?

## Status

**J1 done: gm/Id tables and the hand design.** The human baseline meets the spec at the typical corner after **2 simulations**: A0 78.6 dB, f_u 17.62 MHz, phase margin 63.2°, 202.7 µW ([details](docs/j1-hand-design.md)). The specification is now final. For the optimisers, the bar is 202.7 µW at feasibility.

- **gm/Id tables.** 60 DC sweeps, 2 devices × 10 lengths × 3 |Vds|. They are checked against physical bounds (gm/Id < 1/UT, Cgg ≈ 0.7 Cox·W·L) and against other widths: at fixed gm/Id, the table holds within about 10 % for W ≥ 3 µm.
- **The tail current.** The first design missed its f_u target by 16 %. The tail transistor runs at Vds = 0.19 V and loses 9 % of its mirrored current, and the second pole does the rest. Both are corrected in iteration 2, and both are written in the design log.
- **The sky130 PMOS.** Its gm/Id curve has a bump and a kink around 17.5 V⁻¹, so the usable PMOS range stops there.

![hand design](results/j1/figures/j1_hand_design_bode.png)

**J0: environment and model checks** ([details](docs/j0-environment.md)).
- The PDK library takes 9.3 s to load. A reduced library (the two 1.8 V devices only) gives the same currents at all 5 corners and the same Monte Carlo draws, 80 out of 80. One op-amp simulation takes 0.18 s, or 0.047 s each with 8 in parallel.
- The mismatch spread matches my prediction from the model equations within 2.2 %.

## Milestones

| | Content | State |
|---|---|---|
| J0 | ngspice + PDK, reduced library, runner, AC metrics, corner and Monte Carlo checks, timing | done |
| J1 | gm/Id tables, hand design of the op-amp, specs confirmed | done |
| J2 | cost function, budget counter, random search (v0.1) | next |
| J3 | Bayesian optimisation, CMA-ES at nominal (v0.2) | |
| J4 | (gm/Id, L) search space, answer to H2 (v0.3) | |
| J5 | corners in the loop, 45-point PVT check, H1 (v0.4) | |
| J6 | Monte Carlo yield of every solution (v0.5) | |
| J7 | analysis, one-command figures, write-up (v1.0) | |

## Run it

Requires ngspice ≥ 47 on the PATH, or at `~/ngspice/Spice64/bin` on Windows, and Python ≥ 3.11.

```
pip install -r requirements-dev.txt
python tools/fetch_pdk.py        # sky130_fd_pr, about 210 MB, into ~/pdks
python -m pytest -m "not slow"   # about 5 s
python -m pytest -m slow         # reduced vs full PDK library, about 1 min
```

## Layout

```
src/opamp_bench/   pdk.py (reduced library), ngspice.py (runner), measure.py (AC metrics),
                   gmid.py (tables), opamp.py (circuit + testbench), devices.py, seeds.py
tests/             analytic transfer functions, ngspice circuits with hand-computed answers, PDK checks
experiments/       scripts that produce every number and figure in results/
docs/              requirements (frozen), one note per milestone
```

## Sources and licences

- SkyWater SKY130 PDK, Apache-2.0, built by open_pdks and distributed with [ciel](https://github.com/fossi-foundation/ciel). The model files are not stored in this repository.
- [ngspice](https://ngspice.sourceforge.io/), BSD-3-Clause for most of the code.
- This repository: MIT.

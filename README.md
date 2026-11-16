# sky130-opamp-sizing-bench

Can an optimiser size an analog circuit better than I can by hand, and does its circuit survive process variation?

This repository compares sizing methods for a two-stage Miller op-amp on the open SkyWater 130 nm process, at an **equal number of ngspice simulations**. The methods are random search, Bayesian optimisation and CMA-ES, with reinforcement learning to come. Every solution is then checked at the process corners and with Monte Carlo, and compared with a hand design done with gm/Id tables.

The two questions are frozen in [docs/requirements.md](docs/requirements.md) before any optimisation was run:
- **H1.** Does putting the corners inside the optimisation loop (5 simulations per candidate) beat optimising at the nominal corner, at the same budget, in final yield?
- **H2.** Does searching in (gm/Id, L) instead of (W, L) make every optimiser faster?

## Status

**J0 done: environment, simulation pipeline and model checks.** No optimiser yet. What J0 established ([details](docs/j0-environment.md)):

- **Library load time.** The PDK's ngspice library takes 9.3 s to load for a circuit that uses two device types. I generate a reduced library with only `nfet_01v8` and `pfet_01v8`. It gives the same currents as the full library at all 5 corners, to the 12th digit, and the same process Monte Carlo draws, 80 out of 80. One op-amp simulation (operating point + AC sweep) now takes 0.18 s, or 0.047 s per simulation with 8 in parallel.
- **Mismatch.** With 1000 draws, the current spread matches my prediction from the model equations within 2.2 %, for a minimum-size device and a larger one.
- **Things I would have got wrong without tests.** The seed in `.spiceinit` is ignored, so it now goes in the netlist. In this PDK, "sf" makes the NMOS faster, not slower. And my first phase-margin code was 0.057° off.

![time per simulation](results/j0/figures/j0_time_per_sim.png)

## Milestones

| | Content | State |
|---|---|---|
| J0 | ngspice + PDK, reduced library, runner, AC metrics, corner and Monte Carlo checks, timing | done |
| J1 | gm/Id tables, hand design of the op-amp, specs confirmed | next |
| J2 | cost function, budget counter, random search (v0.1) | |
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
src/opamp_bench/   pdk.py (reduced library), ngspice.py (runner), measure.py (AC metrics), devices.py, seeds.py
tests/             analytic transfer functions, ngspice circuits with hand-computed answers, PDK checks
experiments/       scripts that produce every number and figure in results/
docs/              requirements (frozen), one note per milestone
```

## Sources and licences

- SkyWater SKY130 PDK, Apache-2.0, built by open_pdks and distributed with [ciel](https://github.com/fossi-foundation/ciel). The model files are not stored in this repository.
- [ngspice](https://ngspice.sourceforge.io/), BSD-3-Clause for most of the code.
- This repository: MIT.

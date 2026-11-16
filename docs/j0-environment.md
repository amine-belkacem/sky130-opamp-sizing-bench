# J0: environment, simulation pipeline and model checks

Goal of this milestone: before writing any optimiser, make sure that (1) ngspice simulates sky130 devices correctly, (2) one simulation is fast enough for a benchmark of about 180 000 simulations, and (3) corners and Monte Carlo do what the PDK says they do. Point 3 is the riskiest part of the project, so I wanted it settled now and not discovered at J6.

## Setup

| Item | Version |
|---|---|
| Simulator | ngspice 47 (Windows build; built from source in CI) |
| PDK | sky130A from open_pdks 1.0.619, commit `e7a6777`, fetched with ciel 3.2.0, `sky130_fd_pr` only (211 MB) |
| Python | 3.12.10 |
| PC | AMD Family 23 Model 160 (8 logical cores), Windows 11 |

`python tools/fetch_pdk.py` downloads the PDK into `~/pdks` (or `SKY130_PDK_ROOT`). I use `ciel fetch` rather than `ciel enable`, because `enable` creates a symbolic link and Windows refuses it without administrator rights (`WinError 1314`). The code reads the version folder directly.

I use the `combined` model set of the PDK and not the older `ngspice` one. The README of the PDK says the original models are "micro-binned": accurate only at the sizes that were characterised, and they can jump between bins. An optimiser sweeping W and L continuously would see those jumps as features of the circuit. The combined set was re-characterised to be continuous across W and L. It is also the faster one to load (9.98 s against 25.7 s for the old set in my first, rough timing).

## Problem 1: 10 s to load the library

My first simulation of a single transistor took 11.9 s. Almost all of it is ngspice parsing the PDK library, which defines every device of the process (5 V and 20 V transistors, SONOS cells, RF devices, diodes, resistors). The op-amp only uses `nfet_01v8` and `pfet_01v8`. At 10 s per simulation the benchmark would take three weeks of CPU time.

So `src/opamp_bench/pdk.py` writes a reduced library, one file per section (`tt ss ff sf fs`, `tt_mm` mismatch, `mc` process, `mc_mm` both). Each file inlines the parameter files and the two device models, in the same order as the PDK. Includes of other device models are dropped. The file is built on first use in `.cache/` and never committed. The models are Apache-2.0, but there is no point in storing a generated 650 kB file.

That only makes sense if the reduced library is the same as the original. These are the checks (`tests/test_pdk_models.py`, `experiments/j0_device_check.py`), on one NMOS and one PMOS, W = 1 µm, L = 0.15 µm, |Vgs| = |Vds| = 0.9 V:

| Check | Result |
|---|---|
| 5 corners, reduced vs full library | identical to the 12 printed digits (largest relative difference 0) |
| Process Monte Carlo (`mc`), 40 seeds × 2 devices | 80/80 draws identical, value by value |
| Local mismatch (`tt_mm`), 1000 draws, against my hand prediction | within 2.2 % (table below) |

Identical process draws were not guaranteed. They mean the reduced file calls `agauss()` in the same order as the full library, for the parameters these two devices use.

## Mismatch against a hand prediction

The model adds to the threshold voltage a Gaussian term of standard deviation A / √(W·L):
- A = 3.356 mV·µm for the NMOS and 5.856 mV·µm for the PMOS, read in `models_global.spice`.
- For the NMOS the PDK multiplies the whole shift by a geometry factor k_geom. At W = 1, L = 0.15 it is (0.008·8/0.15 + 0.992)(0.035·7/1 + 0.965)(0.001·56/0.15 + 0.999) = 1.4187 × 1.2100 × 1.3723 = 2.356.
- For the PMOS the mismatch term is added after that factor, so it is not scaled.

This gives:
- NMOS, W = 1, L = 0.15: σ(Vth) = 3.356 / √0.15 × 2.356 = 20.41 mV.
- PMOS, W = 1, L = 0.15: σ(Vth) = 5.856 / √0.15 = 15.12 mV.

Then σ(Id)/Id ≈ |dId/dVth| · σ(Vth) / Id. I first used gm instead of dId/dVth. That over-predicts: 17.2 % instead of 17.0 % for the NMOS, and 10.1 % instead of 8.3 % for the PMOS, because the threshold also enters the mobility degradation terms. I now get dId/dVth numerically, by moving the threshold parameter by ±1 mV.

| Device | W, L (µm) | σ(Vth) | σ(Id)/Id predicted | measured (1000 draws) | ratio |
|---|---|---|---|---|---|
| nfet | 1, 0.15 | 20.41 mV | 17.04 % | 16.84 ± 0.38 % | 0.989 |
| pfet | 1, 0.15 | 15.12 mV | 8.27 % | 8.08 ± 0.18 % | 0.978 |
| nfet | 4, 1 | 1.84 mV | 1.11 % | 1.11 ± 0.02 % | 0.993 |
| pfet | 4, 1 | 2.93 mV | 5.10 % | 5.00 ± 0.11 % | 0.979 |

The ± is the standard error of a sample standard deviation, σ/√(2(n−1)). Every ratio lies within about one standard error of 1.

![mismatch](../results/j0/figures/j0_mismatch.png)

Two things I take from this for the op-amp:
- A minimum-length NMOS has 17 % current mismatch at this bias, so a differential pair at L = 0.15 µm would have a large offset. I expect the optimisers to learn to avoid it, and the Monte Carlo will show whether they did.
- At |Vgs| = 0.9 V the 4 × 1 µm PMOS current is very sensitive to its threshold: |dId/dVth|/Id = 5.10 % / 2.93 mV ≈ 17 V⁻¹. That is why it still shows 5 % mismatch while its σ(Vth) is only 2.9 mV.

## Problem 2: the random seed did nothing

To re-simulate a Monte Carlo draw exactly, ngspice needs a fixed seed. I first put `set rndseed=11` in `.spiceinit`, as the manual describes. Two runs with the same seed gave two different currents. `.option seed=11` inside the netlist does reproduce the draw, so the runner adds that line. A test checks that the same seed reproduces a draw and that another seed changes it.

## Problem 3: consecutive seeds

My first mismatch check used seeds 1 to 200. The measured spread came out 6 to 10 % below the prediction, which is more than the 5 % standard error at n = 200. The generator itself looked fine: 400 draws of `agauss(0,1,1)` had a standard deviation of 1.00 to 1.04. With 1000 seeds drawn from a master generator (`src/opamp_bench/seeds.py`), the ratio became 0.98 to 0.99. I did not find out exactly why seeds 1 to 200 did worse; maybe that sample was simply unlucky. Either way, every Monte Carlo campaign now takes its seeds from one master seed.

## Problem 4: what "sf" means in this PDK

I wrote the corner test assuming the usual reading: "sf" means slow NMOS and fast PMOS. The test failed. In this PDK, `parameters_fet_sf.spice` moves the NMOS threshold by −27 mV, which makes it faster. It moves the PMOS threshold by −37 mV, which makes |Vth| larger and the PMOS slower. "fs" does the opposite. At the check bias, the NMOS current goes from 32.9 µA (tt) to 52.5 µA (sf) and 17.9 µA (fs). The test now follows what the parameter files do. For the benchmark it changes nothing, since all five corners are simulated, but I will not write "slow NMOS" next to "sf" anywhere.

## Problem 5: a phase margin bug caught by the analytic tests

`measure.py` takes the open-loop phase relative to its low-frequency value, so it does not matter which input the amplifier is driven from. I first subtracted the phase at 1 Hz itself. But at 1 Hz a 1 kHz pole has already turned the phase by −0.057°, so every margin came out 0.057° too high. The analytic test (one pole at 1 kHz, A0 = 1000, expected margin 90.057°) returned 90.115° and failed. The fix shifts the phase by the multiple of 180° nearest to its value at 1 Hz.

## Time per simulation (R2)

`experiments/j0_timing.py`. The op-amp in this measurement uses placeholder sizes chosen only so the circuit biases. It is not the J1 design; its metrics (72 dB, 24.6 MHz, 54°) only show that the deck simulates something sensible.

| Case | n | time per simulation |
|---|---|---|
| NMOS + PMOS, op, full PDK library | 5 | 9.34 ± 0.33 s |
| NMOS + PMOS, op, reduced library | 100 | 0.169 ± 0.053 s |
| op-amp, op + AC (1 Hz to 1 GHz, 50 pts/decade), reduced | 100 | 0.184 ± 0.055 s |
| same, 8 processes in parallel, wall time / simulation | 400 | 0.047 s |

![time per simulation](../results/j0/figures/j0_time_per_sim.png)

The transistor pair, whose analysis is trivial, takes 0.169 s. The op-amp, with its 451-point AC sweep, takes 0.184 s. So the analysis itself costs about 0.015 s, and the rest is starting the process and parsing the 650 kB library. For the planned 180 000 simulations, that is 180 000 × 0.047 s ≈ 2.4 h of simulation time. The decision point of the milestone plan was "if one simulation takes much more than 0.3 s, cut the budget". It does not, so the budget of requirements.md stays as it is. The optimisers' own cost (fitting Gaussian processes in particular) is not in this figure. I will measure it at J3.

## Reproduce

```
python tools/fetch_pdk.py
python -m pytest
python experiments/j0_device_check.py   # about 5 min, the full library is slow
python experiments/j0_timing.py         # about 2 min
python experiments/plot_j0.py
```

## Limits of this milestone

- Only the two 1.8 V transistors are covered. The compensation capacitor is ideal for now. A MIM capacitor would add its own model and its own corners, and I will decide at J1 whether to include it.
- The timing is for my PC and Windows. Linux in CI may differ, so I do not quote CI times.
- The Monte Carlo check covers the drain current of single devices. Whether an op-amp's offset follows the textbook Pelgrom estimate is a J6 question.

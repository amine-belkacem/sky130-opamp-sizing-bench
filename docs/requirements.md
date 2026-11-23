# Requirements and hypotheses

I froze this file on 16 November 2026, before writing any optimiser and before running a single op-amp optimisation. The two hypotheses below are stated in advance on purpose: whatever the results say, they get published as they come out, including a "no".

## 1. Goal

Compare op-amp sizing methods at an equal simulation budget, on an open process (SkyWater 130 nm), with ngspice. The amplifier is a classic two-stage Miller op-amp. The methods are random search, Bayesian optimisation and CMA-ES; reinforcement learning comes later as an extension. The question is not only "which one finds the best circuit" but also "does that circuit survive process variation".

**H1 (corners in the loop).** At an equal budget, an optimiser that evaluates every candidate at the 5 process corners and keeps the worst one ends with a better Monte Carlo yield than one that optimises at the nominal corner and checks the corners afterwards. A candidate evaluated at 5 corners costs 5 simulations.

**H2 (search space).** Searching in (gm/Id, L) instead of (W, L) reduces the number of simulations needed to meet the specification, for every optimiser.

## 2. Amplifier specification (provisional)

These targets get confirmed or corrected once, at J1, by a hand design. After J1 they do not move, otherwise the comparison would be biased.

| Parameter | Target | How it is measured |
|---|---|---|
| Supply | 1.8 V (sky130 1.8 V devices) | — |
| Load | CL = 2 pF | — |
| DC gain | ≥ 65 dB | AC sweep, gain at 1 Hz |
| Unity-gain frequency | ≥ 15 MHz | AC, frequency where \|A\| = 0 dB |
| Phase margin | ≥ 60° | AC, 180° + phase at the unity-gain frequency |
| Power | ≤ 250 µW | operating point, VDD × I(VDD) |
| Output swing | ≥ 1.2 V peak-to-peak | DC sweep (added at J3) |

Feasibility estimate, before any simulation:
- With Cc = 1 pF, GBW = gm1 / (2π Cc) gives gm1 ≈ 94 µS. At gm/Id = 15 V⁻¹, that is 6.3 µA per side.
- For 60° of phase margin, gm2 ≥ 2.2 (CL/Cc) gm1 ≈ 415 µS. At gm/Id = 12 V⁻¹, that is about 35 µA.
- Adding about 10 µA of bias, the total is about 58 µA, or 104 µW at 1.8 V.

## 3. Benchmark requirements

| ID | Requirement | Value |
|---|---|---|
| B1 | Budget per run | 1000 nominal-equivalent simulations (5 corners = 5 simulations) |
| B2 | Repetitions | 10 seeds per (method, space, strategy); median and interquartile range |
| B3 | Corners in the loop | tt, ss, ff, sf, fs at 27 °C, nominal VDD |
| B4 | Final PVT check | 5 corners × {−40, 27, 125} °C × VDD ± 10 % = 45 points |
| B5 | Monte Carlo | 500 process + mismatch draws per final solution |
| B6 | Yield accuracy | Wilson 95 % interval; half-width ≤ 4.4 points at worst (p = 0.5: 1.96 √(0.25/500) = 0.044) |
| B7 | Reproducibility | same seed ⇒ same trajectory; ngspice and PDK versions pinned |

## 4. Cost function

Minimise power under the constraints. For a candidate that meets every spec, cost = P / Pmax. For one that violates at least one spec, cost = 1 + sum of the normalised violations. A feasible circuit always scores below 1 and an infeasible one above 1, so the "best cost against number of simulations" curve reads directly. With corners in the loop, every metric is taken at its worst corner.

## 5. Success criteria

| ID | Criterion | Threshold |
|---|---|---|
| R1 | Simulations that converge or are flagged cleanly | ≥ 99 % |
| R2 | Time per simulation measured and published | mean ± std over 100 runs |
| R3 | The hand design meets every spec at tt | yes, with the number of simulations I used to tune it |
| R4 | At least one method finds a feasible circuit within budget | on ≥ 8 seeds out of 10 |
| R5 | Convergence curves, 3 methods × 2 spaces × 2 strategies | median + IQR, 10 seeds |
| R6 | Monte Carlo yield of every final solution | 500 draws, Wilson 95 % interval |
| R7 | Answer to H1 and H2 | Mann-Whitney between methods, p-values published as they are |
| R8 | PVT check of the best solutions and of the hand design | table of the 45 points |
| R9 | Every number and figure regenerates from one command | yes |

Success does not mean H1 or H2 turn out true. It means each answer is measured, reproducible and defensible.

## 6. J1 decision (23 November 2026)

The hand design ([j1-hand-design.md](j1-hand-design.md)) meets every target at tt with margin (A0 78.6 dB, f_u 17.62 MHz, PM 63.2°, 202.7 µW) after 2 simulations. The specification above is therefore kept unchanged and is now final. The hypotheses are unchanged.

One correction to the first draft: the circuit has 9 design variables, not 8. They are W1, L1 (pair), W3, L3 (mirror), W6, L6 (second stage), Cc, I5 (tail current) and I7 (second-stage current), listed in `src/opamp_bench/opamp.py`. The bias network (IB = 10 µA, M8 = 8/1 µm) is fixed.

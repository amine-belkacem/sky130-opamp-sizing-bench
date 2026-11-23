# J1: gm/Id tables and the hand design

Goal: size the op-amp myself, with the gm/Id method, before any optimiser touches it. This design is the human baseline of the benchmark. It also tells me whether the specification of [requirements.md](requirements.md) is reachable, too easy or out of reach, and this is the last moment I am allowed to change it.

Result: the spec is met at tt with **2 simulations**, and it stays as it is.

## The circuit and its 9 design variables

Two-stage Miller op-amp (`src/opamp_bench/opamp.py`):
- M1/M2: NMOS input pair.
- M3/M4: PMOS mirror load.
- M5: NMOS tail.
- M6: PMOS common-source second stage.
- M7: NMOS current sink.
- Cc: Miller capacitor between the first-stage output and the output.
- Load: CL = 2 pF.

The bias is fixed. IB = 10 µA flows into a diode-connected M8 (W = 8 µm, L = 1 µm), and M5 and M7 copy it with the same L.

**Why an NMOS input pair.** The sky130 PMOS needs |Vgs| ≈ 1.1 V to carry a useful current density (gm/Id = 12 at L = 0.75 µm, read in the table). A PMOS pair at a 0.9 V common mode would need its source near 2.0 V, above the 1.8 V rail.

**The design variables.** These are the numbers a designer actually picks: W and L of the pair, the mirror and M6, Cc, the tail current I5 and the second-stage current I7. That makes 9, not the 8 I wrote in the first spec draft. I had forgotten that the two branch currents are independent choices. The tail and sink widths follow from the currents: W5 = W8·I5/IB and W7 = W8·I7/IB.

**Cc is an ideal capacitor.** A real sky130 MIM capacitor would add a bottom-plate parasitic and its own corners. That changes the absolute numbers, but not the comparison between optimisers, which all see the same circuit. I leave it out and list it as a limit.

**Testbench.** VDD = 1.8 V, input common mode 0.9 V, open loop measured with a DC feedback path (1 GΩ from out to the inverting input, 1 F from that input to ground). At DC the amplifier is a unity-gain buffer and biases itself whatever its offset. In AC the 1 F capacitor grounds the inverting input, so the sweep (1 Hz to 1 GHz, 50 points per decade) sees the open loop. Power is VDD × I(VDD), bias branch included.

## gm/Id tables

`python tools/build_gmid_table.py` runs one DC sweep per (device, L, |Vds|): 2 devices × 10 lengths (0.15 to 4 µm) × 3 values of |Vds| (0.3, 0.6, 0.9 V), |Vgs| from 0 to 1.8 V in 5 mV steps, W = 5 µm, tt, 27 °C. That is 60 sweeps, done in 4.5 s. The table is `results/j1/gmid_table.csv`.

![gm/Id tables](../results/j1/figures/j1_gmid_tables.png)

Three things I checked before trusting the tables:

1. **Physical bounds** (`tests/test_gmid.py`).
   - gm/Id never exceeds 1/UT = 38.66 V⁻¹. The NMOS peaks at 24 to 27 V⁻¹, which corresponds to a slope factor n ≈ 1.4.
   - Long devices have Cgg / (Cox·W·L) = 0.69 to 0.77, with Cox = εox/tox = 8.32 fF/µm². That matches the textbook 2/3 plus overlaps.
   - gm/gds rises more than 3 times from L = 0.15 to 1 µm.

2. **The PMOS gm/Id curve is not monotonic.** In moderate inversion the PMOS gm/Id stops rising at about 17.5 V⁻¹ and makes a small bump (0.05 V⁻¹), then drops through a kink. On the left panel, Id/W falls by two decades at almost the same gm/Id.
   - A table cannot be inverted through a bump. So I keep only the strictly decreasing branch after the last rise.
   - For the PMOS that caps the usable gm/Id at 14 to 17.5 V⁻¹, depending on L.
   - I do not know whether this is a real feature of the device or an artefact of the model. For this design it does not matter, since I use the PMOS at gm/Id = 12.

3. **Width scaling** (`experiments/j1_width_check.py`, `results/j1/width_scaling.csv`). The method assumes that, at a given gm/Id and L, Id/W does not depend on W. In sky130 the threshold depends on W.
   - **At fixed Vgs** the effect is huge. A 20 µm-wide PMOS at L = 1 µm carries 0.37 times the current density of a 5 µm one.
   - **At fixed gm/Id**, which is how the method uses the table, it is much smaller:

| Device | W | Id/W relative to W = 5 µm (gm/Id 12 and 18) |
|---|---|---|
| nfet, L = 0.5 and 1 µm | 2.95 to 100 µm | 0.96 to 1.10 |
| nfet | 1 µm | 0.71 to 0.89 |
| pfet, L = 0.5 to 1 µm, gm/Id = 12 | 2.95 to 100 µm | 0.96 to 1.02 |
| pfet, gm/Id = 12 | 1 µm | 0.88 to 0.97 |

All the widths of the hand design are 2.95 µm or more, so the table is good to about 10 % for them. Two points for later:
- At J4, the gm/Id search space should keep widths above about 3 µm, or use tables measured per width.
- Whatever the mapping, the simulation is the judge, not the table.

## The hand design, step by step

`python experiments/j1_hand_design.py` prints every line below. The choices are constants in that file, each with its reason.

**Iteration 1** (my choices: Cc = 0.6 pF, GBW target 18 MHz, which is 20 % above the spec):

1. **Input pair.** gm1 = 2π × 18 MHz × 0.6 pF = 67.86 µS.
   - At gm/Id = 18 (moderate inversion: good efficiency, and low Vgs to leave headroom for the tail), I1 = 3.770 µA and I5 = 7.54 µA.
   - From the table (nfet, L = 0.5 µm, |Vds| = 0.6 V): Id/W = 1.371 µA/µm, so W1 = 2.75 µm. Vgs = 0.666 V, gm/gds = 114.

2. **Mirror load.** gm/Id = 12 and L = 0.75 µm.
   - From the table (pfet, |Vds| = 0.9 V): Id/W = 0.916 µA/µm, so W3 = 4.12 µm. |Vgs| = 1.114 V, gm/gds = 280.
   - First-stage gain: A1 = 1 / (1/114 + (12/18)/280) = 89.5, or 39.0 dB.
   - Headroom: V(tail) ≈ 0.9 − 0.666 = 0.234 V, V(x) ≈ 1.8 − 1.114 = 0.686 V.

3. **Second stage.** M6 gets the same gm/Id and L as M4, so |Vgs6| = |Vgs4| and there is no systematic offset (W6/W4 = 2·I7/I5).
   - gm6 = 15·gm1 = 1018 µS, so I7 = 84.8 µA and W6 = 92.6 µm.
   - Its gate capacitance: Cgg6 = gm6 / (2π fT) = 340 fF. That is not small next to Cc, which is why I did not use the simple p2 = gm6/(2π CL).
   - M7 copies the bias density 1.25 µA/µm: gm/Id = 15.9 and gm/gds = 175, so A2 = 89.9, or 39.1 dB.

4. **Poles and margin.** p2 = gm6·Cc / (2π (C1·C2 + Cc·(C1+C2))) = 46.6 MHz, and the right-half-plane zero z = gm6/(2π Cc) = 270 MHz.
   - PM = 90 − atan(18/46.6) − atan(18/270) = 65.1°.
   - A0 = 78.1 dB. P = 1.8 V × (10 + 7.54 + 84.8) µA = 184 µW.

**Simulation 1:**

| Metric | Predicted | Simulated |
|---|---|---|
| A0 | 78.1 dB | 78.6 dB |
| f_u | 18 MHz | **15.19 MHz** |
| PM | 65.1° | 65.7° |
| P | 184 µW | 189 µW |

It meets the spec, but with only 1.3 % margin on f_u. The operating point shows two causes:
- **The tail mirror.** M5 sits at Vds = 0.19 V while M8 sits at 0.67 V, so M5 delivers only 91.0 % of the mirrored current. gm1 is 63.0 µS instead of 67.9 µS, and the small-signal GBW is 16.7 MHz instead of 18.
- **The second pole.** With two poles, f_u = GBW / √(1 + (f_u/p2)²) is below the GBW. That brings 16.7 MHz down to 15.2 MHz.

**Iteration 2** (`ITERATIONS` in the script): nominal tail current = 2·I1 / 0.910, and GBW target 18 × √(1 + (18/46.6)²) = 19.3 MHz, so that f_u lands at 18 MHz.

**Simulation 2, final hand design:**

| W1/L1 | W3/L3 | W6/L6 | Cc | I5 (nominal) | I7 (nominal) | W5 | W7 |
|---|---|---|---|---|---|---|---|
| 2.95/0.5 µm | 4.41/0.75 µm | 99.29/0.75 µm | 0.6 pF | 8.88 µA | 90.95 µA | 7.11 µm | 72.76 µm |

| Metric | Spec | Predicted | Simulated | Margin |
|---|---|---|---|---|
| A0 | ≥ 65 dB | 78.1 dB | 78.6 dB | +13.6 dB |
| f_u | ≥ 15 MHz | 18 MHz | 17.62 MHz | +17 % |
| PM | ≥ 60° | 64.5° | 63.2° | +3.2° |
| P | ≤ 250 µW | 196 µW | 202.7 µW | −19 % |

The smallest saturation margin, |Vds| − Vdsat, is 82 mV, on the tail M5. The output sits at 0.900 V. The small-signal gain formula, evaluated with the simulated gm and gds, gives the AC result within 0.1 dB (`tests/test_opamp.py`). The supply current equals the sum of the three branches within 1e-4.

![Bode plot](../results/j1/figures/j1_hand_design_bode.png)

**Two simulations in total.** Requirement R3 asked me to count them, because the optimisers will be compared against that number, not only against the final circuit. This is not quite a fair fight. I used the tables (60 sweeps, built once and reusable for any design) and my own knowledge of the topology, and neither appears in the count of 2. I will report it that way.

## Is the specification right?

It stays exactly as frozen. The question was whether the hand design shows it to be out of reach or trivial:
- **Not out of reach.** Everything is met with margin.
- **Not trivial.** f_u, PM and power pull against each other. f_u needs gm1. The phase margin needs gm6 well above gm1, and gm6 needs I7, which is 90 % of the power. Iteration 1 showed how easily f_u slips below 15 MHz.
- **Gain does not bind (+13.6 dB).** With L ≥ 0.5 µm, gain comes almost for free in this topology. An optimiser that tries short channels to save area will meet it, though. At L = 0.15 µm, gm/gds is about 20 per device.

The real objective is power at feasibility. The hand design sets the bar at **202.7 µW**.

## Limits

- **tt, 27 °C only.** Corners and Monte Carlo come at J5 and J6. With 3.2° of phase margin at tt, I expect the hand design to fail some corners. That is exactly what H1 is about.
- **The tables have Vsb = 0.** The pair's source sits at 0.18 V, so its threshold is slightly higher than the table assumes. The tables are read at the nearest |Vds| column (0.6 V for the pair, which actually sits at about 0.48 V).
- **Single-finger devices (nf = 1)**, no layout parasitics, and an ideal Cc.
- **Iteration 2 uses a factor measured in simulation 1** (the 0.910 mirror loss). That is how I would do it on a real design, and it is counted in the 2 simulations.

## Reproduce

```
python experiments/j1_width_check.py     # about 1 min
python experiments/j1_hand_design.py     # 2 simulations, a few seconds
python experiments/plot_j1.py
python -m pytest
```

The table itself is rebuilt with `python tools/build_gmid_table.py`.

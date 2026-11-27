# Reproduction Guide

This guide describes how every item of the evaluation section (Section V) of the paper was measured, how to regenerate it from the data in this repository, and how to repeat the measurement. Paths are relative to the repository root.

- [Common conventions](#common-conventions)
- [Regenerating the tables and figures](#regenerating-the-tables-and-figures)
- [Table III and Fig. 13: Gset at an equal budget](#table-iii-and-fig-13-gset-at-an-equal-budget)
- [Table IV: ablation](#table-iv-ablation)
- [Table V: coupling precision](#table-v-coupling-precision)
- [Table VI: TTS(0.99) on the V80](#table-vi-tts099-on-the-v80)
- [Fig. 14 and Table VII: launch time and power](#fig-14-and-table-vii-launch-time-and-power)
- [Table VIII: scalability](#table-viii-scalability)
- [Building the V80 image](#building-the-v80-image)
- [Verifying the hardware sources](#verifying-the-hardware-sources)
- [Known limits](#known-limits)

## Common conventions

**Instance and target.** K<sub>2000</sub> is `WK2000_1.rud`, the 2,000-spin complete graph with ±1 weights of prior work (best known cut 33,337). A run succeeds if the signed cut of its final state is at least 33,000.

**TTS(0.99).** TTS(0.99) = t<sub>a</sub> · ln(0.01) / ln(1 − P<sub>a</sub>), with the restart count set to one when it is below one. t<sub>a</sub> is the mean time of one run and P<sub>a</sub> the fraction of successful runs. Intervals are Clopper–Pearson 95% intervals of P<sub>a</sub> carried through the formula ([`experiments/v80/tts_table.py`](../experiments/v80/tts_table.py)).

**Run IDs.** Every run of the engine, on the card or in the model, is a deterministic function of its 64-bit run ID: the ID seeds a splitmix stream from which the seeds of all random generators are drawn (`sbw::seeds` in [`model/sbw_ref.hpp`](../model/sbw_ref.hpp)). The same ID therefore gives the same final state and flip count on the card and in the model. The experiments use disjoint ID ranges:

| IDs | Use |
| --- | --- |
| 900000–900255 | tuning starts (selection of schedules and run lengths) |
| 940000–941023 | held-out starts (all reported K<sub>2000</sub> results: Tables IV, V, VI, VIII) |
| 930000–930019 | the 20 Snowball runs per Gset instance (Table III) |
| 960000–960063 | launch-timing sweep (Fig. 14) |
| 970000000…, 971000000… | power measurement (Table VII) |
| 1920000… | calibration runs of the history-dependent inertia |

**Modes.** RW is the roulette-wheel mode (all 16 spins of a group are tested in every cycle), RS the random-scan mode (M proposals per group and cycle; M = 8 on the card). Data files and scripts use the keys `RWA`/`RSA`, mode `0`/`1` or `rw`/`rs` for the two.

**Schedules.** A schedule is a table of 256 stages `fourT qs qc` (4T<sub>k</sub> and the inertia of a spin that has not / has changed within the last D cycles, in Q.4). The model calibrates the history term from 16 runs (IDs from 1920000) and writes the table with `-dump`; the card reads the table from a file. The two schedules of the card are in [`data/v80/sched/`](../data/v80/sched/).

## Regenerating the tables and figures

```bash
python3 tools/tables.py          # all tables; or e.g. python3 tools/tables.py IV VIII
python3 tools/figures.py [DIR]   # Fig. 13 and Fig. 14 as PDF (default results/), and the values stated with Fig. 14
python -m unittest discover -s tests -v
```

| Item | Inputs in `data/` |
| --- | --- |
| Table III, Fig. 13 | `table3/summary.csv` (from `trials.csv`, `calib.csv`, `tabu_setup.csv` by `experiments/table3_gset/summarize.py`) |
| Table IV | `table4/summary.json` (merged from `table4/runs/*/summary.json` by `experiments/table4_ablation/merge_ablation.py`) |
| Table V | `table5/precision_summary.json` (from `tune/`, `holdout/`, `summary.json` by `experiments/table5_precision/analyze_precision.py`) |
| Table VI | `v80/holdout/{rw,rs}/trials.jsonl` (one line per held-out run on the card) |
| Fig. 14, Table VII | `v80/timing/timing.jsonl`, `v80/holdout/*/trials.jsonl`, `v80/power/power_summary.json` (from `samples.tar.gz`, `phases.jsonl`, `runs_summary.jsonl` by `experiments/v80/analyze_power.py`) |
| Table VIII | `table8/group_area.json`, `table8/timing_slack.json` (from `table8/ooc/g*/` by `parse_util.py`, `parse_timing.py`), `table8/nscale_summary.json`, `table8/latency.json` |

## Table III and Fig. 13: Gset at an equal budget

**Protocol.** Every algorithm runs 4,096 steps, where one step evaluates every spin once: 4,096 iterations of the ReAIM-family algorithms (T from 1.0 to 0.1; k = 16 flips for the multi-flip variants), 4,096 sweeps of Neal (one read, default schedule), 4,096·N move evaluations of one tabu search without restarts (Tabu, MST2 of dwave-samplers), and 4,096 cycles of Snowball. Each algorithm uses one setting for all instances and runs 20 times per instance, on one core, interleaved (the order rotates per trial); the time of a run excludes reading the graph. Snowball runs on the cycle-level model with ⌈N/16⌉ groups, the field latencies of the card (4 and 5 cycles) and the history term scaled by the edge density. Its setting (T<sub>0</sub>, T<sub>1</sub>, q in units of the RMS row weight, λ) was chosen on G7, G12 and G19 by [`select_snowball.py`](../experiments/table3_gset/select_snowball.py) (a 36-point grid, 64 starts per point and instance); the history term is calibrated once per instance (16 runs), and Fig. 13 adds that calibration, divided by the 20 runs, to Snowball's bars.

**Run.**

```bash
CORE=0 bash experiments/table3_gset/run.sh      # output in experiments/table3_gset/out/
```

`run.sh` builds the model and the baselines, fetches the Gset graphs, selects the Snowball setting (`out/snowball_selected.json`, identical to `data/table3/snowball_selected.json`), runs all algorithms (`run_equal.py`) and writes `out/summary.csv` (`summarize.py`). The paper's run used Linux on an NVIDIA Grace CPU pinned to one core with `taskset`, Python 3.12.3 and g++ 13.3.0. Cost: about 150 core-seconds for the selection and 4 minutes on one core for the runs.

**Expected differences.** The cuts of the ReAIM family, Neal and Snowball are identical on any machine. Tabu's cuts differ between platforms because the library builds differ. The times of Fig. 13 depend on the CPU.

## Table IV: ablation

**Protocol.** Nine variants of the engine on K<sub>2000</sub> in roulette-wheel mode, all on the cycle-level model with the latencies of the card and t<sub>a</sub> = (K + 435.68) / 250 MHz (435.68 cycles: the mean run overhead of the held-out runs on the card):

| Update (`-upd`) | Meaning |
| --- | --- |
| one (`1`) | one flip per cycle in the whole system |
| all (`2`) | every accepting spin flips |
| one per group (`0`) | Snowball: at most one flip per group of 16 and cycle |

and inertia none (q = 0), constant (λ = 0) or history-dependent (λ > 0, D = 12). For each variant, the full grid of K, T<sub>0</sub>, T<sub>1</sub>, q and λ runs on the 256 tuning starts; the configuration with the lowest estimated TTS(0.99) is selected, and a list is extended by one value while the selection lies on its edge. The selection then runs once on the 1,024 held-out starts. Before the grid, the script checks that the model reproduces the card: the card's schedule gives 995 of 1,024 successes on the held-out starts, as on the card.

**Run.**

```bash
bash experiments/table4_ablation/run.sh         # JOBS, NTH: jobs and threads per job
```

The paper ran the three `run_ablation.py` calls of `run.sh` on three Linux servers and merged their summaries with `merge_ablation.py`; the results do not depend on the number of jobs and threads. Cost: about 400 core-hours, most of it for the single-flip variants, whose runs are two orders of magnitude longer.

## Table V: coupling precision

**Protocol.** A 2,000-spin complete graph with Gaussian couplings rounded to 8-bit integers (±127) and its reductions: to ±1 by sign (the V80 format) and to one to four bit planes per sign at the scale of least squared error ([`instances/gen_precision.py`](../instances/gen_precision.py), seed 20261127). Each reduction is solved as it is on the cycle-level model (roulette-wheel mode, K = 7,000) with the threshold registers widened to match (`-xb`); its final states are scored on the 8-bit couplings (`-evalg`). The schedule of each row is chosen on 256 tuning starts by the mean cut from eight combinations of T<sub>0</sub>, T<sub>1</sub> and q in units of the RMS coupling. The reference is the best cut of all 18,432 runs; P<sub>a</sub> and TTS(0.99) count a held-out run as successful if its cut is within 1% of the reference.

**Run.**

```bash
bash experiments/table5_precision/run.sh        # generates instances/precision/, then run_precision.py and analyze_precision.py 0.01
```

Cost: about 4 core-hours. The full run reproduces `data/table5/` byte for byte.

## Table VI: TTS(0.99) on the V80

**Protocol.** Image e on one AMD Alveo V80 at 250 MHz. The run length and schedule of each mode were chosen on 256 tuning starts per configuration on the card with a selection rule fixed in advance ([`data/v80/holdout/selection.json`](../data/v80/holdout/selection.json)):

| Mode | K | Schedule | D | Proposals | Tuning |
| --- | ---: | --- | ---: | --- | --- |
| RW (mode 0) | 7,000 | `p_K7000_l3.2_T28.txt` | 12 | all 16 | 252 / 256 |
| RS (mode 1) | 10,000 | `r_m8s1_K10000_T35_q5_l2.4_ed12.txt` | 12 | M = 8, odd stride | 251 / 256 |

The 1,024 held-out starts then ran once. For each run, the host writes the run ID, starts the kernel, waits for completion and reads a three-word summary (cut, flips, ID echo); t<sub>a</sub> is the cycle counter between start and completion, which includes the generation of the seeds on the card. Every run was compared with the CPU reference model (cut and flips), and a second pass over the same IDs read the final spins and compared them bit for bit. `trials.jsonl` holds the first pass; its `exact` field records the comparison.

**Run** (on a host with the card and image e programmed; see [Building the V80 image](#building-the-v80-image)):

```bash
python3 instances/fetch.py WK2000_1
BIN=$BUILD_DIR/build BDF=01:00.0 bash experiments/v80/run_holdout.sh out/v80_holdout
python3 experiments/v80/tts_table.py out/v80_holdout/holdout_rw/trials.jsonl RW out/v80_holdout/holdout_rs/trials.jsonl RS
```

[`experiments/v80/common.sh`](../experiments/v80/common.sh) checks the hash of the graph and the logic UUID of the resident image against the manifest and shows the AMI commands to program the card. The script first runs a short bring-up (16 bit-exact runs per configuration with the spins read), then both modes. The cuts, flip counts and success counts are deterministic; the device time of a run varies with its overhead of 434–560 cycles (see Fig. 14). The cycle-level model reproduces the cuts and flip counts of the card without the card:

```bash
make -C model
model/snowball_model -g instances/WK2000_1.rud -sched data/v80/sched/p_K7000_l3.2_T28.txt -K 7000 -ed 12 -L 4 -Lf 5 \
  -n 1024 -id 940000 -csv rw.csv
```

## Fig. 14 and Table VII: launch time and power

**Launch time** ([`run_timing.sh`](../experiments/v80/run_timing.sh)). The roulette-wheel configuration of Table VI at K = 1,000 to 40,000 cycles, 64 runs per K (IDs 960000–960063) on the fast path, plus 4 runs per K with the spins read and checked. Each line of `timing.jsonl` holds the device time (cycle counter) and the host times for writing the run ID (`write_us`), starting the kernel and polling for completion (`run_us`) and reading the summary (`read_us`); `total_us` is the end-to-end time of one run. The first line is the one-off graph load. On the device, a run takes K cycles plus 434–560 cycles (434 in 71% of the runs) for the seed generation, initialization, the wait for the spin histories, the flush and the result write.

**Power** ([`run_power.sh`](../experiments/v80/run_power.sh)). The card's sensors (`ami_tool sensors`, about two readings per second) while the image is idle (`e_idle0`–`e_idle2`) and while the host runs the RW configuration 700,000 times and the RS configuration 500,000 times back to back (`rw_load`, `rs_load`). `Total_Power`, the board input power, is averaged over the readings that start between 3 s after the host program starts and 3 s before it ends. Energy per run is the mean load power times the mean end-to-end time of a run in that phase. Because the sensor readings run beside the host loop and slow it, this is an upper bound. Energy per solution multiplies it by the restart count of TTS(0.99). `power_summary.json` also holds a phase `resident_idle`, recorded before image e was programmed; it is not used in the paper.

**Run.**

```bash
BIN=$BUILD_DIR/build bash experiments/v80/run_timing.sh out/v80_timing
BIN=$BUILD_DIR/build bash experiments/v80/run_power.sh out/v80_power      # needs ami_tool
python3 experiments/v80/analyze_power.py out/v80_power
```

## Table VIII: scalability

**Area.** One group (16 spins, `hw/rtl/sbw_cluster.v`) is synthesized, placed and routed out of context with the 4.0 ns constraint of the image for G = 32, 63, 125, 250 and 500 ([`ooc_g.tcl`](../experiments/table8_scaling/ooc_g.tcl), [`run_ooc.sh`](../experiments/table8_scaling/run_ooc.sh); Vivado 2025.1, about 20 minutes). `parse_util.py` fits LUTs = a + b·G (a = 3,043, b = 38.8) and `parse_timing.py` extracts the worst setup slack (positive at every size).

**Time versus N.** Complete graphs with uniform ±1 weights, N = 1,000, 4,000 and 8,000 ([`instances/gen_complete.py`](../instances/gen_complete.py), seed 20261127 + N), and K<sub>2000</sub>. The schedule is that of the card with T and q scaled by √((N − 1)/1,999); only K is chosen per N on 256 tuning starts. The target is 99.0% (33,000/33,337) of a reference cut: the best known for K<sub>2000</sub>, otherwise the best of 256 runs of 200,000 cycles ([`run_nscale.py`](../experiments/table8_scaling/run_nscale.py)).

**Field latency.** K<sub>2000</sub> with latency L (L + 1 across the device regions) and history window 3L; the schedule of each L is chosen on 256 tuning starts from a grid around the card's schedule, extended while the choice lies on an edge ([`run_latency.py`](../experiments/table8_scaling/run_latency.py), [`run_latency2.py`](../experiments/table8_scaling/run_latency2.py)). L = 4, 8 and 16 give TTS(0.99) of 8,700, 18,652 and 48,285 cycles.

**Run.**

```bash
bash experiments/table8_scaling/run.sh               # time versus N and L
AREA=1 bash experiments/table8_scaling/run.sh        # also the out-of-context runs (Vivado in PATH)
```

Cost: about 50 core-hours for N (most of it for the reference runs of K<sub>8000</sub>), about 200 core-hours for the latency searches, and 20 minutes of Vivado.

## Building the V80 image

Requirements: Vivado and Vitis 2025.1, the AVED repository (`hw/amd_v80_gen5x8_25.1`, `fw/AMC`, `sw/AMI`), the AMI library, and a Linux build host with about 64 GB of memory.

```bash
export XILINX_VIVADO=/path/to/Vivado/2025.1 XILINX_VITIS=/path/to/Vitis/2025.1
export AVED_ROOT=/path/to/AVED BUILD_DIR=/path/to/new/build_dir
python3 instances/fetch.py WK2000_1
bash hw/board/build_image.sh 250          # 3-7 h; image: $BUILD_DIR/build/sbw250fh1e/snowball_v80.pdi
bash hw/host/compile_hosts.sh $BUILD_DIR   # host programs in $BUILD_DIR/build
```

`build_image.sh` runs three steps (`STEPS="hls ooc board"`):

1. **HLS data mover:** C simulation, synthesis and C/RTL co-simulation of [`hw/hls/sbw_mover.cpp`](../hw/hls/sbw_mover.cpp).
2. **Out-of-context cluster netlist:** one cluster of 16 spins at 3.0 ns.
3. **Board image:**
   - AVED block design with the mover and the RTL core, with the 125 clusters filled from the netlist.
   - Floorplan [`pblocks_sbw.xdc`](../hw/board/pblocks_sbw.xdc), post-route physical optimization and the timing gates.
   - AMC firmware, the combined PDI and an image manifest (logic UUID, clock, file hashes).

The logic UUID of a new build differs from that of the paper's image (`fb94f6ebdeb603e6b4068a1f07bda418`), because it is derived from the synthesis checkpoint. Pass the new manifest to the session scripts with `MANIFEST=$BUILD_DIR/build/sbw250fh1e/image_manifest.json`. The card is programmed with AMI:

```bash
sudo ami_tool cfgmem_program -d 01:00.0 -t primary -p 1 -i $BUILD_DIR/build/sbw250fh1e/snowball_v80.pdi -y
```

[`data/v80/inputs.sha256`](../data/v80/inputs.sha256) lists the hashes of the sources of the paper's image and can be checked from the repository root with `sha256sum -c data/v80/inputs.sha256` (after fetching `WK2000_1.rud`).

## Verifying the hardware sources

```bash
bash model/validate.sh               # cycle-level model = formal reference model sbw_ref.hpp, bit for bit; calibration = card schedule
bash hw/sim/run_sim.sh quick         # RTL (Icarus Verilog): 25-group cases against the reference model, and a negative control
bash hw/sim/run_sim.sh all           # also the 125-group (2,000-spin) cases: several GB of memory, tens of minutes each
bash hw/sim/run_seedgen.sh 25        # on-card seed generator against the reference
bash hw/host/mock/run_mock_test.sh   # host programs against a software model of the card (no board needed)
```

## Known limits

- **Table VIII, L = 8 and 16.** The two latency searches cannot be replayed step by step. L = 16 was resumed after an interruption, and L = 8 started from a wider first grid that was not recorded; see [`experiments/table8_scaling/run.sh`](../experiments/table8_scaling/run.sh). [`holdout_latency.py`](../experiments/table8_scaling/holdout_latency.py) re-measures the stored selections of all three latencies on the held-out starts, which gives the reported rows exactly.
- **Tuning data.**
  - Tables IV and VIII: the stored summaries hold the selected configuration of each search and its held-out result, not the per-run data of the tuning grids. The scripts regenerate those grids.
  - Table VI: the tuning runs on the card are summarized in `selection.json`.
- **Machine dependence.** Tabu's cuts (Table III) depend on the platform, and all CPU times (Fig. 13) on the CPU. Power and host-side times (Table VII, Fig. 14) depend on the host and the card.
- **Port check.** `summarize.py --port-check` compares the C++ port of the ReAIM family with runs of the original Python implementation, which is not part of this repository.

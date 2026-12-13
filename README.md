# Snowball: A Scalable All-to-All Ising Machine with Dual-Mode Markov Chain Monte Carlo Spin Selection and Group-Parallel Spin Updates for Fast Combinatorial Optimization

Hardware sources, cycle-level model, experiment scripts and measured data for the evaluation and the applications of **Snowball** on an AMD Alveo V80 accelerator card. Table, figure and section numbers follow arXiv v3 of the paper.

By **Seungki Hong**<sup>1</sup>, **Kyeongwon Jeong**<sup>2</sup>, and **Taekwang Jang**<sup>1</sup><br>
<sup>1</sup> ETH Zurich, <sup>2</sup> Yonsei University

[![arXiv](https://img.shields.io/badge/arXiv-2601.21058-215CAF?logo=arxiv)](https://arxiv.org/abs/2601.21058)
[![Code](https://img.shields.io/badge/Code-GitHub-215CAF?logo=github)](https://github.com/skethz/Snowball)
[![Hardware](https://img.shields.io/badge/Hardware-AMD_Alveo_V80-215CAF)](#architecture)
[![Results](https://img.shields.io/badge/Results-Tables_2--7,_Figs._14--20-215CAF)](#results)
[![License](https://img.shields.io/badge/License-Apache_2.0-215CAF)](LICENSE)

> **Abstract:** Ising machines accelerate combinatorial optimization. To reduce time-to-solution, this work addresses hardware topology, spin selection and update algorithms, and coupling precision. *Snowball* is a digital, scalable, all-to-all coupled Ising machine that integrates dual-mode Markov chain Monte Carlo spin selection with group-parallel updates: each group of 16 spins applies at most one flip per cycle, and a history-dependent inertia suppresses flip-backs. Only the coupling logic grows faster than the number of spins, while flips per cycle grow linearly. Couplings wider than ±1 take one memory per bit plane and sign; on a cycle-level model, four planes reach within 1% of the best cut on a 2,000-spin complete graph with 8-bit Gaussian couplings. An AMD Alveo V80 prototype with ±1 couplings reaches the target cut of a 2,000-spin benchmark with probability 0.99 in **0.0384 ms**, **17.7×** below the simulated value reported for a state-of-the-art Ising machine. On two further configurations with zero couplings, external fields and bit planes, Snowball finds the exact frustration index of four gene regulatory networks and the best-known independent set of 29 of 30 market graphs, and phases haplotypes without error in the MHC region and with 0.545% misphased SNPs on chromosome 22.

<p align="center">
  <img src="figures/speedup.png" width="760" alt="TTS(0.99) speedup over Neal on the K2000 Max-Cut instance">
</p>

*Fig. 1: Speedup in TTS(0.99) achieved by state-of-the-art Ising machines relative to the Neal baseline (17,693 ms, Table 3) on a K<sub>2000</sub> Max-Cut instance. Snowball: measured on the V80 in its roulette-wheel (RW) and random-scan (RS) modes; the other machines: published values.*

## <a name="applications"></a> 🧬 Applications

<p align="center">
  <img src="figures/applications.png" width="980" alt="Three applications on the V80: gene regulatory networks, market graphs and haplotype phasing">
</p>

*Fig. 20: Three applications on the V80. Left: the problem in a small made-up example. Middle: the same example on the Ising machine in its best state (numbers: couplings J; black: spin up, grey: spin down). Right: measured times; each headline is the other solver's time divided by Snowball's host-inclusive time, rounded down. All times exclude loading the problem onto the card. (a) Genes activate or inhibit each other. Every gene gets one of two states so that as few of these relations as possible are violated; in the example, one always is (dashed). SA: simulated annealing on 144 cores. (b) An edge joins two stocks whose prices move together. Wanted is the largest set of stocks without an edge between them (black). Right: one graph of 1,415–1,452 stocks per year-end; the cross marks the graph on which Snowball misses the best-known size by one stock. On most smaller graphs, a simple heuristic is faster than Snowball. (c) Every person has two copies of each chromosome, which differ at single letters (SNPs). Reads are pieces of one copy; the task is to sort all letters into the two copies. Right: time of the optimization step and SNPs on the wrong copy (errors) for two genome regions; Snowball's errors on chr22 are the mean of five repeats (79–436).*

Two further configurations of Snowball solve three problems from biology and finance. On four gene regulatory networks, Snowball finds the exact frustration index, up to 2.6× faster than simulated annealing on 144 cores, though not on the smallest network. On market graphs, it reaches the best-known independent set of 29 of 30 graphs, on nine of the ten largest with a TTS(0.99) of 3.50–185 ms against 1,225–3,345 ms for KaMIS, which solves all 30. On DNA, its optimization step is 3.8× (MHC) and 6.5× (chr22) faster than that of QHap on a GPU, without an error on the MHC and with 160 instead of 115 misphased SNPs on chr22.

The guide in [`applications/`](applications/README.md) has the code, the data of Tables 4, 5 and 7 and the commands for every experiment of Section 6; Table 6 rests on licensed market data, which are not in this repository.

## 📑 Contents

1. [Applications](#applications)
2. [Environment](#environment)
3. [Installation](#installation)
4. [Repository Layout](#repository-layout)
5. [Benchmark Instances](#benchmark-instances)
6. [Reproducing the Evaluation](#reproducing-the-evaluation)
7. [Results](#results)
8. [Algorithm](#algorithm)
9. [Architecture](#architecture)
10. [Reproducibility](#reproducibility)
11. [Citation](#citation)
12. [License](#license)

## <a name="environment"></a> 📢 Environment

- **Tables and figures from the stored data:** Python 3.8 or later; the tables need only the standard library, the figures need matplotlib.
- **Software experiments** (Table 2, Figs. 15 and 16, the time part of Fig. 19): Linux, a C++17 compiler (the paper used g++ 13.3.0 with `-O3`), Python 3.12 with the packages in [requirements.txt](requirements.txt). Table 2 ran on one core of an NVIDIA Grace CPU (Arm Neoverse V2); the other experiments ran on multi-core Linux servers. Their results do not depend on the number of threads.
- **Hardware** (Table 3, Figs. 17 and 18, the area part of Fig. 19): AMD Alveo V80 (part xcv80-lsva4737-2MHP-e-S) in an x86 host with Ubuntu 24.04, Vivado and Vitis 2025.1, the [AVED](https://github.com/Xilinx/AVED) shell `amd_v80_gen5x8_25.1` with its management interface AMI (`ami_tool`, `libami.a`), and Icarus Verilog 12 or later for the RTL simulation.

## <a name="installation"></a> ⚙️ Installation

```bash
git clone https://github.com/skethz/Snowball.git
cd Snowball

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

make -C model            # cycle-level model: model/snowball_model
make -C baselines        # ReAIM-family algorithms of Table 2: baselines/reaim_mcp
python3 instances/fetch.py        # Gset graphs and the K2000 instance (WK2000_1.rud), SHA-256 checked
bash instances/generate.sh        # synthetic instances of Figs. 16 and 19, SHA-256 checked
```

The tables and figures can be regenerated from [`data/`](data/) without any of the build steps.

## <a name="repository-layout"></a> 🗂️ Repository Layout

| Path | Content |
| --- | --- |
| [`model/`](model/) | Cycle-level model of the engine (`snowball_model.cpp`, one source for Table 2 and Figs. 15, 16 and 19) and the formal reference model of the V80 hardware (`sbw_ref.hpp`), with a bit-exact cross-check (`validate.sh`) |
| [`baselines/`](baselines/) | C++ port of the ReAIM-family algorithms (SFG, MFG, SFA, MFA, ASF, AMF, ASA) of Table 2; Neal and Tabu come from `dwave-neal` and `dwave-samplers` |
| [`instances/`](instances/) | Download and generation scripts for every benchmark instance, with SHA-256 lists |
| [`experiments/`](experiments/) | One folder per experiment with a `run.sh` that holds the exact commands of the paper: `gset` (Table 2, Fig. 14), `ablation` (Fig. 15), `precision` (Fig. 16), `v80` (Table 3, Figs. 17 and 18), `scaling` (Fig. 19) |
| [`hw/`](hw/) | V80 image: RTL core (`rtl/`), HLS data mover (`hls/`), host programs and a software model of the card (`host/`), build flow (`board/`), RTL simulation (`sim/`) |
| [`data/`](data/) | The measured data behind every number of Tables 2 and 3 and Figs. 14–19, in folders named as in `experiments/` |
| [`tools/`](tools/) | `tables.py`: Tables 2 and 3 and the values of Figs. 15, 16, 18 and 19; `figures.py`: Figs. 14 and 17; both from `data/` |
| [`tests/`](tests/) | Checks that the regenerated tables, figures and summaries equal the published ones |
| [`applications/`](applications/README.md) | Section 6: genes, stocks and DNA on two further configurations, with their own hardware sources, model, data, tables and tests |
| [`docs/reproduction.md`](docs/reproduction.md) | Protocols, commands, run IDs, costs and output formats of every experiment |

## <a name="benchmark-instances"></a> 🧩 Benchmark Instances

| Instance | Used in | Source |
| --- | --- | --- |
| G6, G61, G18, G64, G11, G62 | Tables 1 and 2 | [Gset](https://web.stanford.edu/~yyye/yyye/Gset/) (Stanford) |
| G7, G12, G19 | Table 2 (choice of the Snowball setting) | Gset |
| K<sub>2000</sub> (`WK2000_1.rud`, ±1 weights) | Tables 1 and 3, Figs. 15, 17, 18 and 19 | [hariby/SA-complete-graph](https://github.com/hariby/SA-complete-graph) (pinned commit) |
| K<sub>1000</sub>, K<sub>4000</sub>, K<sub>8000</sub> (±1 weights) | Fig. 19 | `instances/gen_complete.py`, seed 20261127 + N |
| K<sub>2000</sub> with 8-bit Gaussian couplings and its bit-plane reductions | Fig. 16 | `instances/gen_precision.py`, seed 20261127 |

Instance files are not stored in the repository; [`instances/fetch.py`](instances/fetch.py) and [`instances/generate.sh`](instances/generate.sh) create them and check them against [`instances/SHA256SUMS`](instances/SHA256SUMS).

## <a name="reproducing-the-evaluation"></a> 🔧 Reproducing the Evaluation

Every table and figure of the evaluation can be regenerated from the stored data in about a second:

```bash
python3 tools/tables.py              # Tables 2, 3 and the values of Figs. 15, 16, 18, 19 (or: tools/tables.py comparison hardware)
python3 tools/figures.py             # results/gset_runtime.pdf (Fig. 14), results/launch_time.pdf (Fig. 17)
```

`tools/figures.py` draws Figs. 14 and 17 from the same data as the paper and prints the launch-time values stated with Fig. 17. To repeat the measurements themselves, run the script of each item in [`experiments/`](experiments/); the stored data of each item are in the folder of the same name in [`data/`](data/) (`gset`, `ablation`, `precision`, `v80`, `scaling`).

| Item | Script in `experiments/` | Cost |
| --- | --- | --- |
| Table 2, Fig. 14: Gset at 4,096 steps | [`gset/run.sh`](experiments/gset/run.sh) | ~4 min, one core |
| Fig. 15: ablation | [`ablation/run.sh`](experiments/ablation/run.sh) | ~400 core-h |
| Fig. 16: coupling precision | [`precision/run.sh`](experiments/precision/run.sh) | ~4 core-h |
| Table 3: TTS(0.99) on the V80 | [`v80/run_holdout.sh`](experiments/v80/run_holdout.sh) | minutes on the card |
| Figs. 17 and 18: time and power | [`v80/run_timing.sh`](experiments/v80/run_timing.sh), [`v80/run_power.sh`](experiments/v80/run_power.sh) | minutes on the card |
| Fig. 19: scaling | [`scaling/run.sh`](experiments/scaling/run.sh) | ~250 core-h, 20 min of Vivado |

The V80 experiments need the board image: [`hw/board/build_image.sh`](hw/board/build_image.sh) builds it (3–7 h), [`hw/host/compile_hosts.sh`](hw/host/compile_hosts.sh) compiles the host programs, and the session scripts in [`experiments/v80/`](experiments/v80/) check the logic UUID of the resident image before they run. The [reproduction guide](docs/reproduction.md) gives the protocol of every experiment (run IDs, schedules, selection rules), the full commands and the output formats.

## <a name="results"></a> 📈 Results

Output of `python3 tools/tables.py`, identical to the paper: Tables 2 and 3, and the values that Figs. 15, 16, 18 and 19 plot (Table 2 with rows and columns swapped, Table 3 with Snowball's unrounded values). Tables 4 to 7 of the applications: `python3 applications/tools/tables.py`.

**Table 2: Best signed cut of 20 runs on Gset (higher is better), all algorithms at 4,096 steps that each evaluate every spin once.**

| Algorithm | G6 | G61 | G18 | G64 | G11 | G62 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| SFG | 2142 | 2512 | 902 | 4773 | 160 | 632 |
| MFG | 2162 | 4397 | 941 | 7850 | 168 | 832 |
| SFA | 2116 | 4773 | 935 | 4955 | 556 | 4220 |
| MFA | 2176 | 5554 | 972 | 6745 | 562 | 4712 |
| ASF | 2130 | 4741 | 934 | 4832 | 552 | 4234 |
| AMF | 2175 | 5535 | 975 | 6826 | 562 | 4712 |
| ASA | 1906 | 4311 | 671 | 3380 | 550 | 4636 |
| Neal | 2178 | 5768 | 988 | 8672 | 564 | 4832 |
| Tabu | 2172 | 5220 | 934 | 8047 | 556 | 4474 |
| **RW** | 2175 | 5698 | 984 | 8604 | 560 | 4784 |
| **RS** | 2176 | 5715 | 986 | 8604 | 558 | 4786 |

<p align="center">
  <img src="figures/ablation.png" width="900" alt="Ablation on K2000: TTS(0.99) and success probability for three update rules and three inertia rules">
</p>

*Fig. 15: Ablation on the K<sub>2000</sub> Max-Cut instance (roulette-wheel mode; cycle-level model of the engine at 250 MHz; schedule selected on 256 tuning starts; 1,024 held-out runs per variant). Left: TTS(0.99) with 95% intervals; right: success probability per run P<sub>a</sub>.*

Values of Fig. 15 (times in ms):

| Flips per cycle | Inertia | K | P<sub>a</sub> | t<sub>a</sub> | TTS(0.99) | 95% CI |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| One | none | 560,000 | 0.873 | 2.24 | 5.00 | 4.62–5.42 |
| | constant | 784,000 | 0.974 | 3.14 | 3.97 | 3.57–4.42 |
| | history | 400,000 | 0.893 | 1.60 | 3.31 | 3.05–3.59 |
| All | none | 7,500 | 0.698 | 0.0317 | 0.122 | 0.113–0.132 |
| | constant | 7,500 | 0.925 | 0.0317 | 0.0565 | 0.0519–0.0616 |
| | history | 5,400 | 0.909 | 0.0233 | 0.0448 | 0.0413–0.0487 |
| One per group | none | 19,600 | 0.806 | 0.0801 | 0.225 | 0.209–0.244 |
| | constant | 14,000 | 0.941 | 0.0577 | 0.0937 | 0.0858–0.103 |
| | **history** | **7,000** | **0.980** | **0.0297** | **0.0348** | 0.0310–0.0391 |

<p align="center">
  <img src="figures/precision.png" width="900" alt="Effect of coupling precision: mean cut, success probability and TTS(0.99) per number of bit planes">
</p>

*Fig. 16: Effect of coupling precision (cycle-level model, K = 7,000 cycles, 8-bit Gaussian couplings, 1,024 held-out runs per row). Rows: couplings reduced to ±1 by sign, as in the K<sub>2000</sub> image, or to B bit planes per sign, with m = 2B coupling memories per coupler. Mean cut in % of the best cut of all runs; P<sub>a</sub> and TTS(0.99) for a cut within 1% of it. With no run within 1%, TTS(0.99) is unbounded.*

Values of Fig. 16 (times in ms):

| Planes per sign | Memories | Mean cut [%] | P<sub>a</sub> | TTS(0.99) | 95% CI |
| --- | ---: | ---: | ---: | ---: | ---: |
| ±1 (V80) | 1 | 78.09 | 0.000 | ∞ | 38.0–∞ |
| 1 | 2 | 89.07 | 0.000 | ∞ | 38.0–∞ |
| 2 | 4 | 96.95 | 0.000 | ∞ | 38.0–∞ |
| 3 | 6 | 98.80 | 0.271 | 0.432 | 0.384–0.489 |
| 4 | 8 | 99.37 | 0.875 | 0.0659 | 0.0609–0.0714 |
| 7 (8-bit) | 14 | 99.44 | 0.915 | 0.0556 | 0.0511–0.0605 |

**Table 3: Comparison of TTS(0.99) on the K<sub>2000</sub> Max-Cut instance (target cut 33,000).**

| Ising machine | Hardware | t<sub>a</sub> [ms] | P<sub>a</sub>(t<sub>a</sub>) | TTS(0.99) [ms] |
| --- | --- | ---: | ---: | ---: |
| Neal | CPU | 4610 / 5646 | 0.38 / 0.77 | 44413 / 17693 |
| CIM | Optics | 5 | 0.02 | 1139.74 |
| SB | FPGA | 0.5 | 0.04 | 56.14 |
| STATICA<sup>†</sup> | ASIC | 0.13 / 0.48 | 0.07 / 0.77 | 8.23 / 1.5 |
| ReAIM<sup>‡</sup> | ASIC | 0.15 / 0.23 | 0.47 / 0.8 | 1.11 / 0.68 |
| **Snowball RW** | **FPGA (V80)** | **0.0297** | **0.972** | **0.0384** (0.0346–0.0427) |
| **Snowball RS** | **FPGA (V80)** | **0.0417** | **0.978** | **0.0506** (0.0453–0.0566) |

<sup>†</sup> 2K-spin STATICA simulator. <sup>‡</sup> ReAIM simulator. Values other than Snowball's are taken from the respective publications. Snowball: AMD Alveo V80 at 250 MHz; RW with K = 7,000 cycles, RS with K = 10,000 cycles and M = 8 proposals per group and cycle; 1,024 held-out runs per mode, each checked bit for bit against the software model; 95% Clopper–Pearson intervals in brackets. The paper's table rounds Snowball's values to two decimals and lists the machines in columns.

<p align="center">
  <img src="figures/hardware.png" width="900" alt="Snowball on the V80: time per run, TTS(0.99), board power and energy per mode">
</p>

*Fig. 18: Snowball on the AMD Alveo V80 (XCV80, 250 MHz): measured time, power and energy per mode. RW tests all 16 spins of a group in every cycle and runs K = 7,000 cycles; RS tests M = 8 and runs K = 10,000 cycles. Left: time per run and TTS(0.99), end to end and on the device; middle: board power, idle and while each mode runs back to back; right: upper bounds of the energy per run and per solution with probability 0.99.*

Values of Fig. 18:

| | RW | RS |
| --- | ---: | ---: |
| Spins tested per group and cycle | 16 | 8 |
| Run length K [cycles] | 7,000 | 10,000 |
| Run time, device / end to end [ms] | 0.0297 / 0.0418 | 0.0417 / 0.0545 |
| TTS(0.99), device / end to end [ms] | 0.0384 / 0.0540 | 0.0506 / 0.0661 |
| Board power, idle / running [W] | 43.3 / 58.8 | 43.3 / 58.4 |
| Energy per run [mJ] | ≤ 3.78 | ≤ 4.75 |
| Energy per solution, TTS(0.99) [mJ] | ≤ 4.88 | ≤ 5.77 |

<p align="center">
  <img src="figures/scaling.png" width="900" alt="Scaling with the number of spins: LUTs, TTS(0.99) in cycles and flips per cycle">
</p>

*Fig. 19: Scaling with the number of spins N (63, 125, 250 and 500 groups). Left: LUTs of one group out of context after routing, and of the engine (G groups). Middle: TTS(0.99) in cycles on the cycle-level model, 1,024 held-out runs per size, with 95% intervals. Right: flips applied per cycle.*

Values of Fig. 19 (area: one group out of context after routing; time: cycle-level model, in cycles):

| N | G | LUTs per group | Engine LUTs [M] | K | P<sub>a</sub> | TTS(0.99) [cycles] | 95% CI | Flips per cycle |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 63 | 5,475 | 0.34 | 3,500 | 0.661 | 16,749 | 15,471–18,169 | 21.5 |
| 2,000 | 125 | 7,807 | 0.98 | 7,000 | 0.972 | 9,607 | 8,645–10,673 | 42.8 |
| 4,000 | 250 | 12,675 | 3.17 | 3,500 | 0.980 | 4,605 | 4,096–5,169 | 82.7 |
| 8,000 | 500 | 22,484 | 11.24 | 3,500 | 0.966 | 5,368 | 4,855–5,937 | 166.0 |

## <a name="algorithm"></a> 📐 Algorithm

<p align="center">
  <img src="figures/group_parallel.png" width="520" alt="Group-parallel spin selection in one clock cycle, roulette-wheel and random-scan modes">
</p>

*Fig. 11: Group-parallel spin selection in one clock cycle. Top: the G groups of 16 consecutive spins select at the same time, and each flips at most one spin. Bottom: one group in the two modes, with the same acceptances and the same random offset o. (a) Roulette-wheel mode (RW): all 16 spins are tested, and the first accepting spin at or cyclically after s<sub>o</sub> flips. (b) Random-scan mode (RS) with M = 4 and stride d = 3: only the proposals k<sub>j</sub> = (o + j·d) mod 16 are tested, in this order, and the first accepting one flips.*

In every cycle each spin decides whether it would accept a flip: it compares s<sub>i</sub>u<sub>i</sub> (spin times local field) with a threshold drawn from 16 random bits, the annealing temperature T<sub>k</sub> and an inertia q<sub>i</sub>. The inertia is larger for a spin that changed within the last D cycles, which suppresses the flip-backs of coupled spins that flip in the same cycle on fields that do not yet show each other's flips. Each group then applies at most one of its accepting spins, so up to G = N/16 flips are applied per cycle. The cycle-level model [`model/snowball_model.cpp`](model/snowball_model.cpp) documents the update rule exactly, and [`model/sbw_ref.hpp`](model/sbw_ref.hpp) is the formal reference model that the RTL, the host programs and the card are checked against.

## <a name="architecture"></a> 🏗️ Architecture

<p align="center">
  <img src="figures/architecture.png" width="980" alt="Snowball on the AMD Alveo V80: floorplan, resources after routing and the four-stage feedback loop">
</p>

*Fig. 12: Snowball on the AMD Alveo V80. (a) Floorplan: the 125 groups occupy two device regions (SLRs); the host writes the graph and the schedule once into HBM over PCIe, a data mover streams them into the core, and each run receives only a 64-bit identifier, from which the card generates the seeds of its random generators. The bars give the share of each resource of the device that the image uses after routing, split by block, with the total count. (b) One trip around the feedback loop, one register stage per clock cycle: group selection, distribution of the 125 flip addresses to all 2,000 spins, coupling-memory read and population count, field update and comparison. A flip of cycle t reaches the decisions of cycle t+4 (t+5 across the SLRs).*

The RTL of the core is in [`hw/rtl/`](hw/rtl/) (`sbw_core.v`, `sbw_cluster.v` for one group of 16 spins, `sbw_top.v`), the HLS data mover in [`hw/hls/`](hw/hls/), and the AVED-based build flow in [`hw/board/`](hw/board/). The image of the paper runs at 250 MHz (logic UUID `fb94f6ebdeb603e6b4068a1f07bda418`); [`data/v80/image_manifest.json`](data/v80/image_manifest.json) records its clock and file hashes, and [`data/v80/inputs.sha256`](data/v80/inputs.sha256) the hashes of the sources it was built from. Source comments call the group-parallel engine *Snowball-W*.

## <a name="reproducibility"></a> ✅ Reproducibility

The [reproduction guide](docs/reproduction.md) covers the protocol, commands, run IDs and output format of every experiment, the board flow and the known limits of reproduction. The checks below run on the stored data:

```bash
python -m unittest discover -s tests -v
python -m unittest discover -s applications/tests -v        # the applications, Tables 4, 5 and 7
```

The tests of the first command regenerate Tables 2 and 3, the values of Figs. 15, 16, 18 and 19, the values stated in the text and Figs. 14 and 17 and compare them with the paper; they rebuild every stored summary (Table 2, Figs. 15, 16, 18 and 19) byte for byte from the raw data next to it; and, once `instances/WK2000_1.rud` has been fetched, they run the cycle-level model on held-out run IDs of the card and compare cut and flip count per run with the V80 measurements of Table 3. Further checks of the hardware sources:

```bash
bash model/validate.sh               # model against the formal reference model, bit for bit (~30 s)
bash hw/sim/run_sim.sh quick         # RTL against the reference model (Icarus Verilog)
bash hw/host/mock/run_mock_test.sh   # host programs against a software model of the card
```

The cuts, success counts and flip counts of every experiment are deterministic functions of the run IDs and do not depend on the machine or the number of threads; the only exception is Tabu in Table 2, whose library builds differ between platforms. CPU times (Fig. 14) depend on the machine.

## <a name="citation"></a> 📚 Citation

```bibtex
@misc{hong2026snowball,
  title = {Snowball: A Scalable All-to-All Ising Machine with Dual-Mode Markov Chain Monte Carlo Spin Selection and Group-Parallel Spin Updates for Fast Combinatorial Optimization},
  author = {Seungki Hong and Kyeongwon Jeong and Taekwang Jang},
  year = {2026},
  eprint = {2601.21058},
  archivePrefix = {arXiv},
  primaryClass = {cs.LG},
  url = {https://arxiv.org/abs/2601.21058}
}
```

## <a name="license"></a> ⚖️ License

Copyright 2026 The Snowball authors. This repository is released under the [Apache License 2.0](LICENSE).

The build flow calls the [AVED](https://github.com/Xilinx/AVED) shell, its AMI library and the Vivado and Vitis tools; they come from AMD under their own licenses and are not part of the repository. Two kinds of files are output of these tools: the reports in [`data/v80/util/`](data/v80/util/) and [`data/scaling/ooc/`](data/scaling/ooc/) keep the notices that Vivado writes into them, and [`hw/host/mock/xsca_v80_hw.h`](hw/host/mock/xsca_v80_hw.h) repeats the register map that Vitis HLS generates for the data mover. The headers `ami*.h` in [`hw/host/mock/`](hw/host/mock/) only declare the calls of the AMI interface that the software model of the card answers. Benchmark instances, the data sets of the applications and all other solvers are downloaded from their sources and stay under the terms given there.

# Snowball on Genes, Stocks and DNA

Code and measured data of Section 6 (Applications) of the extended version of the paper: three problems from biology and finance on two further configurations of Snowball for the AMD Alveo V80. Tables 4, 5 and 7 can be printed from the stored data in a second, the experiments can be repeated on the cycle-level model without a card, and the hardware can be built from source.

- [Contents](#contents)
- [The three problems](#the-three-problems)
- [Regenerating Tables 4, 5 and 7](#regenerating-tables-4-5-and-7)
- [Installation](#installation)
- [Data sets](#data-sets)
- [Genes: Table 5](#genes-table-5)
- [Stocks: Table 6](#stocks-table-6)
- [DNA: Table 7](#dna-table-7)
- [Card: Table 4 and the runs of Snowball](#card-table-4-and-the-runs-of-snowball)
- [Costs](#costs)
- [How the settings were chosen](#how-the-settings-were-chosen)
- [Checks](#checks)
- [Limits](#limits)

All commands below run in `applications/` unless stated otherwise.

## Contents

| Path | Content |
| --- | --- |
| [`data/`](data/) | Measured data behind Tables 4, 5 and 7 and the numbers in the text: `hardware.json`, `genes.json`, `haplotypes.json`; each starts with a description of its fields. `runs.json` holds 16 runs of six problems on the card, for the tests |
| [`tools/tables.py`](tools/tables.py) | Tables 4, 5 and 7 and the numbers of the text from `data/`, standard library only |
| [`settings/`](settings/) | The settings of the paper, one file per application: schedules, run lengths, copies, window size, options of the other solvers, and what they were chosen on |
| [`genes/`](genes/), [`stocks/`](stocks/), [`haplotypes/`](haplotypes/) | Per application: the Ising form, Snowball's experiment (`snowball.py`), the repair or joining step, and the other solvers |
| [`common/`](common/) | Python wrapper of the cycle-level model (`engine.py`), runs on the card (`card.py`), run IDs, TTS(0.99) |
| [`model/`](model/) | Cycle-level model with external fields and bit planes, as a program and as a library, and its check against the reference model of the K<sub>2000</sub> image |
| [`hw/`](hw/) | RTL of both configurations (`rtl/`), host program with a software model of the card (`host/`), build flow (`board/`), RTL simulation (`sim/`). The HLS data mover, the PCIe access and most of the build flow are those of [`../hw/`](../hw/) |
| [`tests/`](tests/) | Checks of the tables, the model, the Ising forms and the helpers |

## The three problems

Snowball minimizes H = − Σ<sub>i&lt;j</sub> J<sub>ij</sub> s<sub>i</sub> s<sub>j</sub> − Σ<sub>i</sub> h<sub>i</sub> s<sub>i</sub> over spins s<sub>i</sub> = ±1. The code stores w = −J and hf = −h.

**Genes: frustration index.** The nodes of a signed graph are genes, its edges activation (+1) or inhibition (−1). Every gene gets one of two states, and an edge is violated if it is activating and its genes differ, or inhibiting and they are equal. Wanted is the smallest number L of violated edges. A spin is the state of a gene, J<sub>ij</sub> is the sign of the edge, there are no fields, and L = (m + min H) / 2 for m edges. A run anneals as many copies of a small network as fit and succeeds if one of them reaches L.

**Stocks: maximum independent set.** An edge joins two stocks whose daily returns have a correlation of at least 0.25 over three years. Wanted is the largest set of stocks without an edge between them. A spin is up if its stock is in the set, with J<sub>ij</sub> = −1 on every edge and h<sub>i</sub> = 1 − d<sub>i</sub> for a stock with d<sub>i</sub> edges: a stock in the set lowers H by 2, an edge inside the set raises it by 4. A run that still has such an edge is repaired by dropping stocks; none of the 30,720 runs on the card needed it.

**DNA: haplotype phasing.** A person has two copies of every chromosome that differ at single letters (SNPs), and sequencing reads show which letters lie on the same copy. Wanted is the assignment of the letters to the copies that fits most of the reads. This keeps the form of [QHap](https://github.com/Zr1311/QHap), a Max-Cut with one spin per SNP whose couplings add up the evidence of the reads, without fields. The SNPs are cut into windows of 688, the couplings of a window are rounded to at most ±63, and further small problems join the windows ([`haplotypes/phasing.py`](haplotypes/phasing.py)).

## Regenerating Tables 4, 5 and 7

```bash
python3 tools/tables.py              # Tables 4, 5 and 7 and the numbers of the notes and the text
python3 tools/tables.py 5 text       # only some of them
```

Measured values have three significant digits; ratios are cut off, not rounded up. All times exclude loading the problem onto the card. TTS(0.99) is the time until repeated runs have found the wanted solution with probability 0.99: the time of a run times ln 0.01 / ln(1 − p), at least one run.

| Table | Data | Computed from |
| --- | --- | --- |
| 4 | `hardware.json` | resources and clock of the routed design; cycles and board power measured on the card |
| 5 | `genes.json` | success counts of 1,024 runs per network, number of copies and run length; time per run on the device and host-inclusive; success counts and time per run of simulated annealing; ten proof times of HiGHS |
| 7 | `haplotypes.json` | five repeats of Snowball; median time and mean errors of five repeats of the other tools |

Table 6 is in the paper only, because its graphs come from licensed prices ([Data sets](#data-sets)). The run-level data of the paper (spins of every run) are not stored, because they are large and the model reproduces them from the run IDs.

## Installation

```bash
python3 -m venv .venv && source .venv/bin/activate      # Python 3.10 or later
pip install -r requirements.txt                         # or only what an application needs, see the comments there
make -C model                                           # cycle-level model (C++17)
make -C stocks/native                                   # reductions and local search of the heuristic
```

`numpy` and the model are enough for Snowball on genes and stocks. The paper used Python 3.12, g++ 13.3.0, and the versions in [`requirements.txt`](requirements.txt).

## Data sets

None of the data sets is part of this repository. Each has its own terms.

**Gene networks.** S. Aref, A. Mason, M. C. Wilson, *Balance and frustration in signed networks (2018) – research data*, [doi:10.6084/m9.figshare.5700832](https://doi.org/10.6084/m9.figshare.5700832), one ZIP file of 2,106,813 bytes:

```bash
curl -L -o networks.zip https://ndownloader.figshare.com/files/21172485
python3 -m genes.networks networks.zip        # checks the MD5 sum, writes the four networks to networks/
```

**Market graphs.** The daily prices come from LSEG Workspace under an academic license that does not allow us to pass them on. The graphs derive from them, so neither the prices, nor the graphs, nor a list of stocks, nor the results per graph are here. With returns of your own (a CSV file with the columns `id,date,ret,mktcap`, described in [`stocks/graph.py`](stocks/graph.py)):

```bash
python3 -m stocks.graph returns_2024.csv.gz --date 2024-12-31        # graphs/top100_2024.graph, top500_2024.graph, top1500_2024.graph
python3 -m stocks.graph --random 1500 --edges 0.3                    # or a made-up graph, to try the solvers
```

**DNA.** Reads, SNPs and true phasing of HG002 on the reference CHM13v2.0, as released with QHap (Apache-2.0):

```bash
git clone https://github.com/Zr1311/QHap
git -C QHap checkout d6648df60e6ddce391b1a0f804ca15d3fca0c2bd
export QHAP_DIR=$PWD/QHap
```

The clone already holds the SNPs, the fragments and the true phasing of both regions, which is all that Snowball, QHap and HapCUT2 need. The aligned reads are needed only for WhatsHap, for the steps around the solver and for choosing the settings again:

| File | Source | Size [bytes] | SHA-256 |
| --- | --- | ---: | --- |
| `chr6.bam` | `demo/download_chr6.py` of QHap | 3,189,874,315 | `2e7e780985418eefcdafa00e2c4e35f768b00363cf8f963a0562e042e187baba` |
| `chr6.bam.bai` | the same | 1,469,760 | `304ec7c91324a9dd50d64350e10d05c788aefa8b12795ad13181845338b5973e` |
| `chr22.bam` | `data/download.py HiFi chr22` of QHap | 833,121,649 | `ab2a819e6d2aefcd8b6e579122648b4229e85b0aca46ecd29f4cfa5a4568a972` |
| `chr22.bam.bai` | the same | 392,296 | `c2c7cb81e8eaeadbc64eddd061285f2a356f6b1d0317240ab4ddd30618f69548` |
| `chm13v2.0.fa.gz` (only for the second setting of HapCUT2 and WhatsHap) | [T2T-CHM13v2.0](https://s3-us-west-2.amazonaws.com/human-pangenomics/T2T/CHM13/assemblies/analysis_set/chm13v2.0.fa.gz) | 981,185,361 | `f274b0ee8bc1bca18d231d0eb80d764650d7f02d1fe07c43819e21168224304d` |

## Genes: Table 5

```bash
python3 -m genes.snowball            # Snowball on the model at the settings of Table 5; --all: every run length and number of copies
python3 -m genes.highs --jobs 4      # HiGHS: ten random seeds per network, time to the proof of optimality
python3 -m genes.sa success --jobs 8 # simulated annealing: 1,024 runs per network and number of sweeps
python3 -m genes.sa timing           # its time per run while 144 processes run, one per core (--processes P)
python3 -m genes.sa tts results/genes_sa_success.json results/genes_sa_time.json
```

Without `--host`, `genes.snowball` runs the model and prints the TTS(0.99) on the device, (K + 401) cycles at 225 MHz per run. The success counts are those of the card. The Ising problem and the number of wanted runs are the same for simulated annealing (dwave-samplers, default schedule). On P cores that anneal independently it needs t max(1, R / P) with the time t per run and the number R of runs to reach L with probability 0.99; the table takes its best number of sweeps per network.

## Stocks: Table 6

```bash
python3 -m stocks.highs graphs/*.graph --jobs 8                                        # proven sizes, at most one hour per graph
python3 -m stocks.kamis graphs/*.graph --sizes results/stocks_highs.json               # ten seeds of ReduMIS and OnlineMIS (KAMIS_BIN)
python3 -m stocks.heuristic graphs/*.graph                                             # reductions, greedy set, local search
python3 -m stocks.snowball graphs/*.graph --sizes results/stocks_kamis.json            # Snowball on the model
python3 -m stocks.sa graphs/*.graph --sizes results/stocks_kamis.json --jobs 8         # simulated annealing, success counts only
```

[KaMIS](https://github.com/KarlsruheMIS/KaMIS) (MIT license) is built from commit `2e4b3861b8063f05e8520434b97ce59e21ca49e7` as described in [`stocks/kamis.py`](stocks/kamis.py), which also states how its TTS(0.99) follows from ten seeds. The wanted size of a graph is the largest set that any solver finds; HiGHS proves it on 29 of the 30 graphs.

## DNA: Table 7

```bash
python3 -m haplotypes.snowball                                                         # Snowball on the model, five repeats per region
python3 -m haplotypes.tools qhap                                                       # QHap on a GPU (--device cpu: on one core)
python3 -m haplotypes.tools hapcut2 --bin HAPCUT2_DIR
python3 -m haplotypes.tools whatshap --bam chr6.bam,chr22.bam
python3 -m haplotypes.tools stages --bam chr6.bam,chr22.bam                            # QHap's steps around its solver
```

These call QHap's clone (`QHAP_DIR`) for the graph of the SNPs, for its post-processing, which is applied to Snowball's result as well, and for the count of the errors. [HapCUT2](https://github.com/vibansal/HapCUT2) is built from commit `9a10aba2a6782cd46327faf6a2271d41002c81b3`; WhatsHap is version 2.8. HapCUT2 and WhatsHap also ran with a second setting (`--reference`); the table takes the one with fewer errors, and `data/haplotypes.json` holds both. The text of the paper compares with unrounded windows that a modified copy of QHap's solver solved. That copy is not included, because this repository holds no code of others; its errors are in the data as `windows_unrounded`.

## Card: Table 4 and the runs of Snowball

**Simulation.** With Icarus Verilog 12 or later:

```bash
bash hw/sim/run_app_sim.sh quick     # RTL of both configurations with 8 groups, and three controls that must fail (two minutes)
bash hw/sim/run_app_sim.sh           # also with 96 and 43 groups (about 25 minutes)
bash hw/host/mock/run_mock_test.sh   # host program against a software model of the card
```

**Build.** As for the K<sub>2000</sub> image ([requirements](../docs/reproduction.md#building-the-v80-image)), one configuration at a time:

```bash
export XILINX_VIVADO=/path/to/Vivado/2025.1 XILINX_VITIS=/path/to/Vitis/2025.1
export AVED_ROOT=/path/to/AVED BUILD_DIR=/path/to/new/build_dir
CONFIG=1536 bash hw/board/build_image.sh 225        # genes and stocks; image: $BUILD_DIR/build/sbw225fh1_c1536/snowball_v80.pdi
CONFIG=688  bash hw/board/build_image.sh 200        # DNA (another BUILD_DIR)
bash hw/host/compile_hosts.sh $BUILD_DIR            # $BUILD_DIR/build/host_app and probe_uuid
```

The logic UUID of a new build differs from those of the paper in [`hw/host/images.json`](hw/host/images.json). Add it there with the geometry and clock of the build, and pass it with `--uuid`: the host program refuses a card whose image it does not know.

**Runs.** With the image on the card, the experiments of the three applications take the host program:

```bash
python3 -m genes.snowball      --host $BUILD_DIR/build/host_app --compare
python3 -m stocks.snowball graphs/*.graph --sizes results/stocks_kamis.json --host $BUILD_DIR/build/host_app
python3 -m haplotypes.snowball --host $BUILD_DIR/build/host_app
python3 hw/host/measure.py timing 1536 --host $BUILD_DIR/build/host_app      # Table 4: cycles of a run
python3 hw/host/measure.py power  1536 --host $BUILD_DIR/build/host_app      # Table 4: board power, idle and running
```

`--compare` also runs the model and stops if a run differs in its spins or flips. The *device* time of a run comes from the cycle counter of the card, the *host-inclusive* time from the host, from writing the run ID until the final spins are read.

## Costs

| Step | Cost |
| --- | --- |
| Tables from `data/`, tests | seconds |
| Genes on the model | 6 core-min for Table 5, 15 core-min with `--all` |
| Genes, HiGHS | seconds to an hour per run, 40 runs |
| Genes, simulated annealing | 25 core-min for the success counts |
| Stocks on the model | 0.2 to 0.3 s of one core per run, 1,024 runs per graph |
| Stocks, HiGHS | up to an hour per graph |
| Stocks, KaMIS | 60 s per run, 20 runs per graph |
| DNA on the model | 3 core-min (MHC) and 8 core-min (chr22) per repeat |
| DNA, other tools | seconds to minutes per run |
| Image of one configuration | about 3 h of Vivado and 64 GB of memory |
| Runs on the card | seconds to minutes per application |

The core times are those of a current desktop processor. The software times of the paper were measured on two NVIDIA Grace CPUs (Arm Neoverse V2, 144 cores in all), on one core except for simulated annealing; QHap ran on the GPU of a GH200. Snowball's host-inclusive times were measured on the x86 host of the card.

## How the settings were chosen

[`settings/`](settings/) states this per application. In short:

- **Genes.** The schedules were chosen on the same networks with shuffled signs (`python3 -m genes.tune`). The number of copies and the run length, and also the number of sweeps of simulated annealing, are the best ones on the four networks of Table 5 themselves.
- **Stocks.** The schedules were chosen on graphs that end in 2015, after a first evaluation on the 30 graphs of Table 6. The graphs of Table 6 were thus not unseen when the final settings were fixed. The choice needs the licensed returns, so its script is not here; the grid and the rule are in [`settings/stocks.json`](settings/stocks.json).
- **DNA.** The settings were chosen on chromosome 6 without the MHC (`python3 -m haplotypes.tune`), after a first evaluation on the MHC.

## Checks

From the root of the repository:

```bash
python -m unittest discover -s applications/tests -v
bash applications/model/validate.sh          # needs the graphs of instances/fetch.py
```

The tests compare Tables 4, 5 and 7 and the numbers of the text with the published ones, the model with 16 runs of the card per problem (spins, flips and energy), and the Ising forms with brute force on small made-up problems. They skip what is not installed: the four gene networks, HiGHS, pandas, scipy or PyTorch. QHap itself is not needed; a small stand-in with the same function names takes its place in one test.

## Limits

- **Market graphs.** Without the licensed returns, the numbers of Table 6 can be neither printed nor measured again. On other graphs the solvers run in the same way.
- **Size.** The 688-spin configuration is the only one with couplings of different strength, so larger problems of this kind must be cut into windows.
- **Chromosome 22.** The five repeats give 79 to 436 misphased SNPs, because one wrong decision turns a whole stretch around. The mean of the paper is 160.
- **No proof.** Snowball does not prove its results. HiGHS proves the frustration index of all four networks within seconds to an hour. On 17 of the 20 smaller market graphs (TOP100, TOP500), the heuristic finds the best-known size too, faster than the card.
- **Machine dependence.** Success counts, spins, flips and errors are deterministic functions of the run IDs. Times depend on the machine, and the errors of QHap on the GPU and the version of PyTorch.
- **Build.** After the images of the paper were built, only comments and names in the RTL and the paths of the build flow were changed. The RTL simulation and the host program were run again with the files of this folder, the Vivado build was not.

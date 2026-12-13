#!/usr/bin/env python3
"""Cycles of a run and board power of a configuration (Table 4), on the card. Run it in applications/.

usage: python3 hw/host/measure.py timing 1536|688 --host BUILD_DIR/build/host_app
       python3 hw/host/measure.py power  1536|688 --host BUILD_DIR/build/host_app [--ami-tool ami_tool] [--device 01:00.0]

The problem is random and fills the card: every second pair coupled, couplings +-1 and fields up to +-64 (1536), or couplings up to +-63
and fields up to +-4,032 (688). timing: 256 runs per run length K, the median of the device's cycles minus K. power: the board input
power (Total_Power of `ami_tool sensors`, one reading every 0.3 s) over 30 s idle, 60 s of runs without a pause and 20 s idle. The
idle power is the mean of the two idle phases, the running one leaves out the first and the last 3 s."""
import argparse
import re
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from common.card import Job, problem_params, run, write_problem  # noqa: E402
from common.engine import CONFIGS  # noqa: E402
from common.ids import RunIds  # noqa: E402
from common.instance import Instance  # noqa: E402

SCHEDULE = {"T0": 1.0, "T1": 0.1, "q": 0.3, "lam": 0.0, "mode": 1}
KS = {"1536": (256, 1024, 4096, 16384, 65536, 131072), "688": (1024, 8192, 32768)}
ID0 = {"1536": 990_210, "688": 990_310}
POWER = re.compile(r"^Total_Power\s*\|\s*([0-9.]+) W", re.M)


def random_problem(config: str, seed: int = 20261211) -> Instance:
    c = CONFIGS[config]
    n, rng, m = c.spins, np.random.default_rng(seed), 2**c.B - 1
    pair = np.triu(rng.random((n, n)) < 0.5, 1)
    sign = np.where(rng.random((n, n)) < 0.5, -1, 1)
    u = np.where(pair, sign if m == 1 else sign * rng.integers(1, m + 1, size=(n, n)), 0).astype(np.int16)
    return Instance("random", u + u.T, rng.integers(-64 * m, 64 * m + 1, size=n).astype(np.int32))


def timing(config: str, a) -> None:
    inst, c = random_problem(config), CONFIGS[config]
    jobs = [Job(f"K{K}", inst, {"K": K, **SCHEDULE}, RunIds(1, 1, ID0[config] + j), a.runs) for j, K in enumerate(KS[config])]
    res = run(jobs, config, host=a.host, uuid=a.uuid)
    fixed = []
    for K, j in zip(KS[config], jobs):
        r = res[j.name]
        fixed.append(r.cycles - K)
        print(f"K {K}: K + {r.cycles - K:g} cycles ({r.cycles / c.mhz:.2f} us), host {1e6 * r.host_s:.2f} us")
    print(f"cycles of a run: K + {statistics.mean(fixed):g} at {c.mhz:.0f} MHz")


def power(config: str, a) -> None:
    samples, stop = [], threading.Event()

    def sampler():
        while not stop.is_set():
            t = time.time()
            m = POWER.search(subprocess.run([a.ami_tool, "sensors", "-d", a.device], capture_output=True, text=True).stdout)
            if m:
                samples.append((t, float(m[1])))
            stop.wait(0.3)

    with tempfile.TemporaryDirectory() as d:
        p, ids = problem_params(Job("power", inst := random_problem(config), {"K": KS[config][-1], **SCHEDULE}, RunIds(1, 1, ID0[config] + 20), 256), config)
        write_problem(Path(d) / "power.prob", inst, p, ids, config)
        thread = threading.Thread(target=sampler)
        thread.start()
        try:
            t0 = time.time()
            time.sleep(a.seconds[0])
            t1 = time.time()
            subprocess.run([a.host, a.uuid or CONFIGS[config].uuid, d, "--loop-s", str(a.seconds[1])], check=True, stdout=subprocess.DEVNULL)
            t2 = time.time()
            time.sleep(a.seconds[2])
            t3 = time.time()
        finally:
            stop.set()
            thread.join()
    margin = min(3.0, a.seconds[1] / 4)
    mean = lambda lo, hi: statistics.mean(w for t, w in samples if lo <= t <= hi)  # noqa: E731
    print(f"idle {(mean(t0, t1) + mean(t2, t3)) / 2:.1f} W, running {mean(t1 + margin, t2 - margin):.1f} W ({len(samples)} readings)")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=["timing", "power"])
    p.add_argument("config", choices=list(CONFIGS))
    p.add_argument("--host", required=True)
    p.add_argument("--uuid")
    p.add_argument("--runs", type=int, default=256)
    p.add_argument("--ami-tool", default="ami_tool")
    p.add_argument("--device", default="01:00.0")
    p.add_argument("--seconds", type=float, nargs=3, default=[30, 60, 20], help="idle, running, idle")
    a = p.parse_args()
    {"timing": timing, "power": power}[a.what](a.config, a)


if __name__ == "__main__":
    main()

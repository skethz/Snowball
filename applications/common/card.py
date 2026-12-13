"""Runs of Ising problems on the card or on the cycle-level model, with the same run IDs and bit-identical results.

A Job is one problem with its settings. `run(jobs, config, host=...)` writes one problem file per job, calls host_app once for all of
them (one load per problem, then one launch per run ID) and reads the result files; `run(jobs, config)` without a host program runs
the cycle-level model at the geometry of the configuration instead. File layouts: hw/host/problem.hpp.

A problem is refused before anything runs if the configuration cannot hold it: more spins than 16 G, a coupling beyond 2^B - 1, a
row bound sum_j |w_ij| + |hf_i| + 1 beyond the field width, or a schedule outside the threshold tables."""
import argparse
import json
import os
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from common.engine import CONFIGS, NST, EngineParams, field_width, run_batch
from common.ids import RunIds
from common.instance import Instance, energy
from common.runner import NCAL, snowball_params

SCHEDULE = ("K", "T0", "T1", "q", "lam", "mode")


@dataclass(eq=False)
class Job:
    """name: file name of the problem; settings: {K, T0, T1, q, lam, mode}; ids: RunIds (the first 16 IDs calibrate the inertia if
    lam > 0, the next `runs` run)."""
    name: str
    inst: Instance
    settings: dict
    ids: RunIds
    runs: int


@dataclass(eq=False)
class Result:
    """ids int64 (R,), spins int8 (R, n), energy and flips int64 (R,). device_s: (K + c) / f per run. host_s: mean host time per run,
    from writing the run ID to the end of reading the result (None on the model); cycles: median device cycles the card counted;
    n_cal: calibration runs made on the host's model before the load (16 if lam > 0)."""
    ids: np.ndarray
    spins: np.ndarray
    energy: np.ndarray
    flips: np.ndarray
    device_s: float
    host_s: float | None
    cycles: float | None
    n_cal: int


def problem_params(job: Job, config: str, threads: int = 0) -> tuple[EngineParams, np.ndarray]:
    """Engine parameters of a job at the geometry of the configuration, and its run IDs."""
    c = CONFIGS[config]
    p = snowball_params(job.inst, **{k: job.settings[k] for k in SCHEDULE}, B=c.B, lat=4, lat_far=5, ids=job.ids, threads=threads, G=c.G)
    return p, job.ids.take(job.runs)


def check(inst: Instance, p: EngineParams, ids: np.ndarray, config: str) -> None:
    """ValueError for anything the card or the model at the same geometry would refuse."""
    c, n = CONFIGS[config], inst.n
    if not 2 <= n <= c.spins:
        raise ValueError(f"{inst.name}: {n} spins, the {config}-spin configuration holds 2 to {c.spins}")
    if not 1 <= p.K < 1 << 20:
        raise ValueError(f"K = {p.K} outside 1..2^20 - 1")
    w = np.abs(inst.w.astype(np.int64))
    if w.max() > 2**c.B - 1:
        raise ValueError(f"{inst.name}: |w| > {2**c.B - 1}")
    row, lim = int((w.sum(1) + np.abs(inst.hf.astype(np.int64)) + 1).max()), 2 ** (field_width(c.B, n) - 1) - 1
    if row > lim:
        raise ValueError(f"{inst.name}: row bound {row} > {lim}, the field width for {n} spins")
    if p.fourT.min() < 1 or p.fourT.max() > 4095 << c.XB or min(p.qs.min(), p.qc.min()) < -(2048 << c.XB) \
            or max(p.qs.max(), p.qc.max()) > (2048 << c.XB) - 1:
        raise ValueError(f"{inst.name}: schedule outside the threshold tables")
    if ids.ndim != 1 or ids.dtype != np.int64 or ids.size < 1:
        raise ValueError("ids must be a non-empty int64 vector")


def write_problem(path, inst: Instance, p: EngineParams, ids: np.ndarray, config: str) -> None:
    """Writes the problem file ("SBAP", hw/host/problem.hpp) of `inst` with one run per ID."""
    check(inst, p, ids, config)
    c = CONFIGS[config]
    head = [inst.n, c.G, c.B, c.HW, c.XB, p.K, p.mode, p.mprop, p.pvar, p.ED, p.lat, p.lat_far, len(ids)]
    blob = b"SBAP" + np.uint32(1).astype("<u4").tobytes() + np.array(head, "<i4").tobytes()
    blob += np.ascontiguousarray(inst.w, "<i2").tobytes() + np.ascontiguousarray(inst.hf, "<i4").tobytes()
    for t in (p.fourT, p.qs, p.qc):
        blob += np.ascontiguousarray(t, "<i4").tobytes()
    Path(path).write_bytes(blob + np.ascontiguousarray(ids, "<i8").tobytes())


def read_problem(path, name: str = "") -> tuple[Instance, np.ndarray]:
    """(instance, run IDs) of a problem file."""
    buf = Path(path).read_bytes()
    if len(buf) < 60 or buf[:4] != b"SBAP" or int(np.frombuffer(buf, "<u4", 1, 4)[0]) != 1:
        raise ValueError(f"{path}: not a version-1 problem file")
    head = np.frombuffer(buf, "<i4", 13, 8)
    n, nids = int(head[0]), int(head[12])
    if n < 1 or nids < 1 or len(buf) != 60 + 2 * n * n + 4 * n + 3 * 4 * NST + 8 * nids:
        raise ValueError(f"{path}: file length {len(buf)} does not match n = {n}, {nids} runs")
    w = np.frombuffer(buf, "<i2", n * n, 60).reshape(n, n).astype(np.int16)
    hf = np.frombuffer(buf, "<i4", n, 60 + 2 * n * n).astype(np.int32)
    return Instance(name, w, hf), np.frombuffer(buf, "<i8", nids, len(buf) - 8 * nids).astype(np.int64)


def read_result(path, n: int) -> dict:
    """The result file ("SBAR") of a problem with n spins: ids, spins (+-1), flips, H, cycles, host_us, fallback per run, and mhz,
    load_cycles, load_host_us."""
    buf = Path(path).read_bytes()
    if len(buf) < 40 or buf[:4] != b"SBAR" or int(np.frombuffer(buf, "<u4", 1, 4)[0]) != 1:
        raise ValueError(f"{path}: not a version-1 result file")
    fn, nr = (int(x) for x in np.frombuffer(buf, "<i4", 2, 8))
    rec = np.dtype([("id", "<i8"), ("flips", "<i8"), ("fb", "<i4"), ("H", "<i8"), ("cycles", "<u8"), ("host_us", "<f8"),
                    ("spins", "u1", (n,))])
    if fn != n or nr < 0 or len(buf) != 40 + nr * rec.itemsize:
        raise ValueError(f"{path}: n = {fn}, {nr} runs and length {len(buf)} do not match n = {n}")
    a = np.frombuffer(buf, rec, nr, 40)
    return {"ids": a["id"].astype(np.int64), "spins": np.where(a["spins"] == 1, 1, -1).astype(np.int8), "flips": a["flips"].astype(np.int64),
            "H": a["H"].astype(np.int64), "cycles": a["cycles"].astype(np.int64), "host_us": a["host_us"].astype(np.float64),
            "fallback": a["fb"] != 0, "mhz": float(np.frombuffer(buf, "<f8", 1, 16)[0]),
            "load_cycles": int(np.frombuffer(buf, "<u8", 1, 24)[0]), "load_host_us": float(np.frombuffer(buf, "<f8", 1, 32)[0])}


def run(jobs: list[Job], config: str, host: str | None = None, uuid: str | None = None, threads: int = 0, workdir=None,
        compare: bool = False) -> dict[str, Result]:
    """Runs every job on the model (host None) or on the card through the host program `host` (hw/host/host_app.cpp) and returns
    {name: Result}. uuid: logic UUID of the image (default: the paper's). workdir: directory for the problem and result files
    (default: a temporary one). compare: also run the model and require equal spins and flips in every run."""
    c, out = CONFIGS[config], {}
    if len({j.name for j in jobs}) != len(jobs):
        raise ValueError("job names must differ")
    prepared = []
    for j in jobs:
        p, ids = problem_params(j, config, threads)
        check(j.inst, p, ids, config)
        prepared.append((j, p, ids))

    def model(j, p, ids):
        r = run_batch(j.inst.w[None], j.inst.hf[None], ids[None], p, threads=threads)
        return r.spins[0], r.flips[0]

    if host is None:
        for j, p, ids in prepared:
            spins, flips = model(j, p, ids)
            out[j.name] = Result(ids, spins, energy(j.inst, spins), flips, (p.K + c.c) / (c.mhz * 1e6), None, None,
                                 NCAL if j.settings["lam"] > 0 else 0)
        return out
    uuid = uuid or c.uuid
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(workdir or tmp).resolve()
        d.mkdir(parents=True, exist_ok=True)
        for j, p, ids in prepared:
            write_problem(d / f"{j.name}.prob", j.inst, p, ids, config)
        env = {**os.environ, **({"MOCK_UUID": uuid} if uuid.startswith("mock") else {})}
        r = subprocess.run([str(host), uuid, str(d)], env=env, capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"{host} ended with exit code {r.returncode}: {(r.stdout + r.stderr)[-2000:]}")
        for j, p, ids in prepared:
            a = read_result(d / f"{j.name}.res", j.inst.n)
            if not (a["ids"] == ids).all():
                raise RuntimeError(f"{j.name}: run IDs of the result differ")
            if compare:
                spins, flips = model(j, p, ids)
                if not ((a["spins"] == spins).all() and (a["flips"] == flips).all()):
                    raise RuntimeError(f"{j.name}: card and model differ")
            e = energy(j.inst, a["spins"])
            if (a["H"] != 2 * e - a["spins"].astype(np.int64) @ j.inst.hf.astype(np.int64)).any():
                raise RuntimeError(f"{j.name}: the card's energy differs from the one of its spins")
            out[j.name] = Result(ids, a["spins"], e, a["flips"], (p.K + c.c) / (a["mhz"] * 1e6), float(a["host_us"].mean()) / 1e6,
                                 float(np.median(a["cycles"])), NCAL if j.settings["lam"] > 0 else 0)
    return out


def add_arguments(p: argparse.ArgumentParser) -> None:
    """The options that every application's Snowball script shares."""
    p.add_argument("--host", help="host program of the card (BUILD_DIR/build/host_app); without it the cycle-level model runs")
    p.add_argument("--uuid", help="logic UUID of the resident image (default: the image of the paper)")
    p.add_argument("--compare", action="store_true", help="with --host: also run the model and require bit-identical runs")
    p.add_argument("--workdir", help="keep the problem and result files in this directory")
    p.add_argument("--threads", type=int, default=0, help="threads of the model (default: all cores)")


def options(a: argparse.Namespace) -> dict:
    return {"host": a.host, "uuid": a.uuid, "compare": a.compare, "workdir": a.workdir, "threads": a.threads}


def write_json(path, obj) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1) + "\n")
    print(f"wrote {path}")

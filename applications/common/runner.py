"""Snowball runner of the applications: one instance, `runs` independent anneals of the cycle-level model."""
from dataclasses import dataclass

import numpy as np

from common.engine import EngineParams, ScheduleSpec, check_groups, make_params, nlin_profile, run_batch
from common.ids import RunIds
from common.instance import Instance, rms_row_weight

NCAL = 16          # calibration runs of the history-dependent inertia


@dataclass(eq=False)
class RunSet:
    """spins int8 (R, n), energy int64 (R,) (equal to instance.energy of the spins), flips int64 (R,) or None; ids int64 (R,)
    the run IDs of the R runs (run_snowball; None for other solvers)."""
    spins: np.ndarray
    energy: np.ndarray
    flips: np.ndarray | None = None
    ids: np.ndarray | None = None


def scaled_spec(T0: float, T1: float, q: float, lam: float, inst: Instance, B: int) -> ScheduleSpec:
    """ScheduleSpec (units of 2^B - 1, as make_params wants) for T0, T1, q in units of r = rms_row_weight(w): each times
    r / (2^B - 1). lam is dimensionless."""
    f = rms_row_weight(inst.w) / (2**B - 1)
    return ScheduleSpec(T0 * f, T1 * f, q * f, lam)


def snowball_params(inst: Instance, *, K: int, T0: float, T1: float, q: float, lam: float, B: int, mode: int, lat: int,
                    lat_far: int | None, ids: RunIds, threads: int = 0, G: int = 0) -> EngineParams:
    """The parameter path of run_snowball (shared with common.card.problem_params): checks lat / lat_far and G, scales T0, T1,
    q (RMS-row units) and, for lam > 0, calibrates the inertia on the next NCAL = 16 IDs of `ids` (nlin_profile with the instance's
    edge density) before make_params builds the final tables. Takes exactly those 16 IDs when lam > 0, none otherwise."""
    if lat_far is None:
        if lat not in (1, 4):
            raise ValueError(f"lat must be 1 or 4 when lat_far is not given, got {lat}")
        lat_far = 5 if lat == 4 else 1
    elif not 1 <= lat <= lat_far <= 16:
        raise ValueError(f"need 1 <= lat <= lat_far <= 16, got lat {lat}, lat_far {lat_far}")
    check_groups(inst.n, G)
    w, hf = inst.w[None], inst.hf[None]
    rho = inst.rho
    kw = dict(mode=mode, rho=rho, lat=lat, lat_far=lat_far, G=G)
    spec = scaled_spec(T0, T1, q, lam, inst, B)
    if lam > 0:
        p0 = make_params(K, B, scaled_spec(T0, T1, q, 0.0, inst, B), **kw)
        nbar = nlin_profile(w, hf, ids.take(NCAL)[None], p0, q=int(p0.qs[0]), lam=lam, threads=threads)
        spec = ScheduleSpec(spec.T0, spec.T1, spec.q, lam, nbar)
    return make_params(K, B, spec, **kw)


def run_snowball(inst: Instance, *, K: int, T0: float, T1: float, q: float, lam: float, B: int, mode: int, lat: int,
                 ids: RunIds, runs: int, threads: int = 0, lat_far: int | None = None, G: int = 0) -> RunSet:
    """T0, T1, q in RMS-row units. mode 0: roulette wheel, 1: random scan (8 proposals). lat, lat_far: field latency inside and between the
    halves of the groups, 4 and 5 in hardware (lat 1: no latency, for comparison; lat_far defaults to 5 for lat 4 and to 1 for lat 1).
    lam > 0: the first 16 IDs of `ids` calibrate the inertia, the next `runs` IDs run. G: number of groups, 0 = ceil(n/16), else that of a
    configuration (common.engine.CONFIGS[...].G), for the calibration runs and the runs alike. Raises ValueError before any run if a
    coupling, a field or G does not fit."""
    params = snowball_params(inst, K=K, T0=T0, T1=T1, q=q, lam=lam, B=B, mode=mode, lat=lat, lat_far=lat_far, ids=ids,
                             threads=threads, G=G)
    w, hf = inst.w[None], inst.hf[None]
    run_ids = ids.take(runs)
    r = run_batch(w, hf, run_ids[None], params, threads=threads)
    return RunSet(r.spins[0], r.final_e[0], r.flips[0], run_ids)

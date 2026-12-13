"""Simulated annealing baseline: dwave-samplers 1.9.0 (dimod 0.12.24) on the same Ising instance.
The returned energies are recomputed from the spins with the convention of common.instance.energy."""
import numpy as np

from common.instance import Instance, energy
from common.runner import RunSet


def run_sa(inst: Instance, *, sweeps: int, runs: int, seed: int) -> RunSet:
    """dwave-samplers SimulatedAnnealingSampler.sample_ising(h = hf, J = {(i, j): w_ij}), default beta schedule."""
    from dwave.samplers import SimulatedAnnealingSampler
    iu, ju = np.nonzero(np.triu(inst.w, 1))
    J = {(int(i), int(j)): float(inst.w[i, j]) for i, j in zip(iu, ju)}
    h = {i: float(x) for i, x in enumerate(inst.hf)}
    ss = SimulatedAnnealingSampler().sample_ising(h, J, num_sweeps=sweeps, num_reads=runs, seed=seed)
    order = [ss.variables.index(i) for i in range(inst.n)]
    spins = np.ascontiguousarray(ss.record.sample[:, order].astype(np.int8))
    e = energy(inst, spins)
    if not np.allclose(ss.record.energy, e):
        raise AssertionError("SA energy convention differs from common.instance.energy")
    return RunSet(spins, e)

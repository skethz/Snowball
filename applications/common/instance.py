"""Ising instance of the applications: E(s) = sum_{i<j} w_ij s_i s_j + sum_i hf_i s_i with integer couplings and fields
(J_ij = -w_ij and h_i = -hf_i in the notation of the paper), and the packing of several copies of a problem into one run."""
from dataclasses import dataclass, field

import numpy as np


@dataclass(eq=False)
class Instance:
    """name; w int16 (n, n) symmetric with zero diagonal; hf int32 (n,); meta: free-form notes."""
    name: str
    w: np.ndarray
    hf: np.ndarray
    meta: dict = field(default_factory=dict)

    def __post_init__(self):
        n = self.w.shape[0]
        if self.w.dtype != np.int16 or self.w.shape != (n, n):
            raise ValueError(f"w must be a square int16 array, got {self.w.dtype} {self.w.shape}")
        if self.hf.dtype != np.int32 or self.hf.shape != (n,):
            raise ValueError(f"hf must be int32 of shape ({n},), got {self.hf.dtype} {self.hf.shape}")
        if (self.w != self.w.T).any() or self.w.diagonal().any():
            raise ValueError("w must be symmetric with a zero diagonal")

    @property
    def n(self) -> int:
        return self.w.shape[0]

    @property
    def rho(self) -> float:
        """Edge density 2 (number of nonzero w_ij, i < j) / (n (n - 1)); at least one edge's worth so it stays positive."""
        n = self.n
        m = max(int(np.count_nonzero(np.triu(self.w, 1))), 1)
        return min(2.0 * m / (n * (n - 1)), 1.0) if n > 1 else 1.0


def energy(inst: Instance, s: np.ndarray) -> np.ndarray:
    """E(s) as int64 over the leading axes of s (int8 +-1, shape (..., n))."""
    s = np.asarray(s).astype(np.int64)
    if s.shape[-1] != inst.n:
        raise ValueError(f"s has {s.shape[-1]} spins, the instance {inst.n}")
    t = s @ inst.w.astype(np.int64)
    return (t * s).sum(-1) // 2 + s @ inst.hf.astype(np.int64)


def rms_row_weight(w: np.ndarray) -> float:
    """r = sqrt(mean_i sum_j w_ij^2), the unit of the schedule parameters."""
    return float(np.sqrt((np.asarray(w, dtype=np.float64) ** 2).sum(1).mean()))


SPINS = 1536          # spins of the 1,536-spin configuration


def pack_instance(inst: Instance, c: int) -> Instance:
    """Block-diagonal instance of c copies of `inst`: no couplings between copies, so each copy is an independent anneal and one run
    gives c results. Copy k holds spins k n .. (k + 1) n - 1. ValueError if c < 1 or c n > 1,536."""
    n = inst.n
    if c < 1:
        raise ValueError(f"c must be at least 1, got {c}")
    if c * n > SPINS:
        raise ValueError(f"{c} copies of {n} spins = {c * n} spins exceed the capacity {SPINS}")
    w = np.zeros((c * n, c * n), dtype=np.int16)
    for k in range(c):
        w[k * n:(k + 1) * n, k * n:(k + 1) * n] = inst.w
    return Instance(f"{inst.name}_x{c}", w, np.tile(inst.hf, c), {**inst.meta, "copies": c, "n_copy": n, "packed_from": inst.name})


def copy_energies(inst: Instance, spins: np.ndarray, c: int) -> np.ndarray:
    """Energy of each copy of the single instance in packed spins (R, c n): int64 (R, c)."""
    s = np.asarray(spins)
    n = inst.n
    if s.shape[-1] != c * n:
        raise ValueError(f"spins have width {s.shape[-1]}, expected c n = {c * n}")
    return np.stack([energy(inst, s[..., k * n:(k + 1) * n]) for k in range(c)], axis=-1)

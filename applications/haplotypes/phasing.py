"""Phasing with small Ising problems: windows of the SNP graph, then one problem per block that joins the windows.

  1. The SNPs are cut in genome order into windows of 688. The couplings inside a window, rounded to whole numbers up to +-63, are one
     problem (`win<a>`).
  2. A window falls into units, the connected components of its own couplings. How two units a, b lie to each other follows from the
     couplings between them, J_ab = sum_{u in a, v in b} w_uv s_u s_v with the spins s of step 1. These, rounded the same way, are a
     problem per block (`orient<b>`), whose spin t_a = -1 turns the unit a around.

phase(g, size, solve, B, clip) calls solve([instances]) -> {name: spins} once per step and returns the spins of all SNPs."""
import numpy as np
import scipy.sparse as sp
from scipy.sparse.csgraph import connected_components

from common.instance import Instance


def quantize(w, B: int, clip: float):
    """Couplings as int16 in [-(2^B - 1), 2^B - 1]: round(c w) with c = (2^B - 1) / (the clip-th percentile of the nonzero |w|), larger
    ones cut off. Dense in, dense out; sparse in, sparse out."""
    if not 1 <= B <= 15:
        raise ValueError(f"B = {B}")
    m, sparse = 2**B - 1, sp.issparse(w)
    coo = sp.coo_matrix(w)
    vals = coo.data.astype(np.float64)
    keep = vals != 0
    if not keep.any():
        zero = np.zeros(w.shape, dtype=np.int16)
        return sp.csr_matrix(zero) if sparse else zero
    c = m / float(np.percentile(np.abs(vals[keep]), clip))
    q = np.clip(np.rint(c * vals[keep]), -m, m).astype(np.int16)
    out = sp.csr_matrix((q, (coo.row[keep], coo.col[keep])), shape=w.shape, dtype=np.int16)
    out.eliminate_zeros()
    return out if sparse else out.toarray()


def split_windows(n: int, size: int) -> list[np.ndarray]:
    return [np.arange(i, min(i + size, n), dtype=np.int64) for i in range(0, n, size)]


def units_of(g, windows) -> list[np.ndarray]:
    """The connected components of every window's own couplings, in window order (a SNP without any is a unit of its own)."""
    units = []
    for idx in windows:
        k, lab = connected_components(g.w[idx][:, idx], directed=False)
        units.extend(idx[lab == c] for c in range(k))
    return units


def unit_couplings(g, units, s) -> tuple[np.ndarray, np.ndarray]:
    """(J of step 2 as a dense symmetric matrix with zero diagonal, block number of every unit)."""
    n, k = g.n, len(units)
    label = np.empty(n, dtype=np.int64)
    for a, idx in enumerate(units):
        label[idx] = a
    P = sp.csr_matrix((np.ones(n), (np.arange(n), label)), shape=(n, k))
    joined = (P.T @ (g.w != 0).astype(np.float64) @ P).tocsr()
    joined.setdiag(0)
    joined.eliminate_zeros()
    D = sp.diags(np.asarray(s, dtype=np.float64))
    J = (P.T @ (D @ g.w @ D) @ P).toarray()
    np.fill_diagonal(J, 0.0)
    return 0.5 * (J + J.T), connected_components(joined, directed=False)[1]


def _instance(name: str, w: np.ndarray) -> Instance:
    return Instance(name, np.ascontiguousarray(w, dtype=np.int16), np.zeros(len(w), dtype=np.int32))


def phase(g, size: int, solve, B: int, clip: float) -> np.ndarray:
    """int8 (n,) of +-1. A problem whose couplings are all rounded to 0 is not solved, its spins are +1."""
    windows, s = split_windows(g.n, size), np.ones(g.n, dtype=np.int8)
    todo, where = [], {}
    for a, idx in enumerate(windows):
        sub = g.w[idx][:, idx].tocsr()
        active = np.flatnonzero(np.diff(sub.indptr) > 0)
        if active.size:
            w = quantize(sub[active][:, active], B, clip).toarray()
            if w.any():
                todo.append(_instance(f"win{a}", w))
                where[f"win{a}"] = idx[active]
    for name, spins in solve(todo).items():
        s[where[name]] = spins
    units = units_of(g, windows)
    J, block = unit_couplings(g, units, s)
    J, todo, where = quantize(J, B, clip), [], {}
    for b in range(block.max() + 1):
        members = np.flatnonzero(block == b)
        if members.size > 1 and J[np.ix_(members, members)].any():
            todo.append(_instance(f"orient{b}", J[np.ix_(members, members)]))
            where[f"orient{b}"] = members
    for name, t in solve(todo).items():
        for a, ta in zip(where[name], t * t[0]):                             # the first unit of a block keeps its spins
            if ta < 0:
                s[units[a]] *= -1
    return s

"""Signed gene regulatory networks and the frustration index as an Ising problem.

Data: S. Aref, A. Mason, M. C. Wilson, "Balance and frustration in signed networks (2018) - research data", Figshare,
https://doi.org/10.6084/m9.figshare.5700832 (one ZIP file, 2,106,813 bytes). The networks are not part of this repository:

    curl -L -o networks.zip https://ndownloader.figshare.com/files/21172485
    python3 -m genes.networks networks.zip        checks the MD5 sum, writes the four files to networks/

Format: one edge per line, "i j sign", nodes numbered from 1, sign +1 (activation) or -1 (inhibition), every undirected edge once.
load_signed raises ValueError for a self-loop or a repeated pair; the four files have none.

Ising form: w_ij = -sigma_ij, no field. An edge is violated when sigma_ij s_i s_j = -1 and then adds +1 to E(s) = sum w_ij s_i s_j, a
satisfied edge adds -1, so the number of violated edges is (m + E) / 2. Its minimum over s is the frustration index L."""
import hashlib
import io
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from common.instance import Instance

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "networks"
ZIP_MD5 = "b61837e080abda2e84bbfabdd816ae9c"
FILES = {"yeast": "yeast_symm.txt", "ecoli": "ecoli_symm.txt", "egfr": "EGFR_symm.txt", "macrophage": "macrophage_symm.txt"}
NETS = tuple(FILES)
COUNTS = {"yeast": (690, 1080, 220), "ecoli": (1461, 3215, 1336), "egfr": (329, 779, 264), "macrophage": (678, 1425, 478)}   # n, m, m-


@dataclass(eq=False)
class SignedGraph:
    """edges int32 (m, 2) with i < j (from 0); sign int8 (m,) of +-1."""
    name: str
    n: int
    edges: np.ndarray
    sign: np.ndarray


def unpack(zip_path, directory=DATA) -> None:
    """Checks the Figshare ZIP and writes its four network files."""
    raw = Path(zip_path).read_bytes()
    if hashlib.md5(raw).hexdigest() != ZIP_MD5:
        raise SystemExit(f"{zip_path}: MD5 {hashlib.md5(raw).hexdigest()}, expected {ZIP_MD5}")
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for name, f in FILES.items():
            (member,) = [m for m in z.namelist() if m.endswith(f"Biological Networks/{f}")]
            (directory / f).write_bytes(z.read(member))
            g = load_signed(name, directory)
            print(f"{directory / f}: {g.n} nodes, {len(g.edges)} edges, {int((g.sign < 0).sum())} negative")
            if (g.n, len(g.edges), int((g.sign < 0).sum())) != COUNTS[name]:
                raise SystemExit(f"{f}: expected {COUNTS[name]}")


def load_signed(name: str, directory=DATA) -> SignedGraph:
    path = Path(directory) / FILES[name]
    if not path.exists():
        raise FileNotFoundError(f"{path}: get the networks first (see the header of genes/networks.py)")
    rows = np.loadtxt(path, dtype=np.int64, ndmin=2)
    if rows.shape[1] != 3 or not np.isin(rows[:, 2], (-1, 1)).all():
        raise ValueError(f"{path}: expected lines 'i j sign' with sign +-1")
    if (rows[:, 0] == rows[:, 1]).any():
        raise ValueError(f"{path}: self-loop")
    lo, hi = np.minimum(rows[:, 0], rows[:, 1]) - 1, np.maximum(rows[:, 0], rows[:, 1]) - 1
    if lo.min() < 0:
        raise ValueError(f"{path}: node numbers must start at 1")
    key = lo * (hi.max() + 1) + hi
    if len(np.unique(key)) != len(key):
        raise ValueError(f"{path}: repeated pair of nodes")
    order = np.lexsort((hi, lo))
    return SignedGraph(name, int(hi.max()) + 1, np.stack([lo, hi], 1)[order].astype(np.int32), rows[order, 2].astype(np.int8))


def to_instance(g: SignedGraph) -> Instance:
    w = np.zeros((g.n, g.n), dtype=np.int16)
    w[g.edges[:, 0], g.edges[:, 1]] = -g.sign
    w[g.edges[:, 1], g.edges[:, 0]] = -g.sign
    return Instance(g.name, w, np.zeros(g.n, dtype=np.int32), {"m": len(g.edges)})


def violated(g: SignedGraph, s: np.ndarray) -> int:
    """Number of edges with sigma_ij s_i s_j = -1."""
    s = np.asarray(s).astype(np.int64)
    return int((g.sign.astype(np.int64) * s[g.edges[:, 0]] * s[g.edges[:, 1]] < 0).sum())


def reshuffle(g: SignedGraph, seed: int) -> SignedGraph:
    """The same edges with the signs permuted over them: the networks on which the schedules were chosen (seeds 1 to 4)."""
    perm = np.random.default_rng(seed).permutation(len(g.sign))
    return SignedGraph(f"{g.name}_rs{seed}", g.n, g.edges.copy(), g.sign[perm].copy())


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        raise SystemExit("usage: python3 -m genes.networks networks.zip [DIRECTORY]")
    unpack(*sys.argv[1:])

"""Python wrapper of the Snowball batch library model/libsbm.so (model/sbm_lib.cpp, C ABI, loaded with ctypes).

run_batch runs P dense problems x na anneals of the cycle-level model (model/snowball_model.cpp). Run (p, a) equals the CLI
run `snowball_model -g <graph of w[p]> -hf <hf[p]> -id ids[p, a]` with the same schedule, spin for spin, and no result
depends on the thread count. The model lowers E(s) = sum_{i<j} w_ij s_i s_j + sum_i hf_i s_i.

make_params builds the schedule tables with the library's sbm_schedule, i.e. the model's own geometric() and q conversion
(and calibrate()'s table when lam > 0), so it equals the CLI's -T0/-T1/-q (times 2^B - 1) exactly.

Geometry: EngineParams.G is the engine's group count. G = 0 (the default) is the model's own geometry, ceil(n/16) groups.
G > 0 runs the problem at the geometry of a board image (snowball_model -ng G): 16 G spins (n real, the rest padding that never
flips), seeds(id, 16 G, G), halves at GH = (G + 1) / 2, in the runs and the calibration runs alike. check_groups is the rule
(ceil(n/16) <= G <= 128); run_batch and nlin_profile raise ValueError before calling the library, which refuses the same values.

The model's threshold width XB is a process-wide global that every library call sets from its xb: concurrent calls (from
several Python threads) with different xb are unsupported. Sequential calls, or concurrent calls with the same xb, are fine.

CONFIGS holds the geometry of the two board images of the paper, the 1,536-spin and the 688-spin configuration.

Build the library first: make -C model
"""
import ctypes
from dataclasses import KW_ONLY, dataclass
from pathlib import Path

import numpy as np

NST = 256
G_MAX = 128                                   # model/snowball_model.cpp gsbw::G_MAX
LIB_PATH = Path(__file__).resolve().parents[1] / "model" / "libsbm.so"


def field_width(B: int, n: int) -> int:
    """Width in bits of a local field for n spins with couplings |w| <= 2^B - 1: bit_length((2^B - 1) n - 1) + 2."""
    return ((2**B - 1) * n - 1).bit_length() + 2


@dataclass(frozen=True)
class Config:
    """A board image: G groups of 16 spins, B coupling planes per sign (|w| <= 2^B - 1), clock in MHz, c the fixed cycles of a
    run (a run of K cycles takes K + c), uuid its logic UUID."""
    name: str
    G: int
    B: int
    mhz: float
    c: int
    uuid: str

    @property
    def spins(self) -> int:
        return 16 * self.G

    @property
    def HW(self) -> int:
        return field_width(self.B, self.spins)

    @property
    def XB(self) -> int:
        return (2**self.B - 2).bit_length() + 1           # extra threshold bits


CONFIGS = {"1536": Config("1536", 96, 1, 224.999999775, 401, "2dcfdd73b41710c3b25bee0d8557ad64"),
           "688": Config("688", 43, 6, 199.9999998, 342, "95be668f752de489e576009724894c31")}


@dataclass(eq=False)
class EngineParams:
    """Model parameters of one batch: K cycles, ED history window, lat / lat_far field latency, mode 0 roulette-wheel or
    1 random scan (mprop proposals, order pvar), upd update rule (0, 1, 2; nonzero only in mode 0), xb extra threshold bits,
    B coupling planes (|w| <= 2^B - 1), the Q.4 schedule fourT, qs, qc (256 entries each), and G the engine's group count
    (0: ceil(n/16); else ceil(n/16) <= G <= 128, check_groups)."""
    K: int
    _: KW_ONLY
    ED: int = 12
    lat: int = 4
    lat_far: int = 5
    mode: int = 0
    mprop: int = 8
    pvar: int = 1
    upd: int = 0
    xb: int = 0
    B: int = 1
    fourT: np.ndarray
    qs: np.ndarray
    qc: np.ndarray
    G: int = 0


@dataclass(eq=False)
class ScheduleSpec:
    """Geometric schedule T0 -> T1 and inertia q in units of the coupling LSB times 2^B - 1 (make_params scales them);
    lam > 0 sets the history-dependent inertia from nbar (nlin_profile's mean n_lin per stage)."""
    T0: float
    T1: float
    q: float
    lam: float = 0.0
    nbar: np.ndarray | None = None


@dataclass(eq=False)
class BatchResult:
    """spins, best: int8 (P, na, n) final and best-visited states (best None unless run_batch(best=True));
    best_e, final_e, flips: int64 (P, na) (best_e None unless best=True)."""
    spins: np.ndarray
    best: np.ndarray | None
    best_e: np.ndarray | None
    final_e: np.ndarray
    flips: np.ndarray


class _SbmParams(ctypes.Structure):
    # model/sbm_lib.cpp SbmParams, field for field; G is last there too
    _fields_ = [(f, ctypes.c_int) for f in ("K", "ED", "lat", "lat_far", "mode", "mprop", "pvar", "upd", "xb", "B",
                                            "track_best")] + [(f, ctypes.c_int * NST) for f in ("fourT", "qs", "qc")] + [("G", ctypes.c_int)]


_LIB = None
_P = ctypes.c_void_p
_I = ctypes.c_int


def _lib():
    global _LIB
    if _LIB is None:
        if not LIB_PATH.exists():
            raise OSError(f"{LIB_PATH} not found: build it with make -C model")
        lib = ctypes.CDLL(str(LIB_PATH))
        lib.sbm_run_batch.argtypes = [_I, _I, _P, _P, _I, _P, ctypes.POINTER(_SbmParams), _I, _P, _P, _P, _P, _P]
        lib.sbm_nlin_profile.argtypes = [_I, _I, _P, _P, _I, _P, ctypes.POINTER(_SbmParams), _I, ctypes.c_double, _I, _P]
        lib.sbm_schedule.argtypes = [ctypes.c_double] * 5 + [_P, _I, _P, _P, _P]
        lib.sbm_strerror.argtypes = [_I]
        lib.sbm_strerror.restype = ctypes.c_char_p
        lib.sbm_params_size.argtypes = []
        for f in (lib.sbm_run_batch, lib.sbm_nlin_profile, lib.sbm_schedule, lib.sbm_params_size):
            f.restype = _I
        if lib.sbm_params_size() != ctypes.sizeof(_SbmParams):
            raise OSError(f"{LIB_PATH}: SbmParams size {lib.sbm_params_size()} != {ctypes.sizeof(_SbmParams)} (rebuild it)")
        _LIB = lib
    return _LIB


def _check(rc, fn):
    if rc != 0:
        raise ValueError(f"{fn}: {_lib().sbm_strerror(rc).decode()} (code {rc})")


def _cint(name, v):
    if isinstance(v, (bool, np.bool_)) or not isinstance(v, (int, np.integer)) or not -2**31 <= v < 2**31:
        raise ValueError(f"{name} must be an integer that fits a C int, got {v!r}")
    return int(v)


def check_groups(n: int, G: int) -> int:
    """The group-count rule of the model (gsbw::valid_groups, shared by the CLI's -ng and the library): G = 0 means ceil(n/16),
    else ceil(n/16) <= G <= 128. Returns the effective G; ValueError otherwise (0 < G < ceil(n/16), G > 128 or G < 0)."""
    G = _cint("G", G)
    g_min = -(-int(n) // 16)
    if G == 0:
        return g_min
    if not g_min <= G <= G_MAX:
        raise ValueError(f"group count G = {G} does not fit n = {n}: need G = 0 (ceil(n/16)) or {g_min} <= G <= {G_MAX}")
    return G


def _struct(params, track_best):
    s = _SbmParams()
    for f in ("K", "ED", "lat", "lat_far", "mode", "mprop", "pvar", "upd", "xb", "B", "G"):
        setattr(s, f, _cint(f, getattr(params, f)))
    s.track_best = int(track_best)
    for f in ("fourT", "qs", "qc"):
        a = np.asarray(getattr(params, f))
        if a.shape != (NST,) or not np.issubdtype(a.dtype, np.integer) or a.min() < -2**31 or a.max() >= 2**31:
            raise ValueError(f"{f} must be {NST} integers that fit a C int, got shape {a.shape} dtype {a.dtype}")
        np.ctypeslib.as_array(getattr(s, f))[:] = a
    return s


def _arrays(w, hf, ids):
    """Check dtypes and shapes (w int16 (P, n, n), hf int32 (P, n), ids int64 (P, na)); C-contiguous copies if needed."""
    for name, a, dt, nd in (("w", w, np.int16, 3), ("hf", hf, np.int32, 2), ("ids", ids, np.int64, 2)):
        if not isinstance(a, np.ndarray) or a.dtype != np.dtype(dt) or a.ndim != nd:
            got = f"{a.dtype} array with {a.ndim} dims" if isinstance(a, np.ndarray) else type(a).__name__
            raise ValueError(f"{name} must be a {nd}-d numpy array of {np.dtype(dt)} (native byte order), got {got}")
    P, n = w.shape[:2]
    if w.shape != (P, n, n):
        raise ValueError(f"w must have shape (P, n, n), got {w.shape}")
    if hf.shape != (P, n):
        raise ValueError(f"hf must have shape (P, n) = {(P, n)}, got {hf.shape}")
    if ids.shape[0] != P:
        raise ValueError(f"ids must have shape (P, na) with P = {P}, got {ids.shape}")
    return np.ascontiguousarray(w), np.ascontiguousarray(hf), np.ascontiguousarray(ids)


def make_params(K: int, B: int, sched: ScheduleSpec, mode: int = 0, mprop: int = 8, ED: int = 12, rho: float = 1.0,
                lat: int = 4, lat_far: int = 5, G: int = 0) -> EngineParams:
    """Parameters for couplings of B planes: T0, T1, q times 2^B - 1, converted as the model's main() converts -T0/-T1/-q
    (geometric() into fourT, Q.4 q) with xb = ceil(log2(2^B - 1)) + 1; lam > 0 sets qc from sched.nbar as calibrate()
    does: qc_k = clamp(q + lround(lam * rho * nbar_k * 512 / fourT_k)), rho = 2|E| / (N (N - 1)) the edge density of the
    problem (0 < rho <= 1; the default 1 is a dense problem) that nlin_profile calibrated nbar on. lat / lat_far: field latency.
    G: the engine's group count (0: ceil(n/16); a forced G is checked against n by run_batch / nlin_profile, here only 0..128)."""
    B = _cint("B", B)
    G = _cint("G", G)
    if not 0 <= G <= G_MAX:
        raise ValueError(f"need G = 0 (ceil(n/16)) or 1 <= G <= {G_MAX}, got {G}")
    if not 1 <= B <= 15:
        raise ValueError(f"need B in 1..15 (int16 couplings), got {B}")
    unit = 2**B - 1
    xb = (unit - 1).bit_length() + 1                     # ceil(log2(unit)) + 1, integer bit length
    nbar = None
    if sched.lam > 0:
        if sched.nbar is None:
            raise ValueError("lam > 0 needs nbar (the mean n_lin per stage from nlin_profile)")
        nbar = np.ascontiguousarray(sched.nbar, dtype=np.float64)
        if nbar.shape != (NST,):
            raise ValueError(f"nbar must have shape ({NST},), got {nbar.shape}")
    fourT, qs, qc = (np.zeros(NST, np.int32) for _ in range(3))
    rc = _lib().sbm_schedule(float(sched.T0) * unit, float(sched.T1) * unit, float(sched.q) * unit, float(sched.lam), float(rho),
                             None if nbar is None else nbar.ctypes.data, xb, fourT.ctypes.data, qs.ctypes.data,
                             qc.ctypes.data)
    _check(rc, "sbm_schedule")
    return EngineParams(K, ED=ED, lat=_cint("lat", lat), lat_far=_cint("lat_far", lat_far), mode=mode, mprop=mprop, xb=xb, B=B, fourT=fourT, qs=qs, qc=qc,
                        G=G)


def run_batch(w, hf, ids, params: EngineParams, threads: int = 0, best: bool = False) -> BatchResult:
    """Run problem p (couplings w[p], field hf[p]) once per run ID ids[p, a]. threads <= 0: all cores.
    best=True also tracks the best-visited state (lowest E over the initial state and the state after each cycle).
    Raises ValueError on invalid input, among them |w| > 2^B - 1, fields beyond the B-plane datapath width and a group count
    params.G that does not fit n (check_groups)."""
    w, hf, ids = _arrays(w, hf, ids)
    P, n, na = w.shape[0], w.shape[1], ids.shape[1]
    check_groups(n, params.G)
    s = _struct(params, best)
    spins = np.empty((P, na, n), np.int8)
    bst = np.empty((P, na, n), np.int8) if best else None
    best_e = np.empty((P, na), np.int64) if best else None
    final_e, flips = np.empty((P, na), np.int64), np.empty((P, na), np.int64)
    ptr = (lambda a: None if a is None else a.ctypes.data)
    rc = _lib().sbm_run_batch(_cint("P", P), _cint("n", n), w.ctypes.data, hf.ctypes.data, _cint("na", na), ids.ctypes.data,
                              ctypes.byref(s), _cint("threads", threads), spins.ctypes.data, ptr(bst), ptr(best_e),
                              final_e.ctypes.data, flips.ctypes.data)
    _check(rc, "sbm_run_batch")
    return BatchResult(spins, bst, best_e, final_e, flips)


def nlin_profile(w, hf, ids, params: EngineParams, q: int, lam: float, threads: int = 0) -> np.ndarray:
    """Mean n_lin per stage (256 floats) over all runs of all problems, with the closed-loop calibration of the model's
    calibrate(): each problem's run uses its own edge density rho = 2|E| / (N (N - 1)) (one problem per call gives the CLI's table); q is the
    Q.4 integer (e.g. make_params(...).qs[0]). Use it with
    make_params(K, B, ScheduleSpec(T0, T1, q_units, lam, nbar=nlin_profile(...)), rho=that problem's rho).
    The calibration runs use params.G, as the runs do."""
    w, hf, ids = _arrays(w, hf, ids)
    P, n, na = w.shape[0], w.shape[1], ids.shape[1]
    check_groups(n, params.G)
    s = _struct(params, False)
    nbar = np.zeros(NST, np.float64)
    rc = _lib().sbm_nlin_profile(_cint("P", P), _cint("n", n), w.ctypes.data, hf.ctypes.data, _cint("na", na),
                                 ids.ctypes.data, ctypes.byref(s), _cint("q", q), float(lam), _cint("threads", threads),
                                 nbar.ctypes.data)
    _check(rc, "sbm_nlin_profile")
    return nbar

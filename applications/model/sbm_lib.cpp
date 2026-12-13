// sbm_lib.cpp: batch library over the cycle-level model (snowball_model.cpp) with a C ABI, for common/engine.py (ctypes).
// One sbm_run_batch call runs n_prob dense problems (n spins each) x n_ann anneals. Run (p, a) is the model's run() of the
// graph of problem p (edges i < j with w_ij != 0, row-major, through the model's build_graph), its field hf_p and the seeds
// of ID ids[p * n_ann + a], so it equals the CLI run snowball_model -g -hf -id ids[p * n_ann + a] spin for spin (with
// SbmParams::G > 0: snowball_model -ng G, the geometry of a fixed image).
// Threads: a fixed static partition of the flattened index k = p * n_ann + a into contiguous ranges, one per thread; each run
// writes only its own outputs, so results never depend on the thread count. n_threads <= 0: hardware_concurrency().
// gsbw::XB (the -xb width of the q / fourT ranges) is a process global: every call sets it from its xb, so concurrent calls
// with different xb are unsupported.
// Return codes: 0, or a negative code; sbm_strerror(code) names the cause. Invalid input is rejected before any output is
// written.
// Build: make libsbm.so   (c++ -O3 -std=c++17 -fPIC -shared -pthread)
#define SNOWBALL_MODEL_NO_MAIN
#include "snowball_model.cpp"
#include <cstring>

extern "C" {
typedef struct { int K, ED, lat, lat_far, mode, mprop, pvar, upd, xb, B, track_best;
                 int fourT[256], qs[256], qc[256];
                 int G; } SbmParams;
// K cycles; ED history window; lat / lat_far field latency within / across the halves (lat_far 0: lat); mode 0 roulette-wheel,
// 1 random scan with mprop proposals in order pvar; upd update rule (0, 1, 2; nonzero only in mode 0); xb extra threshold bits;
// B coupling planes (|w| <= 2^B - 1); fourT, qs, qc the Q.4 schedule. track_best is not read: sbm_run_batch tracks the
// best-visited state iff best != NULL, sbm_nlin_profile never does (the wrapper sets track_best to match).
// G (last, so the earlier fields keep their offsets): the engine's group count, 0 = ceil(n/16); a forced G needs
// ceil(n/16) <= G <= 128 (gsbw::valid_groups, the CLI's -ng rule) and pads to 16 G spins, seeds(id, 16 G, G), halves at
// GH = (G + 1) / 2, in the runs and in sbm_nlin_profile's calibration runs alike.
}

namespace {
enum { E_WEIGHT = -1, E_WIDTH = -2, E_ASYM = -3, E_DIAG = -4, E_SIZE = -5, E_K = -6, E_ED = -7, E_LAT = -8, E_MODE = -9,
       E_MPROP = -10, E_PVAR = -11, E_UPD = -12, E_B = -13, E_XB = -14, E_FOURT = -15, E_Q = -16, E_NULL = -17,
       E_QARG = -18, E_LAM = -19, E_TEMP = -20, E_NBAR = -21, E_INTERNAL = -22, E_RHO = -23, E_GROUPS = -24 };
constexpr int XB_MAX = 19;            // 4095 << 19 still fits an int
constexpr int N_MAX = 1 << 20;

int check_params(const SbmParams *p) {
    if (!p) return E_NULL;
    if (p->K < 1) return E_K;
    if (p->ED < 1) return E_ED;
    if (p->lat < 1 || p->lat_far < 0) return E_LAT;
    if (p->mode != 0 && p->mode != 1) return E_MODE;
    if (p->mprop < 1 || p->mprop > 8) return E_MPROP;
    if (p->pvar != 0 && p->pvar != 1) return E_PVAR;
    if (p->upd < 0 || p->upd > 2 || (p->upd && p->mode)) return E_UPD;
    if (p->B < 1 || p->B > 15) return E_B;
    if (p->xb < 0 || p->xb > XB_MAX) return E_XB;
    const long fmax = 4095L << p->xb, qlo = -(2048L << p->xb), qhi = (2048L << p->xb) - 1;
    for (int k = 0; k < gsbw::NST; k++) {
        if (p->fourT[k] < 1 || p->fourT[k] > fmax) return E_FOURT;
        if (p->qs[k] < qlo || p->qs[k] > qhi || p->qc[k] < qlo || p->qc[k] > qhi) return E_Q; }
    return 0;
}
// Couplings and fields of every problem: first diagonal, symmetry and range (-4, -3, -1) over all problems in row-major
// order, then the datapath width (-2): W = ceil(log2((2^B - 1) n)) + 2 bits and, for every spin i,
// sum_j |w_ij| + |hf_i| + 1 <= 2^(W-1) - 1 (the bound of the stored field hs_i = sum_j w_ij s_j + s_i + hf_i; never above
// the model's int32 field). The threshold product is 64-bit in the model and needs no check.
int check_problems(int n_prob, int n, const int16_t *w, const int32_t *hf, int B) {
    const long wmax = (1L << B) - 1, x = wmax * n;
    int W = 2; for (long v = x - 1; v > 0; v >>= 1) W++;              // ceil(log2 x) + 2, integer bit length
    const long lim = std::min((1L << (W - 1)) - 1, long(INT32_MAX));
    for (int p = 0; p < n_prob; p++) { const int16_t *wp = w + size_t(p) * n * n;
        for (int i = 0; i < n; i++) { if (wp[size_t(i) * n + i] != 0) return E_DIAG;
            for (int j = 0; j < n; j++) { const int v = wp[size_t(i) * n + j];
                if (v != wp[size_t(j) * n + i]) return E_ASYM;
                if (std::abs(v) > wmax) return E_WEIGHT; } } }
    for (int p = 0; p < n_prob; p++) { const int16_t *wp = w + size_t(p) * n * n; const int32_t *hp = hf + size_t(p) * n;
        for (int i = 0; i < n; i++) { long row = std::labs(long(hp[i])) + 1;
            for (int j = 0; j < n; j++) row += std::abs(int(wp[size_t(i) * n + j]));
            if (row > lim) return E_WIDTH; } }
    return 0;
}
int check_sizes(int n_prob, int n, int n_ann, const int16_t *w, const int32_t *hf, const int64_t *ids) {
    if (n_prob < 0 || n_ann < 0 || n < 2 || n > N_MAX) return E_SIZE;
    if (n_prob > 0 && (!w || !hf || (n_ann > 0 && !ids))) return E_NULL;
    return 0;
}
// the forced group count (after check_params, which rejects a NULL p)
int check_groups(int n, const SbmParams *p) { return gsbw::valid_groups(n, p->G) ? 0 : E_GROUPS; }
// the graph of dense problem (w, hf) at group count G (0: ceil(n/16)): edges i < j with w_ij != 0 in row-major order,
// padding spins with hf = 0
void dense_graph(gsbw::Graph &g, int n, const int16_t *w, const int32_t *hf, int G) {
    g.n = n; g.ei.clear(); g.ej.clear(); g.ew.clear();
    for (int i = 0; i < n; i++) for (int j = i + 1; j < n; j++) if (const int v = w[size_t(i) * n + j]) {
        g.ei.push_back(i); g.ej.push_back(j); g.ew.push_back(v); }
    gsbw::build_graph(g, G);
    for (int i = 0; i < n; i++) g.hf[i] = hf[i];
}
gsbw::Params model_params(const SbmParams *p) {
    gsbw::Params gp; gp.K = p->K; gp.stage_len = std::max(1, p->K / gsbw::NST); gp.ED = p->ED; gp.lat = p->lat;
    gp.lat_far = p->lat_far; gp.mode = p->mode; gp.mprop = p->mprop; gp.pvar = p->pvar; gp.upd = p->upd;
    gp.sc.fourT.assign(p->fourT, p->fourT + gsbw::NST); gp.sc.qs.assign(p->qs, p->qs + gsbw::NST); gp.sc.qc.assign(p->qc, p->qc + gsbw::NST);
    return gp;
}
// f(t, lo, hi) for the static partition of 0 .. total-1 into T contiguous ranges (range t on thread t, range 0 on the caller)
template <class F> int parallel(int64_t total, int n_threads, F f) {
    int64_t T = n_threads > 0 ? n_threads : int64_t(std::thread::hardware_concurrency());
    T = std::max<int64_t>(1, std::min(T, total));
    const int64_t base = total / T, rem = total % T;
    auto lo = [&](int64_t t) { return t * base + std::min(t, rem); };
    std::atomic<bool> failed(false);
    auto body = [&](int64_t t) { try { f(int(t), lo(t), lo(t + 1)); } catch (...) { failed = true; } };
    std::vector<std::thread> th;
    try { for (int64_t t = 1; t < T; t++) th.emplace_back(body, t); } catch (...) { failed = true; }
    body(0);
    for (auto &x : th) x.join();
    return failed ? E_INTERNAL : 0;
}
}  // namespace

extern "C" {
const char *sbm_strerror(int code) {
    switch (code) {
    case 0: return "ok";
    case E_WEIGHT: return "a coupling |w_ij| exceeds 2^B - 1";
    case E_WIDTH: return "a field would leave the B-plane datapath width: max_i (sum_j |w_ij| + |hf_i| + 1) > 2^(W-1) - 1, "
                         "W = ceil(log2((2^B - 1) n)) + 2 bits";
    case E_ASYM: return "w is not symmetric";
    case E_DIAG: return "w has a nonzero diagonal entry";
    case E_SIZE: return "bad sizes: need n >= 2 (at most 2^20), n_prob >= 0, n_ann >= 0";
    case E_K: return "need K >= 1";
    case E_ED: return "need ED >= 1";
    case E_LAT: return "need lat >= 1 and lat_far >= 0";
    case E_MODE: return "need mode 0 (roulette-wheel) or 1 (random scan)";
    case E_MPROP: return "need mprop in 1..8";
    case E_PVAR: return "need pvar 0 or 1";
    case E_UPD: return "need upd in 0..2, and upd 0 in random-scan mode";
    case E_B: return "need B in 1..15 (int16 couplings)";
    case E_XB: return "need xb in 0..19";
    case E_FOURT: return "a fourT entry is outside 1..4095*2^xb";
    case E_Q: return "a qs/qc entry is outside -2048*2^xb..2048*2^xb-1";
    case E_NULL: return "a required pointer is NULL";
    case E_QARG: return "q is outside the Q.4 range of xb, -2048*2^xb..2048*2^xb-1";
    case E_LAM: return "need lam finite and >= 0, with |q| + lam n 512 / min fourT < 2^31";
    case E_TEMP: return "need T0, T1 in (0, 1e9] and |q| <= 1e9 (after scaling)";
    case E_NBAR: return "need nbar finite and >= 0 with lam nbar_k 512 / fourT_k < 1e9";
    case E_INTERNAL: return "internal error (allocation or thread start failed)";
    case E_RHO: return "need rho finite with 0 < rho <= 1";
    case E_GROUPS: return "bad group count G: need G = 0 (ceil(n/16)) or ceil(n/16) <= G <= 128";
    default: return "unknown error code";
    }
}
int sbm_params_size(void) { return int(sizeof(SbmParams)); }

/* w: n_prob*n*n int16 dense symmetric, zero diagonal; hf: n_prob*n int32; ids: n_prob*n_ann int64.
   Outputs: spins n_prob*n_ann*n int8 (+1/-1) final state; best (nullable) same shape, best-visited state (tracking on iff
   best != NULL); best_e (nullable) its energy (without tracking: the final energy); final_e, flips: n_prob*n_ann int64.
   Energy E = sum_{i<j} w_ij s_i s_j + sum_i hf_i s_i. Returns 0, -1 if some |w| > 2^B-1, -2 if a field would leave the
   B-plane datapath width (check_problems), or another negative code for other invalid input (sbm_strerror). */
int sbm_run_batch(int n_prob, int n, const int16_t *w, const int32_t *hf, int n_ann, const int64_t *ids,
                  const SbmParams *p, int n_threads, int8_t *spins, int8_t *best, int64_t *best_e,
                  int64_t *final_e, int64_t *flips) {
    try {
        int rc = check_sizes(n_prob, n, n_ann, w, hf, ids); if (rc) return rc;
        if ((rc = check_params(p))) return rc;
        if ((rc = check_groups(n, p))) return rc;
        gsbw::XB = p->xb;
        const int64_t total = int64_t(n_prob) * n_ann;
        if (total > 0 && (!spins || !final_e || !flips)) return E_NULL;
        if ((rc = check_problems(n_prob, n, w, hf, p->B))) return rc;
        gsbw::Params gp = model_params(p); gp.track_best = best != nullptr;
        return parallel(total, n_threads, [&](int, int64_t lo, int64_t hi) {
            gsbw::Graph g; int cur = -1;
            for (int64_t k = lo; k < hi; k++) { const int pi = int(k / n_ann);
                if (pi != cur) { dense_graph(g, n, w + size_t(pi) * n * n, hf + size_t(pi) * n, p->G); cur = pi; }
                const auto r = gsbw::run(g, gp, gsbw::seeds(uint64_t(ids[k]), g.np, g.G));
                std::memcpy(spins + size_t(k) * n, r.s.data(), size_t(n));
                final_e[k] = g.energy(r.s); flips[k] = r.flips;
                if (best) std::memcpy(best + size_t(k) * n, r.best_s.data(), size_t(n));
                if (best_e) best_e[k] = best ? r.best_e : final_e[k]; } });
    } catch (...) { return E_INTERNAL; }
}

/* Mean n_lin per stage over all runs of all problems, with the closed-loop calibration rule of calibrate()
   (qc during the runs = q + lround(lam * rho * nlin(t-3) * 512 / fourT), rho = 2|E| / (n (n - 1)) of the problem being run,
   |E| its number of nonzero couplings, as the CLI's calibrate(); q is the Q.4 integer, the model's Params::q):
   nbar_k = sum of n_lin over the cycles of stage k of all runs / their number of cycles. The caller fixes
   qc_k = clamp(q + lround(lam * rho * nbar_k * 512 / fourT_k)) (sbm_schedule with lam, rho and nbar; one problem per call
   gives the CLI's table, several problems pool their runs, each calibrated with its own rho). */
int sbm_nlin_profile(int n_prob, int n, const int16_t *w, const int32_t *hf, int n_ann, const int64_t *ids,
                     const SbmParams *p, int q, double lam, int n_threads, double *nbar /* 256 */) {
    try {
        int rc = check_sizes(n_prob, n, n_ann, w, hf, ids); if (rc) return rc;
        if ((rc = check_params(p))) return rc;
        if ((rc = check_groups(n, p))) return rc;
        gsbw::XB = p->xb;
        if (!nbar) return E_NULL;
        if (q < -(2048L << p->xb) || q > (2048L << p->xb) - 1) return E_QARG;
        const int fmin = *std::min_element(p->fourT, p->fourT + gsbw::NST);
        if (!(std::isfinite(lam) && lam >= 0 && std::abs(double(q)) + lam * n * 512.0 / fmin < 2147483648.0)) return E_LAM;
        if ((rc = check_problems(n_prob, n, w, hf, p->B))) return rc;
        gsbw::Params gp = model_params(p); gp.cal = true; gp.q = q; gp.lam = lam; gp.track_best = false;
        const int64_t total = int64_t(n_prob) * n_ann;
        const int T = int(std::max<int64_t>(1, std::min<int64_t>(n_threads > 0 ? n_threads : std::thread::hardware_concurrency(), total)));
        std::vector<std::vector<double>> tr(T, std::vector<double>(gsbw::NST, 0.0)), cn(tr);
        rc = parallel(total, T, [&](int t, int64_t lo, int64_t hi) {
            gsbw::Graph g; int cur = -1; gsbw::Params tp = gp;
            for (int64_t k = lo; k < hi; k++) { const int pi = int(k / n_ann);
                if (pi != cur) { dense_graph(g, n, w + size_t(pi) * n * n, hf + size_t(pi) * n, p->G); cur = pi; tp.rho = g.rho; }
                const auto r = gsbw::run(g, tp, gsbw::seeds(uint64_t(ids[k]), g.np, g.G));
                for (int s = 0; s < gsbw::NST; s++) { tr[t][s] += r.ntr[s]; cn[t][s] += r.ncn[s]; } } });
        if (rc) return rc;
        for (int s = 0; s < gsbw::NST; s++) { double a = 0, c = 0;   // integer-valued sums: exact in any order
            for (int t = 0; t < T; t++) { a += tr[t][s]; c += cn[t][s]; }
            nbar[s] = c > 0 ? a / c : 0; }
        return 0;
    } catch (...) { return E_INTERNAL; }
}

/* Schedule tables exactly as snowball_model's main() builds them from -T0 -T1 -q (no -sigma; the caller scales T0, T1, q):
   fourT = geometric(T0, T1), q4 = q_q4(q) (Q.4, clamped), qs = q4; qc = q4, or with lam > 0 the fixed table of calibrate()
   with edge density rho (0 < rho <= 1; the problem's 2|E| / (n (n - 1))) from nbar (256 entries, from sbm_nlin_profile):
   qc_k = clamp(q4 + lround(lam * rho * nbar_k * 512 / fourT_k)).
   Sets XB = xb first. Outputs fourT, qs, qc: 256 ints each. */
int sbm_schedule(double T0, double T1, double q, double lam, double rho, const double *nbar, int xb, int *fourT, int *qs, int *qc) {
    try {
        if (!fourT || !qs || !qc || (lam > 0 && !nbar)) return E_NULL;
        if (xb < 0 || xb > XB_MAX) return E_XB;
        gsbw::XB = xb;
        if (!(T0 > 0 && T0 <= 1e9 && T1 > 0 && T1 <= 1e9 && std::abs(q) <= 1e9)) return E_TEMP;
        if (!(std::isfinite(lam) && lam >= 0)) return E_LAM;
        if (!(std::isfinite(rho) && rho > 0 && rho <= 1)) return E_RHO;
        const std::vector<int> ft = gsbw::geometric(T0, T1); const int q4 = gsbw::q_q4(q);
        gsbw::Schedule sc;
        if (lam > 0) { std::vector<double> nb(nbar, nbar + gsbw::NST);
            for (int k = 0; k < gsbw::NST; k++) if (!(std::isfinite(nb[k]) && nb[k] >= 0 && lam * nb[k] * 512.0 / ft[k] < 1e9)) return E_NBAR;
            sc = gsbw::fixed_schedule(ft, q4, lam, rho, nb); }
        else { sc.fourT = ft; sc.qs.assign(gsbw::NST, q4); sc.qc.assign(gsbw::NST, q4); }
        std::copy(sc.fourT.begin(), sc.fourT.end(), fourT); std::copy(sc.qs.begin(), sc.qs.end(), qs); std::copy(sc.qc.begin(), sc.qc.end(), qc);
        return 0;
    } catch (...) { return E_INTERNAL; }
}
}  // extern "C"

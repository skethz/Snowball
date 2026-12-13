// snowball_model.cpp: cycle-level software model of the Snowball engine for any graph with integer weights.
// With N = 2,000 and a complete +-1 graph it equals the formal reference model sbw_ref.hpp (the V80 hardware) bit for bit
// (validate.sh). It adds any N and sparse graphs, the calibration of the history-dependent inertia, two other update rules
// (ablation) and wider threshold registers (coupling precision). One source for Table 2 and Figs. 15, 16 and 19.
//
// Engine (identical to sbw::run of sbw_ref.hpp except for the graph storage and the spin count):
//   N arbitrary, G = ceil(N/16) groups of GS = 16 consecutive spins, N_pad = 16 G; padding spins (index >= N) never say
//   yes and have no edges. Seeds: the splitmix stream of sbw::seeds, length N_pad + G (N_pad spin generators, then G group
//   generators). Initial spin i = top bit of its seed. Stored field hs_i = sum_j w_ij s_j + s_i.
//   Cycle t, stage st = min(t / stage_len, 255), stage_len = max(1, K / 256):
//     every spin:  x_i = xorshift32(x_i); U = (x_i >> 16) - 32768; q_i = qs[st] if s_i equals its value ED cycles ago, else qc[st]
//                  thr_i = floor((U * fourT[st] + q_i * 65536) / 2^20) + 1; yes_i = s_i * hs_i > thr_i
//     every group: y_g = xorshift32(y_g); o = y_g >> 28;
//                  roulette-wheel (parallel, RWA): first yes spin at or cyclically after o;
//                  random scan (RSA): proposals k_j, j < M (pvar 1: (o + j d) mod 16, d = 2((y_g >> 24) & 7) + 1;
//                  pvar 0: nibbles of y_g); the first accepted proposal is applied.
//     fields:      flips decided in cycle t reach spins of the same half of the groups (g < GH or g >= GH, GH = (G+1)/2)
//                  from cycle t + lat on and spins of the other half from cycle t + lat_far on (self term: same half).
// Update rule (-upd, roulette-wheel mode only):
//   0: one flip per group and cycle (Snowball, the V80 engine; the default),
//   1: one flip per cycle for the whole system: the first accepting spin at or cyclically after a random offset
//      o = floor(y_0 * N / 2^32) over all N spins (y_0: generator of group 0 after its step; the other group
//      generators are stepped but unused),
//   2: every accepting spin flips (no group limit).
// Threshold width (-xb X): fourT in 1 .. 4095 * 2^X and q in -2048 * 2^X .. 2047 * 2^X, threshold product in 64 bits, as a
//   B-plane datapath needs for couplings of magnitude up to 2^B - 1; X = 0 is the V80 datapath.
// Calibration (closed loop, -lam > 0 and -ol > 0): runs from IDs cal_id0, cal_id0+1, ... with
//   qs = q, qc = q + lround(lambda * rho * nlin(t - 3) * 512 / fourT[st]), nlin(t) = number of real spins with
//   |2 (16 (s_i hs_i - 1) - q)| < fourT; nbar_k = mean nlin over the cycles of stage k and all runs;
//   frozen table: qs_k = q, qc_k = clamp(q + lround(lambda * rho * nbar_k * 512 / fourT_k)) (= q + lambda rho nbar_k / (2 T_k)).
//   rho = 2|E| / (N (N-1)); rho = 1 exactly for a complete graph (then it is the hardware rule).
//
// Options [default]:
//   -g FILE        graph: "n m", then m lines "i j w" (1-based)
//   -sched FILE    frozen schedule, 256 lines "fourT qs qc" (Q.4, '#' lines are comments); otherwise built from:
//   -T0 X -T1 X    start and end temperature of the geometric schedule over 256 stages [28, 5]
//   -q X           inertia q [6]
//   -lam X         inertia gain lambda; > 0 calibrates the history-dependent inertia, 0 gives a constant inertia [0]
//   -sigma         T0, T1 and q are in units of sigma = sqrt(2|E| / N)
//   -ol N          calibration runs [16]             -calid ID   first calibration run ID [1920000]
//   -dump FILE     write the schedule (after calibration)
//   -K N           cycles per run [4096]             -ed N       history window D in cycles [12]
//   -L N, -Lf N    field latency within a half of the groups / across the halves [4, 5]
//   -upd N         update rule 0, 1, 2 (above) [0]
//   -rs            random-scan mode [roulette-wheel]  -m N        proposals per group and cycle, 1..8 [8]
//   -pv N          proposal order of the random scan [1]
//   -xb N          extra threshold bits [0]
//   -evalg FILE    also score the final spins on this graph (same edge list in the same order, other weights)
//   -n N           runs [64]                         -id ID      first run ID [900000]
//   -j N           threads [all cores; results do not depend on it]
//   -csv FILE      append one line per run: tag,id,cut,flips[,cut on the -evalg graph]
//   -tag S         tag of the csv lines and of the output line [run]
// Output: one line "tag N= E= rho= sigma= RWA|RSA upd= K= L=/ ed= ... | n= id0= best= mean= min= sum= flips= | tcal=s trun=s
//   threads=" (cut = signed cut of the final state, flips = mean flips per run, tcal / trun = wall time of the calibration / runs).
//
// Build: c++ -std=c++17 -O3 -o snowball_model snowball_model.cpp   (or make)
// Define SNOWBALL_MODEL_NO_MAIN to include the engine in another driver (cmp_ref.cpp).
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <string>
#include <vector>
#include <algorithm>
#include <thread>
#include <atomic>
#include <chrono>

namespace gsbw {
constexpr int GS = 16, NST = 256;
inline int XB = 0;   // extra threshold bits (-xb)
inline uint32_t xs32(uint32_t x) { x ^= x << 13; x ^= x >> 17; x ^= x << 5; return x; }
inline uint64_t splitmix(uint64_t &z) { z += 0x9E3779B97F4A7C15ull; uint64_t r = z; r = (r ^ (r >> 30)) * 0xBF58476D1CE4E5B9ull; r = (r ^ (r >> 27)) * 0x94D049BB133111EBull; return r ^ (r >> 31); }
// seeds for one trial: npad spin generators then G group generators, all non-zero (the stream of sbw::seeds)
inline std::vector<uint32_t> seeds(uint64_t trial_id, int npad, int G) {
    std::vector<uint32_t> v(size_t(npad) + G); uint64_t z = trial_id * 0xD1342543DE82EF95ull + 0x5B5A57574F4E0001ull;
    for (auto &x : v) { do x = uint32_t(splitmix(z) >> 32); while (x == 0); }
    return v;
}
struct Graph {
    int n = 0, G = 0, np = 0, GH = 0; long m = 0;
    std::vector<int> ei, ej, ew;                  // edge list (0-based) with weights
    std::vector<int> no, ni, nw, fo, fi, fw;      // CSR adjacency of spin j: neighbours in the same half (n*) / the other half (f*)
    double rho = 0, sigma = 0;                    // rho = 2|E| / (N (N-1)), sigma = sqrt(2|E| / N)
    long cut(const std::vector<int8_t> &s) const { long c = 0; for (size_t e = 0; e < ei.size(); e++) if (s[ei[e]] != s[ej[e]]) c += ew[e]; return c; }
    long sum_pos() const { long c = 0; for (int w : ew) if (w > 0) c += w; return c; }
};
// "n m" then m lines "i j w" (1-based)
inline bool load_graph(const char *path, Graph &g) {
    FILE *f = fopen(path, "r"); if (!f) return false; int n; long m;
    if (fscanf(f, "%d %ld", &n, &m) != 2 || n < 2) { fclose(f); return false; }
    g.n = n; g.m = m; g.G = (n + GS - 1) / GS; g.np = g.G * GS; g.GH = (g.G + 1) / 2;
    g.ei.resize(m); g.ej.resize(m); g.ew.resize(m);
    for (long e = 0; e < m; e++) { int i, j, w; if (fscanf(f, "%d %d %d", &i, &j, &w) != 3 || i < 1 || j < 1 || i > n || j > n || i == j) { fclose(f); return false; }
        g.ei[e] = i - 1; g.ej[e] = j - 1; g.ew[e] = w; }
    fclose(f);
    auto low = [&](int i) { return i / GS < g.GH; };
    std::vector<int> cn(g.np + 1, 0), cf(g.np + 1, 0);
    for (long e = 0; e < m; e++) { int a = g.ei[e], b = g.ej[e]; if (low(a) == low(b)) { cn[a + 1]++; cn[b + 1]++; } else { cf[a + 1]++; cf[b + 1]++; } }
    for (int i = 0; i < g.np; i++) { cn[i + 1] += cn[i]; cf[i + 1] += cf[i]; }
    g.no = cn; g.fo = cf; g.ni.resize(cn[g.np]); g.nw.resize(cn[g.np]); g.fi.resize(cf[g.np]); g.fw.resize(cf[g.np]);
    for (long e = 0; e < m; e++) { int a = g.ei[e], b = g.ej[e], w = g.ew[e];
        if (low(a) == low(b)) { g.ni[cn[a]] = b; g.nw[cn[a]++] = w; g.ni[cn[b]] = a; g.nw[cn[b]++] = w; }
        else { g.fi[cf[a]] = b; g.fw[cf[a]++] = w; g.fi[cf[b]] = a; g.fw[cf[b]++] = w; } }
    g.rho = 2.0 * double(m) / (double(n) * double(n - 1)); g.sigma = std::sqrt(2.0 * double(m) / double(n));
    return true;
}
struct Schedule { std::vector<int> fourT, qs, qc; };   // NST entries each, Q.4
struct Params {
    int K = 4096, stage_len = 16, ED = 12, lat = 4, lat_far = 5;
    int mode = 0, mprop = 8, pvar = 1;           // mode 0 parallel (RWA), 1 random scan (RSA) with mprop proposals
    Schedule sc;                                  // fourT always; qs, qc unless cal
    bool cal = false; int q = 0; double lam = 0, rho = 1; int nlin_delay = 3;   // closed-loop calibration run
    int upd = 0;                                  // 0 one flip per group, 1 one flip per cycle, 2 all accepting spins
};
struct Result { std::vector<int8_t> s; long flips = 0; std::vector<double> ntr, ncn; };
inline Result run(const Graph &g, const Params &p, const std::vector<uint32_t> &seed) {
    const int n = g.n, G = g.G, NP = g.np;
    std::vector<uint32_t> x(seed.begin(), seed.begin() + NP), y(seed.begin() + NP, seed.end());
    std::vector<int8_t> s(NP); std::vector<int32_t> hs(NP);
    for (int i = 0; i < NP; i++) s[i] = (x[i] >> 31) ? 1 : -1;
    for (int i = 0; i < NP; i++) { int a = 0;
        for (int k = g.no[i]; k < g.no[i + 1]; k++) a += g.nw[k] * s[g.ni[k]];
        for (int k = g.fo[i]; k < g.fo[i + 1]; k++) a += g.fw[k] * s[g.fi[k]];
        hs[i] = a + s[i]; }
    const int latf = p.lat_far > 0 ? p.lat_far : p.lat, H = std::max(p.lat, latf), ED = p.ED, ND = std::max(1, p.nlin_delay);
    std::vector<std::vector<int32_t>> hist(H);                                 // hist[t % H]: flips (index*2 + (new spin > 0)) of cycle t
    std::vector<std::vector<int8_t>> shist(ED, s);                             // spin values at the start of the last ED cycles
    std::vector<int> nhist(ND, 0);
    Result res; if (p.cal) { res.ntr.assign(NST, 0.0); res.ncn.assign(NST, 0.0); }
    auto land = [&](int tc, bool same) {
        if (tc < 0) return;
        const auto &a = hist[tc % H];
        for (int e : a) { int j = e >> 1, sj = (e & 1) ? 1 : -1;
            if (same) { for (int k = g.no[j]; k < g.no[j + 1]; k++) hs[g.ni[k]] += 2 * g.nw[k] * sj; hs[j] += 2 * sj; }
            else for (int k = g.fo[j]; k < g.fo[j + 1]; k++) hs[g.fi[k]] += 2 * g.fw[k] * sj; }
    };
    std::vector<int32_t> out; out.reserve(NP); std::vector<uint32_t> yesv(G);
    for (int t = 0; t < p.K; t++) {
        land(t - p.lat, true); land(t - latf, false);
        int st = t / p.stage_len; if (st >= NST) st = NST - 1;
        const int32_t fT = p.sc.fourT[st];
        int32_t qS, qC;
        if (p.cal) { const int nl = nhist[t % ND];
            const int32_t corr = p.lam > 0 ? int32_t(std::lround(p.lam * p.rho * nl * 16.0 * 32.0 / fT)) : 0;
            qS = p.q; qC = p.q + corr; }
        else { qS = p.sc.qs[st]; qC = p.sc.qc[st]; }
        std::vector<int8_t> &sold = shist[t % ED];                              // values at the start of cycle t - ED
        int nlin = 0; out.clear();
        for (int gi = 0; gi < G; gi++) {
            y[gi] = xs32(y[gi]); const int o = int(y[gi] >> 28); uint32_t yes = 0;
            for (int k = 0; k < GS; k++) { const int i = gi * GS + k; x[i] = xs32(x[i]);
                if (i >= n) continue;                                            // padding never says yes
                const int32_t U = int32_t(x[i] >> 16) - 32768;
                const int32_t qe = (s[i] == sold[i]) ? qS : qC;
                const int64_t thr = ((int64_t(U) * fT + int64_t(qe) * 65536) >> 20) + 1;   // arithmetic shift = floor
                const int32_t sh = s[i] * hs[i];
                if (p.cal) { const int64_t G16 = 16 * int64_t(sh - 1) - p.q; if (2 * G16 < fT && 2 * G16 > -fT) nlin++; }
                yes |= uint32_t(sh > thr) << k; }
            yesv[gi] = yes;
            if (p.upd == 1) continue;
            if (p.upd == 2) { for (int k = 0; k < GS; k++) if (yes >> k & 1) { const int i = gi * GS + k; s[i] = -s[i]; out.push_back(i * 2 + (s[i] > 0)); } continue; }
            int pick = -1;
            if (p.mode == 1) { const int d = int((y[gi] >> 24) & 7) * 2 + 1;
                for (int j = 0; j < p.mprop; j++) { int k = p.pvar ? (o + j * d) & (GS - 1) : int((y[gi] >> (28 - 4 * j)) & 15); if (yes >> k & 1) { pick = k; break; } } }
            else for (int d = 0; d < GS; d++) { int k = (o + d) & (GS - 1); if (yes >> k & 1) { pick = k; break; } }
            if (pick < 0) continue;
            const int i = gi * GS + pick; s[i] = -s[i]; out.push_back(i * 2 + (s[i] > 0));
        }
        if (p.upd == 1) { const int o = int((uint64_t(y[0]) * uint64_t(n)) >> 32);
            for (int d = 0; d < n; d++) { int i = o + d; if (i >= n) i -= n; if (yesv[i / GS] >> (i % GS) & 1) { s[i] = -s[i]; out.push_back(i * 2 + (s[i] > 0)); break; } } }
        res.flips += long(out.size());
        sold = s; for (int e : out) sold[e >> 1] = int8_t(-sold[e >> 1]);   // start-of-cycle values
        nhist[t % ND] = nlin;
        if (p.cal) { res.ntr[st] += nlin; res.ncn[st] += 1; }
        hist[t % H] = out;
    }
    res.s.assign(s.begin(), s.begin() + n); return res;
}
inline int clampi(long v, int lo, int hi) { return int(v < lo ? lo : v > hi ? hi : v); }
// geometric T0 -> T1 over NST stages, fourT = 64 T in 1 .. 4095 * 2^XB
inline std::vector<int> geometric(double T0, double T1) {
    std::vector<int> v(NST);
    for (int k = 0; k < NST; k++) { double f = double(k) / (NST - 1); double T = T0 * std::pow(T1 / T0, f); v[k] = clampi(std::lround(64.0 * T), 1, 4095 << XB); }
    return v;
}
// run trials id0 .. id0+n-1 on nth threads
inline std::vector<Result> run_many(const Graph &g, const Params &p, long id0, int n, int nth) {
    std::vector<Result> r(n); std::atomic<int> nx(0); std::vector<std::thread> th;
    for (int k = 0; k < std::max(1, nth); k++) th.emplace_back([&] { for (;;) { int i = nx++; if (i >= n) break; r[i] = run(g, p, seeds(uint64_t(id0 + i), g.np, g.G)); } });
    for (auto &t : th) t.join();
    return r;
}
// calibration: p.sc.fourT, p.q, p.lam set; returns the frozen schedule (qs = q, qc = q + corr, clamped)
inline Schedule calibrate(const Graph &g, Params p, int ol, long cal_id0, int nth) {
    p.cal = true; p.rho = g.rho;
    auto r = run_many(g, p, cal_id0, ol, nth);
    std::vector<double> tr(NST, 0.0), cn(NST, 0.0);
    for (int i = 0; i < ol; i++) for (int k = 0; k < NST; k++) { tr[k] += r[i].ntr[k]; cn[k] += r[i].ncn[k]; }
    Schedule sc; sc.fourT = p.sc.fourT; sc.qs.resize(NST); sc.qc.resize(NST);
    for (int k = 0; k < NST; k++) { double m = cn[k] > 0 ? tr[k] / cn[k] : 0;
        int corr = int32_t(std::lround(p.lam * g.rho * m * 16.0 * 32.0 / sc.fourT[k]));
        sc.qs[k] = clampi(p.q, -2048 << XB, (2048 << XB) - 1); sc.qc[k] = clampi(long(p.q) + corr, -2048 << XB, (2048 << XB) - 1); }
    return sc;
}
// schedule files: NST lines "fourT qs qc" (lines starting with # are comments), as sbw::read_schedule
inline bool read_schedule(const char *path, Schedule &sc) {
    FILE *f = fopen(path, "r"); if (!f) return false; char line[256];
    while (fgets(line, sizeof line, f)) { if (line[0] == '#' || line[0] == '\n') continue; int a, b, c; if (sscanf(line, "%d %d %d", &a, &b, &c) != 3) { fclose(f); return false; }
        if (a < 1 || a > 4095 || b < -2048 || b > 2047 || c < -2048 || c > 2047) { fclose(f); return false; }
        sc.fourT.push_back(a); sc.qs.push_back(b); sc.qc.push_back(c); }
    fclose(f); return sc.fourT.size() == size_t(NST);
}
}  // namespace gsbw

#ifndef SNOWBALL_MODEL_NO_MAIN
using namespace gsbw;
static double now() { return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(); }
int main(int argc, char **argv) {
    const char *gf = nullptr, *schf = nullptr, *dump = nullptr, *csv = nullptr, *evf = nullptr; std::string tag = "run";
    double T0 = 28, T1 = 5, q = 6, lam = 0; bool scaled = false; int trials = 64, ol = 16, nth = int(std::thread::hardware_concurrency());
    long id0 = 900000, cal_id0 = 1920000; Params p;
    for (int a = 1; a < argc; a++) { std::string k = argv[a]; auto v = [&] { if (a + 1 >= argc) { fprintf(stderr, "missing value for %s\n", k.c_str()); exit(1); } return argv[++a]; };
        if (k == "-g") gf = v(); else if (k == "-sched") schf = v(); else if (k == "-K") p.K = atoi(v()); else if (k == "-T0") T0 = atof(v()); else if (k == "-T1") T1 = atof(v());
        else if (k == "-q") q = atof(v()); else if (k == "-lam") lam = atof(v()); else if (k == "-sigma") scaled = true; else if (k == "-ed") p.ED = atoi(v());
        else if (k == "-L") p.lat = atoi(v()); else if (k == "-Lf") p.lat_far = atoi(v()); else if (k == "-rs") p.mode = 1; else if (k == "-m") p.mprop = atoi(v()); else if (k == "-pv") p.pvar = atoi(v());
        else if (k == "-n") trials = atoi(v()); else if (k == "-id") id0 = atol(v()); else if (k == "-ol") ol = atoi(v()); else if (k == "-calid") cal_id0 = atol(v());
        else if (k == "-upd") p.upd = atoi(v()); else if (k == "-xb") XB = atoi(v()); else if (k == "-evalg") evf = v();
        else if (k == "-dump") dump = v(); else if (k == "-csv") csv = v(); else if (k == "-tag") tag = v(); else if (k == "-j") nth = atoi(v());
        else { fprintf(stderr, "bad arg %s\n", argv[a]); return 1; } }
    if (!gf) { fprintf(stderr, "usage: snowball_model -g graph [-sched file | [-sigma] -T0 -T1 -q -lam] -K -ed -L -Lf [-upd] [-rs -m -pv] [-xb -evalg] -n -id [-ol -calid -dump -csv -tag -j]\n"); return 1; }
    if (p.ED < 1 || p.lat < 1 || p.mprop < 1 || p.mprop > 8 || p.upd < 0 || p.upd > 2 || (p.upd && p.mode)) { fprintf(stderr, "bad parameters\n"); return 1; }
    Graph g; if (!load_graph(gf, g)) { fprintf(stderr, "cannot read graph %s\n", gf); return 2; }
    p.stage_len = std::max(1, p.K / NST);
    double tcal = 0; const double t0 = now();
    if (schf) { if (!read_schedule(schf, p.sc)) { fprintf(stderr, "bad schedule %s\n", schf); return 3; } }
    else {
        if (scaled) { T0 *= g.sigma; T1 *= g.sigma; q *= g.sigma; }
        p.sc.fourT = geometric(T0, T1); p.q = clampi(std::lround(q * 16), -2048 << XB, (2048 << XB) - 1); p.lam = lam;
        if (ol > 0 && lam > 0) p.sc = calibrate(g, p, ol, cal_id0, nth);
        else { p.sc.qs.assign(NST, p.q); p.sc.qc.assign(NST, p.q); }
        tcal = now() - t0;
        if (dump) { FILE *fd = fopen(dump, "w"); if (!fd) { fprintf(stderr, "cannot write %s\n", dump); return 4; }
            fprintf(fd, "# Snowball-W schedule: T %g->%g geometric (gam %g), q %g, lambda %g, variant %d, history %d, K %d, calibration %d runs from ID %ld\n", T0, T1, 1.0, q, lam, 1, p.ED, p.K, (ol > 0 && lam > 0) ? ol : 0, cal_id0);
            for (int k = 0; k < NST; k++) fprintf(fd, "%d %d %d\n", p.sc.fourT[k], p.sc.qs[k], p.sc.qc[k]);
            fclose(fd); }
    }
    const double t1 = now();
    auto r = run_many(g, p, id0, trials, nth);
    const double trun = now() - t1;
    long best = -(1L << 62), worst = 1L << 62, sum = 0; double mf = 0;
    std::vector<long> cuts(trials), ecuts(trials, 0);
    Graph ge; if (evf) { if (!load_graph(evf, ge) || ge.m != g.m || ge.ei != g.ei || ge.ej != g.ej) { fprintf(stderr, "bad eval graph %s\n", evf); return 2; }
        for (int i = 0; i < trials; i++) ecuts[i] = ge.cut(r[i].s); }
    for (int i = 0; i < trials; i++) { cuts[i] = g.cut(r[i].s); best = std::max(best, cuts[i]); worst = std::min(worst, cuts[i]); sum += cuts[i]; mf += r[i].flips; }
    if (csv) { FILE *fc = fopen(csv, "a"); if (!fc) { fprintf(stderr, "cannot write %s\n", csv); return 4; }
        for (int i = 0; i < trials; i++) { if (evf) fprintf(fc, "%s,%ld,%ld,%ld,%ld\n", tag.c_str(), id0 + i, cuts[i], r[i].flips, ecuts[i]); else fprintf(fc, "%s,%ld,%ld,%ld\n", tag.c_str(), id0 + i, cuts[i], r[i].flips); } fclose(fc); }
    printf("%s N=%d E=%ld rho=%.6g sigma=%.6g %s upd=%d K=%d L=%d/%d ed=%d", tag.c_str(), g.n, g.m, g.rho, g.sigma, p.mode ? "RSA" : "RWA", p.upd, p.K, p.lat, p.lat_far, p.ED);
    if (p.mode) printf(" M=%d pv=%d", p.mprop, p.pvar);
    if (schf) printf(" sched=%s", schf); else printf(" T=%.6g->%.6g q=%.6g lam=%g", T0, T1, q, lam);
    if (trials > 0) printf(" | n=%d id0=%ld best=%ld mean=%.3f min=%ld sum=%ld flips=%.1f", trials, id0, best, double(sum) / trials, worst, sum, mf / trials);
    printf(" | tcal=%.6fs trun=%.6fs threads=%d\n", tcal, trun, nth);
    return 0;
}
#endif

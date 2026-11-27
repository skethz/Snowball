// reaim_mcp.cpp: the ReAIM-family Max-Cut algorithms SFG, MFG, SFA, MFA, ASF, AMF, ASA (baselines of Table III and Fig. 13).
// A line-by-line C++ port of a Python implementation of these algorithms: same candidate rules, k = 16 for the multi-flip
// variants, linear T schedule 1.0 -> 0.1, best cut checked every 16 iterations, same ASA phase lengths. Only the random number
// generator differs (mt19937_64 instead of Python's random.Random), so single trials differ from the Python code but the
// distribution is the same.
// The port gives an equal runtime condition: Neal, Tabu (dwave-samplers, C++) and the Snowball model (C++) are compiled code.
//
// usage: reaim_mcp GRAPH ALGO TRIALS TRIAL0 BASESEED [ITERS=4096] [K=16] [T0=1.0] [T1=0.1]
// output: one line per trial: algo,trial,best_cut,final_cut,elapsed_s   (elapsed = solve only, graph load excluded)
// cuts are sum over edges of (|w| - w s_i s_j) / 2; the signed cut is this minus the number of negative edges.
// Build: c++ -std=c++17 -O3 -o reaim_mcp reaim_mcp.cpp   (or make)
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>
#include <stdexcept>
#include <string>
#include <vector>

struct Graph {
    int n = 0;
    std::vector<int> off, nb, w;   // CSR adjacency (both directions)
};

static Graph load(const char *path) {
    FILE *f = fopen(path, "r");
    if (!f) throw std::runtime_error("graph");
    int n; long m;
    if (fscanf(f, "%d %ld", &n, &m) != 2) throw std::runtime_error("header");
    std::vector<int> u(m), v(m), ww(m), deg(n, 0);
    for (long e = 0; e < m; e++) {
        if (fscanf(f, "%d %d %d", &u[e], &v[e], &ww[e]) != 3) throw std::runtime_error("edge");
        u[e]--; v[e]--; deg[u[e]]++; deg[v[e]]++;
    }
    fclose(f);
    Graph g; g.n = n; g.off.assign(n + 1, 0);
    for (int i = 0; i < n; i++) g.off[i + 1] = g.off[i] + deg[i];
    g.nb.resize(g.off[n]); g.w.resize(g.off[n]);
    std::vector<int> pos(g.off.begin(), g.off.end() - 1);
    for (long e = 0; e < m; e++) {   // same neighbour order as the Python adjacency lists (edge order)
        g.nb[pos[u[e]]] = v[e]; g.w[pos[u[e]]++] = ww[e];
        g.nb[pos[v[e]]] = u[e]; g.w[pos[v[e]]++] = ww[e];
    }
    return g;
}

struct Rng {   // the operations of Python's random.Random that the algorithms use
    std::mt19937_64 e;
    explicit Rng(uint64_t s) : e(s) {}
    double random() { return double(e() >> 11) * 0x1.0p-53; }
    int randrange(int n) {   // unbiased, and the same on every platform (std::uniform_int_distribution differs between libc++ and libstdc++)
        const uint64_t m = uint64_t(n), lim = (0 - m) % m;
        for (;;) { uint64_t r = e(); if (r >= lim) return int(r % m); }
    }
    template <class T> void shuffle(std::vector<T> &a) { for (int i = int(a.size()) - 1; i > 0; i--) std::swap(a[i], a[randrange(i + 1)]); }
};

static long cut_value(const Graph &g, const std::vector<int8_t> &s) {   // signed cut, sum_{i<j} (|w| - w s_i s_j) / 2
    long tot = 0;
    for (int u = 0; u < g.n; u++)
        for (int p = g.off[u]; p < g.off[u + 1]; p++) {
            int v = g.nb[p];
            if (v > u) tot += (std::abs(g.w[p]) - g.w[p] * s[u] * s[v]) / 2;
        }
    return tot;
}

static void all_gains(const Graph &g, const std::vector<int8_t> &s, std::vector<int> &gains) {   // delta cut of flipping i
    gains.assign(g.n, 0);
    for (int i = 0; i < g.n; i++) {
        int acc = 0;
        for (int p = g.off[i]; p < g.off[i + 1]; p++) acc += g.w[p] * s[i] * s[g.nb[p]];
        gains[i] = acc;
    }
}

static void flip_seq(const Graph &g, std::vector<int8_t> &s, std::vector<int> &gains, const std::vector<int> &idx) {
    for (int i : idx) {
        int si = s[i]; s[i] = int8_t(-s[i]);
        for (int p = g.off[i]; p < g.off[i + 1]; p++) { int j = g.nb[p]; gains[j] -= 2 * g.w[p] * si * s[j]; }
        gains[i] = -gains[i];
    }
}

static inline double linear_cooling(double T0, double T1, int t, int T) { if (T <= 1) return T1; double a = double(t) / (T - 1); return (1 - a) * T0 + a * T1; }

static void mn_candidates(const std::vector<int> &gains, double T, Rng &rng, std::vector<int> &c) {
    int gmin = *std::min_element(gains.begin(), gains.end()), gmax = *std::max_element(gains.begin(), gains.end());
    double u = rng.random();
    double th = gmax - u * T * (double(gmax - gmin) + 1e-12);
    c.clear();
    for (int i = 0; i < int(gains.size()); i++) if (gains[i] >= th) c.push_back(i);
}

static void pm_candidates(const std::vector<int> &gains, std::vector<int> &c) {
    // delta = -gains; among delta > 0 take the smallest; candidates gains >= -min_pos_delta; all if no delta > 0
    int dmin = 0; bool any = false;
    for (int x : gains) if (-x > 0 && (!any || -x < dmin)) { dmin = -x; any = true; }
    c.clear();
    if (!any) { for (int i = 0; i < int(gains.size()); i++) c.push_back(i); return; }
    for (int i = 0; i < int(gains.size()); i++) if (gains[i] >= -dmin) c.push_back(i);
}

static void sample_k(const std::vector<int> &c, int k, Rng &rng, std::vector<int> &out) {
    out.clear();
    if (c.empty()) return;
    if (k <= 1) { out.push_back(c[rng.randrange(int(c.size()))]); return; }
    if (int(c.size()) <= k) { out = c; rng.shuffle(out); return; }
    std::vector<int> pool = c;   // k distinct elements, uniformly (partial Fisher-Yates)
    for (int i = 0; i < k; i++) { int j = i + rng.randrange(int(pool.size()) - i); std::swap(pool[i], pool[j]); out.push_back(pool[i]); }
}

static int count_pos(const std::vector<int> &g) { int c = 0; for (int x : g) c += x > 0; return c; }
static int argmax(const std::vector<int> &g) { return int(std::max_element(g.begin(), g.end()) - g.begin()); }

struct Result { long best, final_; };

static Result run(const Graph &g, const std::string &algo, int iters, int k_multi, double T0, double T1, Rng &rng) {
    std::vector<int8_t> s(g.n, 1);
    { std::vector<int> idx(g.n); for (int i = 0; i < g.n; i++) idx[i] = i; rng.shuffle(idx); for (int i = 0; i < g.n / 2; i++) s[idx[i]] = -1; }
    std::vector<int> gains; all_gains(g, s, gains);
    long best = cut_value(g, s);
    std::vector<int> cands, chosen;
    auto qmax_push = [](std::vector<int> &fifo, int v) { fifo.erase(fifo.begin()); fifo.push_back(v); return *std::max_element(fifo.begin(), fifo.end()); };

    auto one_pass = [&](int k, bool adaptive, bool force_sa) {
        std::vector<int> fifo(20, g.n);
        for (int t = 0; t < iters; t++) {
            double T = linear_cooling(T0, T1, t, iters);
            int Nc = count_pos(gains); int q = qmax_push(fifo, Nc);
            bool use_mn = adaptive ? !(Nc > q) : force_sa;
            if (use_mn) mn_candidates(gains, T, rng, cands); else pm_candidates(gains, cands);
            sample_k(cands, k, rng, chosen); if (chosen.empty()) chosen.assign(1, argmax(gains));
            flip_seq(g, s, gains, chosen);
            if ((t & 15) == 0) { long cv = cut_value(g, s); if (cv > best) best = cv; }
        }
    };
    int k;
    if (algo == "SFG" || algo == "SFA" || algo == "ASF" || algo == "ASA") k = 1;
    else if (algo == "MFG" || algo == "MFA" || algo == "AMF") k = k_multi;
    else throw std::runtime_error("unknown algo " + algo);
    if (algo == "SFG" || algo == "MFG") { one_pass(k, false, false); return {best, cut_value(g, s)}; }
    if (algo == "SFA" || algo == "MFA") { one_pass(k, false, true); return {best, cut_value(g, s)}; }
    if (algo == "ASF" || algo == "AMF") { one_pass(k, true, false); return {best, cut_value(g, s)}; }

    // ASA
    const int cand_k[5] = {1, 2, 4, 8, 16};
    int it_left = iters, ITR_trial = std::max(128, iters / 16), ITR_run = std::max(256, iters / 8);
    while (it_left > 0) {
        std::vector<int8_t> s0 = s; std::vector<int> g0 = gains;
        long bestc = 0; int bi = -1; std::vector<int8_t> bs; std::vector<int> bg;
        for (int ki = 0; ki < 5; ki++) {
            std::vector<int8_t> st = s0; std::vector<int> gt = g0; std::vector<int> fifo(20, g.n);
            for (int t = 0; t < std::min(ITR_trial, it_left); t++) {
                double T = linear_cooling(T0, T1, t, iters);
                int Nc = count_pos(gt); int q = qmax_push(fifo, Nc);
                if (!(Nc > q)) mn_candidates(gt, T, rng, cands); else pm_candidates(gt, cands);
                sample_k(cands, cand_k[ki], rng, chosen); if (chosen.empty()) chosen.assign(1, argmax(gt));
                flip_seq(g, st, gt, chosen);
            }
            long c = cut_value(g, st);
            if (bi < 0 || c > bestc) { bestc = c; bi = ki; bs = st; bg = gt; }   // stable sort, descending: first maximum wins
        }
        s = bs; gains = bg; int kb = cand_k[bi];
        it_left -= std::min(ITR_trial, it_left);
        std::vector<int> fifo(20, g.n);
        for (int t = 0; t < std::min(ITR_run, it_left); t++) {
            double T = linear_cooling(T0, T1, t, iters);
            int Nc = count_pos(gains); int q = qmax_push(fifo, Nc);
            if (!(Nc > q)) mn_candidates(gains, T, rng, cands); else pm_candidates(gains, cands);
            sample_k(cands, kb, rng, chosen); if (chosen.empty()) chosen.assign(1, argmax(gains));
            flip_seq(g, s, gains, chosen);
            long cv = cut_value(g, s); if (cv > best) best = cv;
        }
        it_left -= std::min(ITR_run, it_left);
    }
    return {best, cut_value(g, s)};
}

static uint64_t subseed(const std::string &algo, int trial, uint64_t base) {   // FNV-1a of "algo|trial|#base", then splitmix64
    std::string key = algo + "|" + std::to_string(trial) + "|#" + std::to_string(base);
    uint64_t h = 1469598103934665603ull; for (unsigned char c : key) { h ^= c; h *= 1099511628211ull; }
    h += 0x9E3779B97F4A7C15ull; h = (h ^ (h >> 30)) * 0xBF58476D1CE4E5B9ull; h = (h ^ (h >> 27)) * 0x94D049BB133111EBull; return h ^ (h >> 31);
}

int main(int argc, char **argv) {
    try {
        if (argc < 6) { fprintf(stderr, "usage: reaim_mcp GRAPH ALGO TRIALS TRIAL0 BASESEED [ITERS K T0 T1]\n"); return 2; }
        Graph g = load(argv[1]);
        std::string algo = argv[2]; int trials = atoi(argv[3]), trial0 = atoi(argv[4]); uint64_t base = strtoull(argv[5], nullptr, 10);
        int iters = argc > 6 ? atoi(argv[6]) : 4096, k = argc > 7 ? atoi(argv[7]) : 16;
        double T0 = argc > 8 ? atof(argv[8]) : 1.0, T1 = argc > 9 ? atof(argv[9]) : 0.1;
        for (int t = trial0; t < trial0 + trials; t++) {
            Rng rng(subseed(algo, t, base));
            auto a = std::chrono::steady_clock::now();
            Result r = run(g, algo, iters, k, T0, T1, rng);
            double el = std::chrono::duration<double>(std::chrono::steady_clock::now() - a).count();
            printf("%s,%d,%ld,%ld,%.6f\n", algo.c_str(), t, r.best, r.final_, el);
            fflush(stdout);
        }
        return 0;
    } catch (const std::exception &e) { fprintf(stderr, "ERROR: %s\n", e.what()); return 1; }
}

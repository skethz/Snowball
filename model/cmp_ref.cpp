// cmp_ref.cpp: bit-exact check of the cycle-level model (snowball_model.cpp) against the formal reference sbw::run (sbw_ref.hpp).
// For each run ID: seeds, final spins, flip count and cut must be identical.
// The reference has N = 16 * SBW_G spins (default 125 groups, N = 2,000); build with -DSBW_G=50 for the N = 800 Gset graphs.
// Build: c++ -std=c++17 -O3 -o cmp_ref cmp_ref.cpp   (or make cmp_ref cmp_ref_g50)
// Usage: cmp_ref graph schedule K ED mode(0 roulette-wheel, 1 random scan) M PV lat lat_far id0 n
#include "sbw_ref.hpp"
#define SNOWBALL_MODEL_NO_MAIN
#include "snowball_model.cpp"
#include <cstdio>
#include <cstdlib>
#include <thread>
#include <atomic>
int main(int argc, char **argv) {
    if (argc != 12) { fprintf(stderr, "usage: cmp_ref graph schedule K ED mode M PV lat lat_far id0 n\n"); return 1; }
    const char *gf = argv[1], *sf = argv[2]; const int K = atoi(argv[3]), ED = atoi(argv[4]), mode = atoi(argv[5]), M = atoi(argv[6]), PV = atoi(argv[7]),
        lat = atoi(argv[8]), latf = atoi(argv[9]); const long id0 = atol(argv[10]); const int n = atoi(argv[11]);
    // formal reference: dense graph and schedule read with sbw's own reader
    sbw::Graph rg; { FILE *f = fopen(gf, "r"); int nn; long m; if (!f || fscanf(f, "%d %ld", &nn, &m) != 2 || nn != sbw::N) return 2; rg.w.assign(size_t(sbw::N) * sbw::N, 0);
        for (long e = 0; e < m; e++) { int i, j, w; if (fscanf(f, "%d %d %d", &i, &j, &w) != 3) return 3; rg.w[size_t(i - 1) * sbw::N + j - 1] = int8_t(w); rg.w[size_t(j - 1) * sbw::N + i - 1] = int8_t(w); rg.sumw += w; }
        fclose(f); }
    sbw::Schedule rs; if (!sbw::read_schedule(sf, rs)) return 4;
    sbw::Params rp; rp.K = K; rp.stage_len = std::max(1, K / sbw::NST); rp.fourT = rs.fourT; rp.qs = rs.qs; rp.qc = rs.qc; rp.echo_delay = ED;
    rp.lat = lat; rp.lat_far = latf; rp.mode = mode; rp.mprop = M; rp.pvar = PV;
    // cycle-level model: sparse graph and its own reader
    gsbw::Graph gg; if (!gsbw::load_graph(gf, gg) || gg.n != sbw::N || gg.G != sbw::G) return 5;
    gsbw::Params gp; gp.K = K; gp.stage_len = std::max(1, K / gsbw::NST); gp.ED = ED; gp.lat = lat; gp.lat_far = latf; gp.mode = mode; gp.mprop = M; gp.pvar = PV;
    if (!gsbw::read_schedule(sf, gp.sc)) return 6;
    std::vector<int> same_seed(n), same_s(n), same_f(n); std::vector<long> rf(n), gfl(n), rc(n), gc(n);
    std::atomic<int> nx(0); std::vector<std::thread> th;
    for (unsigned k = 0; k < std::thread::hardware_concurrency(); k++) th.emplace_back([&] { for (;;) { int i = nx++; if (i >= n) break;
        auto rseed = sbw::seeds(uint64_t(id0 + i)); auto gseed = gsbw::seeds(uint64_t(id0 + i), gg.np, gg.G); same_seed[i] = rseed == gseed;
        auto a = sbw::run(rg, rp, rseed); auto b = gsbw::run(gg, gp, gseed);
        same_s[i] = a.s == b.s; rf[i] = a.flips; gfl[i] = b.flips; same_f[i] = a.flips == b.flips; rc[i] = rg.cut(a.s); gc[i] = gg.cut(b.s); } });
    for (auto &t : th) t.join();
    int ok = 0;
    for (int i = 0; i < n; i++) { bool good = same_seed[i] && same_s[i] && same_f[i] && rc[i] == gc[i]; ok += good;
        printf("id %ld seeds %s spins %s flips ref %ld new %ld cut ref %ld new %ld %s\n", id0 + i, same_seed[i] ? "same" : "DIFF", same_s[i] ? "same" : "DIFF", rf[i], gfl[i], rc[i], gc[i], good ? "OK" : "MISMATCH"); }
    printf("%s: %d/%d trials identical (mode %d, K %d, ED %d, M %d, PV %d, lat %d/%d, schedule %s)\n", ok == n ? "PASS" : "FAIL", ok, n, mode, K, ED, M, PV, lat, latf, sf);
    return ok == n ? 0 : 7;
}

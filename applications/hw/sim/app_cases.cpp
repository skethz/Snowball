// Problems of the RTL simulation cases (hw/sim/run_app_sim.sh), written as problem
// files (hw/host/problem.hpp) for app_gen. Every case runs the held-out IDs RunIds(1, 1, 990100).take(3) (common/ids.py);
// f1 runs two seed-fault IDs first.
// usage: app_cases CASE OUT.prob       CASE: a1 a2 b1 edge f1 pack bsize
// stdout: "G B HW XB K" of the problem. Exit 2: bad arguments; 4: the problem fails validate() (it would not load).
//   case   G  B  HW XB n     K    mode       content
//   a1     8  1  9  1  128   800  RW         +-1/0 couplings density 0.3, local field |h| <= 100
//   a2     8  1  9  1  123   800  RS M 8     as a1, n = 123 (5 padding spins)
//   b1     8  6  15 7  128   800  RW         w uniform -63..63 with half zeros, no local field
//   edge   8  6  15 7  128   800  RW         as b1, plus 16 rows with sum_j |w_ij| + |h_i| + 1 in 2^14 - 3 .. 2^14 - 1 (large
//                                            local fields; rows 1 and 65 reach hs = +-(2^14 - 1)); fourT = 4095 * 2^7 in every
//                                            stage; q = -2048 * 2^7 and 2047 * 2^7 on alternate stages (qs and qc opposite)
//   f1     8  1  9  1  128   400  RW         as a1; IDs: FAULT_G8 (spin seed k = 123 is zero: command 7, then command 6), the
//                                            group-seed fault ID of group_fault_g8() (k = 16 G + 3 = 131, group 3: the range
//                                            [16 G, 17 G) that NV = 17 G adds), then the three held-out IDs
//   pack   96 1  13 1  1316  300  RS M 8     four copies of a 329-spin +-1/0 problem (density 0.1, |h| <= 20): the copy
//                                            boundaries 329, 658, 987 lie inside groups; slots 1316 .. 1535 are padding
//   bsize  43 6  18 7  688   300  RW         w uniform -63..63 with half zeros, |h| <= 500
// B = 1 schedules use the XB bit (fourT above 4095) and hold the q extremes -4096 / 4095 of XB = 1 in stages 1 and 2.
#include "app_beats.hpp"
#include "sbw_test_ids.hpp"    // sbw::zero_seed_id (test helper: inverts the splitmix64 finalizer)
#include <cstdio>
#include <cstring>
#include <string>
using namespace app;

// The smallest trial ID with seed_direct(id, k) == 0 for some k < 17 * 8 (k = 123, the spin seed of slot 123). Found with
// `app_gen --find-fault 8`; checked below with app::seed_fault.
constexpr uint64_t FAULT_G8 = 30724653;
// An ID whose only zero seed below 17 * 8 is the group seed k = 16 * 8 + 3 (group 3). Scanning IDs would take ~2^32 / 8 tries,
// so sbw::zero_seed_id constructs it; low words are tried in order until the ID is non-negative and no other seed is zero.
constexpr int GROUP_FAULT_K = 16 * 8 + 3;
static int64_t group_fault_g8() {
    for (uint32_t low = 0x9ABCDEF1u;; low++) {
        const uint64_t id = sbw::zero_seed_id(GROUP_FAULT_K, low); if (id >> 63) continue;
        int first = -1, cnt = 0;
        for (int k = 0; k < 17 * 8; k++) if (sbw::seed_direct(id, k) == 0) { cnt++; if (first < 0) first = k; }
        if (cnt == 1 && first == GROUP_FAULT_K) return int64_t(id);
    }
}

static uint64_t z = 0;
static uint64_t rnd() { return sbw::splitmix(z); }
static int uni(int lo, int hi) { return lo + int(rnd() % uint64_t(hi - lo + 1)); }

// +-1/0 couplings (nonzero with probability d, sign 50/50) and a local field uniform in -hmax..hmax, n x n block at offset o
static void pm1(Problem &p, int o, int m, double d, int hmax) {
    const int n = p.n;
    for (int i = 0; i < m; i++) for (int j = i + 1; j < m; j++) if (double(rnd() % 1000000) < d * 1e6) {
        const int16_t v = (rnd() & 1) ? 1 : -1; p.w[size_t(o + i) * n + o + j] = p.w[size_t(o + j) * n + o + i] = v; }
    for (int i = 0; i < m; i++) p.hf[o + i] = uni(-hmax, hmax);
}
// B-plane couplings: zero with probability 1/2, else magnitude uniform in 1 .. 2^B - 1 with a random sign; local field
// uniform in -hmax..hmax
static void wide(Problem &p, int hmax) {
    const int n = p.n, wmax = (1 << p.geo.B) - 1;
    for (int i = 0; i < n; i++) for (int j = i + 1; j < n; j++) { if (rnd() & 1) continue;
        const int16_t v = int16_t(uni(1, wmax) * ((rnd() & 1) ? -1 : 1)); p.w[size_t(i) * n + j] = p.w[size_t(j) * n + i] = v; }
    for (int i = 0; i < n; i++) p.hf[i] = hmax ? uni(-hmax, hmax) : 0;
}
// geometric T0 -> T1 over the 256 stages (fourT = 64 T, Q.4, clamped to 1 .. 4095 * 2^XB); qs falls from 6 to -20 and qc
// from 25 to 1 (field units, as sbw_gen.cpp), times scale, the sign of qs alternating per stage when alt
static void sched(Problem &p, double T0, double T1, int scale, bool alt) {
    const long fmax = 4095L << p.geo.XB;
    p.fourT.resize(NST); p.qs.resize(NST); p.qc.resize(NST);
    for (int k = 0; k < NST; k++) {
        const double T = T0 * std::pow(T1 / T0, double(k) / (NST - 1));
        p.fourT[k] = int32_t(std::min<long>(fmax, std::max<long>(1, std::lround(64.0 * T))));
        p.qs[k] = (96 - (k * 416) / (NST - 1)) * scale * ((alt && k % 2) ? -1 : 1);
        p.qc[k] = (400 - (k * 384) / (NST - 1)) * scale; }
}
// the extremes of the XB threshold range in stages 1 and 2: fourT = 4095 * 2^XB, q = -2048 * 2^XB and 2047 * 2^XB
static void extremes(Problem &p) {
    const int32_t fmax = 4095 << p.geo.XB, qlo = -(2048 << p.geo.XB), qhi = (2048 << p.geo.XB) - 1;
    p.fourT[1] = p.fourT[2] = fmax; p.qs[1] = qlo; p.qc[1] = qhi; p.qs[2] = qhi; p.qc[2] = qlo;
}

int main(int argc, char **argv) {
    if (argc != 3) { fprintf(stderr, "usage: app_cases a1|a2|b1|edge|f1|pack|bsize OUT.prob\n"); return 2; }
    const std::string c = argv[1];
    Problem p; int G, B;
    if (c == "a1" || c == "a2" || c == "f1") { G = 8; B = 1; p.n = c == "a2" ? 123 : 128; p.K = c == "f1" ? 400 : 800; }
    else if (c == "b1" || c == "edge") { G = 8; B = 6; p.n = 128; p.K = 800; }
    else if (c == "pack") { G = 96; B = 1; p.n = 4 * 329; p.K = 300; }
    else if (c == "bsize") { G = 43; B = 6; p.n = 688; p.K = 300; }
    else { fprintf(stderr, "app_cases: unknown case %s\n", c.c_str()); return 2; }
    p.geo = {G, B, hw_rule(B, G), xb_rule(B)};
    p.w.assign(size_t(p.n) * p.n, 0); p.hf.assign(p.n, 0);
    p.mode = 0; p.mprop = 1; p.pvar = 0; p.ED = 12; p.lat = LAT; p.lat_far = LAT_FAR;
    z = 0x5A0C0000 + uint64_t(c[0]) * 256 + uint64_t(c.back());
    if (c == "a1" || c == "a2" || c == "f1") {
        pm1(p, 0, p.n, 0.3, 100); sched(p, 80.0, 0.5, 1, false); extremes(p);
        if (c == "a2") { p.mode = 1; p.mprop = 8; p.pvar = 1; }
    } else if (c == "b1") {
        wide(p, 0); sched(p, 1500.0, 8.0, 64, true); p.ED = 20;
    } else if (c == "edge") {
        wide(p, 0);
        const int n = p.n, T = (1 << (p.geo.HW - 1)) - 1;         // 2^14 - 1
        auto zero_row = [&](int i) { for (int j = 0; j < n; j++) p.w[size_t(i) * n + j] = p.w[size_t(j) * n + i] = 0; };
        auto set = [&](int i, int j, int v) { p.w[size_t(i) * n + j] = p.w[size_t(j) * n + i] = int16_t(v); };
        const int iso[2] = {1, 65}, big[2] = {0, 64}, cl[2] = {2, 66};   // isolated rows; rows coupled to all others at |w| 63; clusters of 6
        for (int r : iso) zero_row(r);
        for (int h = 0; h < 2; h++) for (int i = cl[h]; i < cl[h] + 6; i++) zero_row(i);
        for (int h = 0; h < 2; h++) for (int i = cl[h]; i < cl[h] + 6; i++) for (int j = i + 1; j < cl[h] + 6; j++) set(i, j, (rnd() & 1) ? 63 : -63);
        auto edge_row = [&](int i) { return i == 1 || i == 65 || (i >= 2 && i < 8) || (i >= 66 && i < 72); };
        for (int b : big) { zero_row(b); for (int j = 0; j < n; j++) if (j != b && !edge_row(j)) set(b, j, (rnd() & 1) ? 63 : -63); }
        int d = 0;
        for (int i = 0; i < n; i++) if (edge_row(i) || i == 0 || i == 64) {
            long s = 0; for (int j = 0; j < n; j++) s += std::abs(int(p.w[size_t(i) * n + j]));
            const int delta = (i == 1 || i == 65) ? 0 : d++ % 3;                 // row sum T - delta, delta in 0..2
            const int sgn = (i == 0 || i == 1 || (i >= 2 && i < 8 && i % 2 == 0) || (i >= 66 && i % 2 == 1)) ? 1 : -1;
            p.hf[i] = int32_t(sgn * (T - delta - 1 - s)); }
        const int32_t fmax = 4095 << p.geo.XB, qlo = -(2048 << p.geo.XB), qhi = (2048 << p.geo.XB) - 1;
        p.fourT.assign(NST, fmax); p.qs.resize(NST); p.qc.resize(NST);
        for (int k = 0; k < NST; k++) { p.qs[k] = k % 2 ? qhi : qlo; p.qc[k] = k % 2 ? qlo : qhi; }
    } else if (c == "pack") {
        const int m = 329; Problem b; b.n = m; b.w.assign(size_t(m) * m, 0); b.hf.assign(m, 0); pm1(b, 0, m, 0.1, 20);
        for (int r = 0; r < 4; r++) for (int i = 0; i < m; i++) { p.hf[r * m + i] = b.hf[i];
            for (int j = 0; j < m; j++) p.w[size_t(r * m + i) * p.n + r * m + j] = b.w[size_t(i) * m + j]; }
        sched(p, 60.0, 0.5, 1, false); extremes(p); p.mode = 1; p.mprop = 8; p.pvar = 1;
    } else {                                                                  // bsize
        wide(p, 500); sched(p, 3000.0, 15.0, 64, true); p.ED = 16;
    }
    const int64_t held = int64_t((3ull << 55) | (990100ull << 31));          // RunIds(1, 1, 990100): ((2 app + split) << 55) | (instance << 31)
    if (c == "f1") { if (!seed_fault(FAULT_G8, 8)) { fprintf(stderr, "app_cases: FAULT_G8 has no zero seed below 17 * 8\n"); return 4; }
        const int64_t gf = group_fault_g8();
        if (!seed_fault(uint64_t(gf), 8)) { fprintf(stderr, "app_cases: the group-fault ID has no zero seed\n"); return 4; }
        fprintf(stderr, "f1: seed-fault IDs %llu (k = 123, spin seed) and %lld (k = %d, group seed of group %d)\n",
                (unsigned long long)FAULT_G8, (long long)gf, GROUP_FAULT_K, GROUP_FAULT_K - 16 * 8);
        p.ids.push_back(int64_t(FAULT_G8)); p.ids.push_back(gf); }
    for (int k = 0; k < 3; k++) p.ids.push_back(held + k);
    const std::string e = validate(p);
    if (!e.empty()) { fprintf(stderr, "app_cases %s: %s\n", c.c_str(), e.c_str()); return 4; }
    const std::string w = write_problem(argv[2], p);
    if (!w.empty()) { fprintf(stderr, "app_cases: %s\n", w.c_str()); return 2; }
    printf("%d %d %d %d %d\n", p.geo.G, p.geo.B, p.geo.HW, p.geo.XB, p.K);
    return 0;
}

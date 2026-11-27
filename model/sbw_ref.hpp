// Snowball-W (image c and later; image e adds seeds_direct / seed_fault / Graph::energy): bit-exact reference of the group-parallel Snowball engine with history-dependent inertia.
// The RTL must reproduce this exactly. (The reference of image a, constant inertia, is kept in image_a_src/.)
//
// N = 2000 spins in G = 125 groups of GS = 16 consecutive spins. Signed cut C = (sum(w) - H)/2, H = sum_{i<j} w_ij s_i s_j.
// Stored field  hs_i = sum_{j != i} w_ij s_j + s_i   (a +1 self term keeps the single-rail update exact).
// One clock cycle t = 0..K-1, stage st = min(t / stage_len, 255):
//   every spin:   x_i = xorshift32(x_i);  U = (x_i >> 16) - 32768;
//                 q_i = qs[st] if s_i equals its value ED cycles ago (the initial value for t < ED), else qc[st]
//                 thr_i = floor((U * fourT[st] + q_i * 65536) / 2^20) + 1                  (fourT, qs, qc in Q.4; qs, qc signed)
//                 yes_i = s_i * hs_i > thr_i                                               (clipped-linear Glauber rule with inertia q_i)
//   every group:  y_g = xorshift32(y_g);  o = y_g >> 28
//     parallel mode:     apply the first yes spin at or cyclically after o: s <- -s at once
//     random-scan mode:  proposals k_0..k_{M-1} (M = mprop, 1..8): pvar 0: k_j = bits [31-4j : 28-4j] of y_g;
//                        pvar 1: k_j = (o + j * d) mod 16 with the odd stride d = 2 * ((y_g >> 24) & 7) + 1 (distinct sites);
//                        apply the first proposal whose spin says yes (k_0 = o, so M = 1 is the image-c random scan)
//   fields:       the column updates of flips decided in cycle t are visible to decisions from cycle t + lat on within a half
//                 of the groups (g < GH, g >= GH) and from cycle t + lat_far on across the halves.
// Fixed-point only; no floating point in the engine.
#pragma once
#include <cstdint>
#include <vector>
#include <array>
#include <algorithm>
#include <cmath>
namespace sbw {
#ifndef SBW_G
#define SBW_G 125
#endif
constexpr int GS = 16, G = SBW_G, N = G * GS, NST = 256;
inline uint32_t xs32(uint32_t x) { x ^= x << 13; x ^= x >> 17; x ^= x << 5; return x; }
inline uint64_t splitmix(uint64_t &z) { z += 0x9E3779B97F4A7C15ull; uint64_t r = z; r = (r ^ (r >> 30)) * 0xBF58476D1CE4E5B9ull; r = (r ^ (r >> 27)) * 0x94D049BB133111EBull; return r ^ (r >> 31); }
// seeds for one trial: N spin generators then G group generators, all non-zero
inline std::vector<uint32_t> seeds(uint64_t trial_id) {
    std::vector<uint32_t> v(N + G); uint64_t z = trial_id * 0xD1342543DE82EF95ull + 0x5B5A57574F4E0001ull;
    for (auto &x : v) { do x = uint32_t(splitmix(z) >> 32); while (x == 0); }
    return v;
}
// ---- image e: seeds generated on the card. Output k of the splitmix64 stream of a trial is mix64(z0 + (k + 1) * gamma),
// z0 = id * SEED_M + SEED_A, so every output can be computed independently. The card evaluates outputs 0..N+G-1 directly,
// without the zero skip of seeds(): seeds_direct(id) == seeds(id) unless one of them is zero (seed_fault(id), probability
// (N+G) / 2^32 = 4.9e-7 per trial); the card then flags the run and the host repeats it with explicit seeds (command 6).
constexpr uint64_t SEED_M = 0xD1342543DE82EF95ull, SEED_A = 0x5B5A57574F4E0001ull, SEED_GAMMA = 0x9E3779B97F4A7C15ull;
inline uint64_t mix64(uint64_t r) { r = (r ^ (r >> 30)) * 0xBF58476D1CE4E5B9ull; r = (r ^ (r >> 27)) * 0x94D049BB133111EBull; return r ^ (r >> 31); }
inline uint32_t seed_direct(uint64_t trial_id, int k) { return uint32_t(mix64(trial_id * SEED_M + SEED_A + uint64_t(k + 1) * SEED_GAMMA) >> 32); }
inline std::vector<uint32_t> seeds_direct(uint64_t trial_id) { std::vector<uint32_t> v(N + G); for (int k = 0; k < N + G; k++) v[k] = seed_direct(trial_id, k); return v; }
inline bool seed_fault(uint64_t trial_id) { for (int k = 0; k < N + G; k++) if (seed_direct(trial_id, k) == 0) return true; return false; }
struct Graph {
    std::vector<int8_t> w; long sumw = 0;                         // dense, w[i*N+j], zero diagonal
    int cut(const std::vector<int8_t> &s) const {
        long H = 0; for (int i = 0; i < N; i++) { int a = 0; const int8_t *r = &w[size_t(i) * N]; for (int j = 0; j < N; j++) a += r[j] * s[j]; H += a * s[i]; }
        return int((sumw - H / 2) / 2);
    }
    // image e: H = sum_i s_i f_i (f_i = sum_j w_ij s_j), the value the card returns; cut(s) == cut_from_energy(energy(s))
    long energy(const std::vector<int8_t> &s) const {
        long H = 0; for (int i = 0; i < N; i++) { int a = 0; const int8_t *r = &w[size_t(i) * N]; for (int j = 0; j < N; j++) a += r[j] * s[j]; H += a * s[i]; }
        return H;
    }
    int cut_from_energy(long H) const { return int((sumw - H / 2) / 2); }
};
struct Params {
    int K = 6000;                 // cycles
    int stage_len = 23;           // cycles per stage
    std::vector<uint16_t> fourT;  // NST entries, Q.4 of 4T (1..4095)
    std::vector<int16_t> qs, qc;  // NST entries each, signed Q.4 (-2048..2047): inertia of unchanged / changed spins
    int echo_delay = 3;           // ED, 3..66
    int lat = 4;                  // field latency in cycles within a half
    int lat_far = 0;              // across the halves (0: same as lat)
    int mode = 0;                 // 0 parallel (every spin decides), 1 random scan (mprop proposals per group and cycle)
    int mprop = 1;                // random scan: proposals per group and cycle, 1..8
    int pvar = 0;                 // random scan: 0 nibbles of y_g, 1 odd stride from o
};
struct Result { std::vector<int8_t> s; long flips = 0; };
inline Result run(const Graph &g, const Params &p, const std::vector<uint32_t> &seed) {
    std::vector<uint32_t> x(seed.begin(), seed.begin() + N), y(seed.begin() + N, seed.end());
    std::vector<int8_t> s(N); std::vector<int16_t> hs(N);
    for (int i = 0; i < N; i++) s[i] = (x[i] >> 31) ? 1 : -1;                     // initial spins from the seed's top bit
    for (int i = 0; i < N; i++) { int a = 0; const int8_t *r = &g.w[size_t(i) * N]; for (int j = 0; j < N; j++) a += r[j] * s[j]; hs[i] = int16_t(a + s[i]); }
    const int GH = (G + 1) / 2, latf = p.lat_far > 0 ? p.lat_far : p.lat, H = std::max(p.lat, latf), ED = p.echo_delay;
    std::vector<std::array<int16_t, G>> hist(H);                                  // hist[t % H][g]: flip (index*2 + (new spin > 0)) or -1
    for (auto &a : hist) a.fill(-1);
    std::vector<std::vector<int8_t>> shist(ED, s);                                // spin values at the start of the last ED cycles
    Result res;
    auto land = [&](int tc, bool same) {                                          // flips decided in cycle tc, to the same or the other half
        if (tc < 0) return;
        const auto &a = hist[tc % H];
        for (int gi = 0; gi < G; gi++) { int e = a[gi]; if (e < 0) continue; int j = e >> 1, sj = (e & 1) ? 1 : -1; const int8_t *r = &g.w[size_t(j) * N];
            bool low = gi < GH; int i0 = (low == same) ? 0 : GH * GS, i1 = (low == same) ? GH * GS : N;
            for (int i = i0; i < i1; i++) hs[i] += 2 * r[i] * sj;
            if (same) hs[j] += 2 * sj; }
    };
    for (int t = 0; t < p.K; t++) {
        land(t - p.lat, true); land(t - latf, false);
        int st = t / p.stage_len; if (st >= NST) st = NST - 1;
        const int32_t fT = p.fourT[st], qS = p.qs[st], qC = p.qc[st];
        std::vector<int8_t> &sold = shist[t % ED];                                // values at the start of cycle t - ED
        const std::vector<int8_t> snow = s;                                       // values at the start of this cycle
        std::array<int16_t, G> out;
        for (int gi = 0; gi < G; gi++) {
            y[gi] = xs32(y[gi]); const int o = int(y[gi] >> 28); uint32_t yes = 0;
            for (int k = 0; k < GS; k++) { int i = gi * GS + k; x[i] = xs32(x[i]);
                const int32_t U = int32_t(x[i] >> 16) - 32768;
                const int32_t qe = (s[i] == sold[i]) ? qS : qC;
                const int32_t thr = ((U * fT + qe * 65536) >> 20) + 1;            // arithmetic shift = floor
                bool yv = s[i] * hs[i] > thr;
                yes |= uint32_t(yv) << k; }
            int pick = -1;
            if (p.mode == 1) { const int d = int((y[gi] >> 24) & 7) * 2 + 1;
                for (int j = 0; j < p.mprop; j++) { int k = p.pvar ? (o + j * d) & (GS - 1) : int((y[gi] >> (28 - 4 * j)) & 15); if (yes >> k & 1) { pick = k; break; } } }
            else for (int d = 0; d < GS; d++) { int k = (o + d) & (GS - 1); if (yes >> k & 1) { pick = k; break; } }
            if (pick < 0) { out[gi] = -1; continue; }
            int i = gi * GS + pick; s[i] = -s[i]; out[gi] = int16_t(i * 2 + (s[i] > 0)); res.flips++;
        }
        hist[t % H] = out;
        sold = snow;
    }
    res.s = s; return res;
}
// ---- schedule files: NST lines "fourT qs qc" (lines starting with # are comments)
struct Schedule { std::vector<uint16_t> fourT; std::vector<int16_t> qs, qc; };
inline bool read_schedule(const char *path, Schedule &sc) {
    FILE *f = fopen(path, "r"); if (!f) return false; char line[256];
    while (fgets(line, sizeof line, f)) { if (line[0] == '#' || line[0] == '\n') continue; int a, b, c; if (sscanf(line, "%d %d %d", &a, &b, &c) != 3) { fclose(f); return false; }
        if (a < 1 || a > 4095 || b < -2048 || b > 2047 || c < -2048 || c > 2047) { fclose(f); return false; }
        sc.fourT.push_back(uint16_t(a)); sc.qs.push_back(int16_t(b)); sc.qc.push_back(int16_t(c)); }
    fclose(f); return sc.fourT.size() == size_t(NST);
}
// geometric temperature T0 -> T1 with constant inertia q (no history dependence): the image-a behaviour
inline Schedule constant_q(double T0, double T1, double q) {
    Schedule sc; sc.fourT.resize(NST); sc.qs.assign(NST, int16_t(std::lround(q * 16))); sc.qc = sc.qs;
    for (int k = 0; k < NST; k++) { double T = T0 * std::pow(T1 / T0, double(k) / (NST - 1)); long v = std::lround(64.0 * T); sc.fourT[k] = uint16_t(v > 4095 ? 4095 : v < 1 ? 1 : v); }
    return sc;
}
}

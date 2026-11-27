// Command beats for the Snowball-W core (8 x 64-bit words per 512-bit beat, word 0 = bits 63:0). Image d format (image c plus [58:56] mprop - 1, [59] pvar in PARAM);
// image e adds the run command 7 (seeds generated on the card from the trial ID) and the summary result beat (both run commands).
#pragma once
#include "sbw_ref.hpp"
#include <array>
namespace sbw {
using Beat = std::array<uint64_t, 8>;
inline void setbits(Beat &b, int lo, int n, uint64_t v) { for (int k = 0; k < n; k++) if (v >> k & 1) b[(lo + k) / 64] |= 1ull << ((lo + k) % 64); }
inline std::vector<Beat> graph_beats(const Graph &g) {
    std::vector<Beat> out;
    for (int i = 0; i < N; i++) for (int a = 32; a < 64; a++) { Beat b{}; setbits(b, 504, 8, 1); setbits(b, 480, 11, i); setbits(b, 472, 6, a);
        int sig = (a >> 4) & 1, sel = a & 15;
        for (int gi = 0; gi < G; gi++) { int j = gi * GS + sel; int wb = (i == j) || g.w[size_t(i) * N + j] > 0; if (wb == sig) setbits(b, gi, 1, 1); }
        out.push_back(b); }
    for (int c = 0; c < G; c++) { Beat b{}; setbits(b, 504, 8, 2); setbits(b, 480, 8, c);
        for (int k = 0; k < GS; k++) { int i = c * GS + k, a = 1; for (int j = 0; j < N; j++) a += g.w[size_t(i) * N + j]; setbits(b, k * 12, 12, uint64_t(a) & 0xFFF); }
        out.push_back(b); }
    return out;
}
inline std::vector<Beat> param_beats(const Params &p) {
    std::vector<Beat> out; Beat b{}; setbits(b, 504, 8, 3); setbits(b, 0, 20, p.K); setbits(b, 20, 16, p.stage_len); setbits(b, 46, 1, p.mode); setbits(b, 48, 6, p.echo_delay - 3); setbits(b, 56, 3, p.mprop - 1); setbits(b, 59, 1, p.pvar); out.push_back(b);
    for (int base = 0; base < 16; base++) { Beat t{}; setbits(t, 504, 8, 4); setbits(t, 480, 8, base);
        for (int k = 0; k < 16; k++) setbits(t, k * 12, 12, p.fourT[base * 16 + k]); out.push_back(t); }
    for (int base = 0; base < 16; base++) { Beat t{}; setbits(t, 504, 8, 5); setbits(t, 480, 8, base);
        for (int k = 0; k < 16; k++) { setbits(t, k * 24, 12, uint64_t(p.qs[base * 16 + k]) & 0xFFF); setbits(t, k * 24 + 12, 12, uint64_t(p.qc[base * 16 + k]) & 0xFFF); } out.push_back(t); }
    return out;
}
inline std::vector<Beat> run_beats(const std::vector<uint32_t> &seed) {
    std::vector<Beat> out; Beat b{}; setbits(b, 504, 8, 6); out.push_back(b);
    for (size_t base = 0; base < seed.size(); base += 16) { Beat s{}; for (int k = 0; k < 16 && base + k < seed.size(); k++) setbits(s, k * 32, 32, seed[base + k]); out.push_back(s); }
    return out;
}
constexpr int RES_BEATS = (N + 511) / 512 + 1;   // spin beats + flips (image e: + summary fields, see below)
// ---- image e
// Run command 7: [511:504] = 7, [63:0] = trial ID. The card generates seeds_direct(id) (16 per cycle) and runs as after command 6.
inline Beat runid_beat(uint64_t trial_id) { Beat b{}; setbits(b, 504, 8, 7); b[0] = trial_id; return b; }
// Result of either run command: RES_BEATS - 1 spin beats (bit i = spin i, 1 = +1), then the summary beat
//   [30:0] flips   [31] seed fault (command 7: a generated seed was zero; repeat the trial with command 6)
//   [63:32] H = sum_i s_i f_i (signed; cut = (sumw - H/2) / 2)   [127:64] trial ID (command 7, else 0)   [135:128] run command
// The image-d host reads only bits [31:0] of the summary beat, which are unchanged (flips < 2^27).
struct Summary { long flips = 0; bool fault = false; long H = 0; uint64_t id = 0; int op = 0; };
inline Beat summary_beat(const Summary &m) {
    Beat b{}; setbits(b, 0, 31, uint64_t(m.flips)); setbits(b, 31, 1, m.fault); setbits(b, 32, 32, uint64_t(uint32_t(int32_t(m.H)))); b[1] = m.id; setbits(b, 128, 8, uint64_t(m.op)); return b;
}
inline Summary parse_summary(const uint64_t *w) {    // w: the first three 64-bit words of the summary beat (w[2] only for op)
    Summary m; m.flips = long(w[0] & 0x7FFFFFFFu); m.fault = (w[0] >> 31) & 1; m.H = long(int32_t(uint32_t(w[0] >> 32))); m.id = w[1]; m.op = int(w[2] & 0xFF); return m;
}
}

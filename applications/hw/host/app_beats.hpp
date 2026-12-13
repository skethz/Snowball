// Beat contract of the two configurations (1,536 spins: G 96, B 1, HW 13, XB 1; 688 spins: G 43, B 6, HW 18, XB 7) and of any
// geometry of the parameterized RTL: the command beats the host writes and the result beats the card returns. The single source
// for the test-vector generator (hw/sim/app_gen.cpp), the board host (hw/host/host_app.cpp) and the mock device
// (hw/host/mock/mock_ami.cpp). A beat is 512 bits as 8 x 64-bit words, word 0 = bits 63:0. Opcode at [511:504]; otherwise as
// the K2000 image (sbw_beats.hpp) unless stated. Geometry and problem: problem.hpp. Slots 0..16G-1; slots n..16G-1 are padding.
//
// op1 couplings: [499:496] plane p = 2b + sgn (b < B; sgn 0 = positive, 1 = negative), [495:480] slot i, [477:472] address
//     a in [32, 64): sigma = (a >> 4) & 1, s_new = sigma ? +1 : -1, sel = a & 15. Bit g (g < G) = bit b of |w'_ij|,
//     j = 16 g + sel, when sign(w'_ij s_new) matches sgn (positive for sgn 0), else 0. w'_ij = w_ij (j != i, both real spins),
//     w'_ii = +1 for every slot (self cell, padding included), w' = 0 between a padding slot and any other slot. A flip of
//     spin j to s_new changes the stored field of spin i by 2 w'_ij s_new = 2 sum_b 2^b (P_b - N_b), P_b / N_b the bits of
//     the sgn 0 / sgn 1 cells of plane b at (i, a, g). Per problem the host writes all 2B x 16G x 32 beats, in the order
//     p, i, a (coupling_beats); every beat overwrites one address of one cell row, so nothing of an earlier problem remains.
// op2 H0: [487:480] group c; lane k (HW bits at k HW, two's complement) = H0_i, i = 16 c + k: the stored field of the
//     all-(+1) state, H0_i = sum_{j != i} w_ij + 1 + hf_i = sum_j w'_ij + hf_i; padding slots H0 = 1. G beats.
// op3 parameters: the fields of the K2000 image [19:0] K, [35:20] stage_len = max(1, K / 256), [46] mode, [53:48] ED - 3,
//     [58:56] mprop - 1, [59] pvar, plus [75:64] n. Slots with index >= n never say yes. One beat.
// op4 fourT: [487:480] beat index t (0..15); lane k (FW = 12 + XB bits at k FW, unsigned) = fourT[16 t + k]. 16 beats.
// op5 qs/qc: [487:480] beat index t (0..31); lane k < 8 (QW = 12 + XB, two's complement): qs[8 t + k] at k 2QW,
//     qc[8 t + k] at k 2QW + QW. 32 beats.
//     Load order of a problem (load_beats): op1, op2, op3, op4, op5.
// op6 run with explicit seeds: the op6 beat, then ceil(17G / 16) seed beats of 16 lanes of 32 bits (lane l of seed beat r =
//     seed 16 r + l; lanes from 17G on are 0). Seeds 0..16G-1 drive the spin generators of slots 0..16G-1, seeds
//     16G..17G-1 the group generators: run_seeds(id, G), the trial's splitmix stream without zeros = the model's
//     gsbw::seeds(id, 16 G, G).
// op7 run with on-card seeds: [63:0] trial ID; the card generates seed_direct(id, k) for k < 17G (sbw_ref.hpp) and flags a
//     seed fault if one of them is zero (seed_fault); the host then repeats the run with op6 and run_seeds(id, G).
// Field latency: LAT = 4 cycles within a half of the groups, LAT_FAR = 5 across the halves
//     [0, GH), [GH, G), GH = (G + 1) / 2 ; not in any beat.
// Result of op6 / op7: ceil(16G / 512) spin beats, then the summary beat.
//     Spin beat r, bit k = slot 512 r + k (1 = +1). All 16G slots are returned: a padding slot never flips and holds its
//     initial value, the top bit of its seed. Bits from 16G on are 0.
//     Summary: [30:0] flips, [31] seed fault (op7), [63:32] H (32-bit signed), [127:64] trial ID (op7; op6: 0),
//     [135:128] run command (6 or 7).
//     H = sum_i s_i (hs_i - s_i) over the 16G slots, hs the stored field after every flip has landed (field_H). With
//     hs_i = H0_i + sum_j w'_ij (s_j - 1) = sum_{j != i} w_ij s_j + s_i + hf_i, hs_i - s_i = sum_{j != i} w_ij s_j + hf_i
//     (0 for padding), so
//         H = 2 sum_{i<j} w_ij s_i s_j + sum_i hf_i s_i = 2 E - sum_i hf_i s_i,
//     E = sum_{i<j} w_ij s_i s_j + sum_i hf_i s_i the model's energy (sbm_run_batch final_e, gsbw::Graph::energy). With hf = 0
//     it is the H of the K2000 image, sum_i s_i f_i = 2 E. app_gen checks H = 2 E - sum_i hf_i s_i = field_H for every run.
#pragma once
#include "problem.hpp"
#include "sbw_ref.hpp"      // sbw::seed_direct, sbw::splitmix, SEED_M / SEED_A: the trial seed streams
#include <array>
#include <initializer_list>
#include <stdexcept>
#include <utility>
namespace app {
using Beat = std::array<uint64_t, 8>;
enum { OP_COUPLING = 1, OP_H0 = 2, OP_PARAM = 3, OP_FOURT = 4, OP_Q = 5, OP_RUN_SEEDS = 6, OP_RUN_ID = 7 };
constexpr int LAT = 4, LAT_FAR = 5;

inline void put(Beat &b, int lo, int n, uint64_t v) { for (int k = 0; k < n; k++) if (v >> k & 1) b[(lo + k) / 64] |= 1ull << ((lo + k) % 64); }
inline uint64_t get(const Beat &b, int lo, int n) { uint64_t v = 0; for (int k = 0; k < n; k++) v |= ((b[(lo + k) / 64] >> ((lo + k) % 64)) & 1) << k; return v; }
inline int64_t sget(const Beat &b, int lo, int n) { const uint64_t v = get(b, lo, n); return (v >> (n - 1) & 1) ? int64_t(v | (~0ull << n)) : int64_t(v); }   // n < 64
inline uint64_t low(int64_t v, int n) { return uint64_t(v) & ((1ull << n) - 1); }                                                                    // n < 64
inline int opcode(const Beat &b) { return int(get(b, 504, 8)); }
// true if b has no bit set outside the fields (lo, width)
inline bool only(const Beat &b, std::initializer_list<std::pair<int, int>> fields) {
    Beat m{}; for (auto f : fields) for (int k = 0; k < f.second; k++) m[(f.first + k) / 64] |= 1ull << ((f.first + k) % 64);
    for (int w = 0; w < 8; w++) if (b[w] & ~m[w]) return false;
    return true;
}

// ---- couplings and H0
// row i of w' over the 16 G slots
inline void wprime_row(const Problem &p, int i, std::vector<int> &row) {
    const int S = p.geo.slots(); row.assign(S, 0);
    if (i < p.n) for (int j = 0; j < p.n; j++) row[j] = p.w[size_t(i) * p.n + j];
    row[i] = 1;
}
// group bits of the coupling cells of plane pl, address a, for the slot whose w' row is row: bit g of out[g / 64]
inline void cell_bits(const Geometry &g, const std::vector<int> &row, int pl, int a, uint64_t out[2]) {
    const int b = pl >> 1, sgn = pl & 1, snew = (a >> 4 & 1) ? 1 : -1, sel = a & 15;
    out[0] = out[1] = 0;
    for (int gi = 0; gi < g.G; gi++) { const int v = row[gi * GS + sel];
        if (v && ((v * snew > 0) == (sgn == 0)) && (std::abs(v) >> b & 1)) out[gi >> 6] |= 1ull << (gi & 63); }
}
inline void coupling_beats(const Problem &p, std::vector<Beat> &out) {
    const Geometry &g = p.geo; std::vector<int> row;
    for (int pl = 0; pl < 2 * g.B; pl++) for (int i = 0; i < g.slots(); i++) { wprime_row(p, i, row);
        for (int a = 32; a < 64; a++) { Beat x{}; put(x, 504, 8, OP_COUPLING); put(x, 496, 4, uint64_t(pl)); put(x, 480, 16, uint64_t(i)); put(x, 472, 6, uint64_t(a));
            uint64_t c[2]; cell_bits(g, row, pl, a, c); x[0] = c[0]; x[1] = c[1]; out.push_back(x); } }
}
// H0 of every slot: sum_j w'_ij + hf_i (padding: 1)
inline std::vector<int64_t> h0_values(const Problem &p) {
    std::vector<int64_t> h(p.geo.slots(), 1);
    for (int i = 0; i < p.n; i++) { int64_t a = 1 + p.hf[i]; for (int j = 0; j < p.n; j++) a += p.w[size_t(i) * p.n + j]; h[i] = a; }
    return h;
}
inline void h0_beats(const Problem &p, std::vector<Beat> &out) {
    const auto h = h0_values(p); const int HW = p.geo.HW;
    for (int c = 0; c < p.geo.G; c++) { Beat x{}; put(x, 504, 8, OP_H0); put(x, 480, 8, uint64_t(c));
        for (int k = 0; k < GS; k++) put(x, k * HW, HW, low(h[c * GS + k], HW));
        out.push_back(x); }
}
// ---- parameters
inline void param_beats(const Problem &p, std::vector<Beat> &out) {
    Beat b{}; put(b, 504, 8, OP_PARAM); put(b, 0, 20, uint64_t(p.K)); put(b, 20, 16, uint64_t(p.stage_len())); put(b, 46, 1, uint64_t(p.mode));
    put(b, 48, 6, uint64_t(p.ED - 3)); put(b, 56, 3, uint64_t(p.mprop - 1)); put(b, 59, 1, uint64_t(p.pvar)); put(b, 64, 12, uint64_t(p.n)); out.push_back(b);
    const int FW = p.geo.fw(), QW = p.geo.qw();
    for (int t = 0; t < 16; t++) { Beat x{}; put(x, 504, 8, OP_FOURT); put(x, 480, 8, uint64_t(t));
        for (int k = 0; k < 16; k++) put(x, k * FW, FW, uint64_t(p.fourT[16 * t + k]));
        out.push_back(x); }
    for (int t = 0; t < 32; t++) { Beat x{}; put(x, 504, 8, OP_Q); put(x, 480, 8, uint64_t(t));
        for (int k = 0; k < 8; k++) { put(x, k * 2 * QW, QW, low(p.qs[8 * t + k], QW)); put(x, k * 2 * QW + QW, QW, low(p.qc[8 * t + k], QW)); } out.push_back(x); }
}
// every load beat of a problem (validate(p) must hold), in load order
inline std::vector<Beat> load_beats(const Problem &p) {
    std::vector<Beat> out; out.reserve(size_t(2 * p.geo.B) * p.geo.slots() * 32 + p.geo.G + 49);
    coupling_beats(p, out); h0_beats(p, out); param_beats(p, out);
    return out;
}

// ---- runs
inline Beat runid_beat(uint64_t id) { Beat b{}; put(b, 504, 8, OP_RUN_ID); b[0] = id; return b; }
// command-6 seeds: the first 17 G outputs of the trial's splitmix stream, zeros skipped (= gsbw::seeds(id, 16 G, G))
inline std::vector<uint32_t> run_seeds(uint64_t id, int G) {
    std::vector<uint32_t> v(size_t(17) * G); uint64_t z = id * sbw::SEED_M + sbw::SEED_A;
    for (auto &x : v) { do x = uint32_t(sbw::splitmix(z) >> 32); while (x == 0); }
    return v;
}
// command-7 seeds: the card's seed_direct(id, k), k < 17 G (equal to run_seeds unless one is zero)
inline std::vector<uint32_t> direct_seeds(uint64_t id, int G) { std::vector<uint32_t> v(size_t(17) * G); for (int k = 0; k < 17 * G; k++) v[k] = sbw::seed_direct(id, k); return v; }
inline bool seed_fault(uint64_t id, int G) { for (int k = 0; k < 17 * G; k++) if (sbw::seed_direct(id, k) == 0) return true; return false; }
inline std::vector<Beat> run_beats(const std::vector<uint32_t> &seeds) {
    std::vector<Beat> out; Beat b{}; put(b, 504, 8, OP_RUN_SEEDS); out.push_back(b);
    for (size_t base = 0; base < seeds.size(); base += 16) { Beat s{}; for (size_t k = 0; k < 16 && base + k < seeds.size(); k++) put(s, int(32 * k), 32, seeds[base + k]); out.push_back(s); }
    return out;
}
// ---- results
struct Summary { int64_t flips = 0; bool fault = false; int64_t H = 0; uint64_t id = 0; int op = 0; };
inline Beat summary_beat(const Summary &m) {
    if (m.flips < 0 || m.flips >= (int64_t(1) << 31) || m.H < INT32_MIN || m.H > INT32_MAX) throw std::runtime_error("summary: flips or H out of range");
    Beat b{}; put(b, 0, 31, uint64_t(m.flips)); put(b, 31, 1, m.fault); put(b, 32, 32, uint64_t(uint32_t(int32_t(m.H)))); b[1] = m.id; put(b, 128, 8, uint64_t(m.op));
    return b;
}
inline Summary parse_summary(const uint32_t *w) {    // the first five 32-bit words of the summary beat
    Summary m; m.flips = int64_t(w[0] & 0x7FFFFFFFu); m.fault = (w[0] >> 31) & 1; m.H = int32_t(w[1]); m.id = uint64_t(w[2]) | uint64_t(w[3]) << 32; m.op = int(w[4] & 0xFF);
    return m;
}
// final values of the 16 G slots: the n spins of a run, then the padding slots at the top bit of their seeds
inline std::vector<int8_t> slot_spins(const Geometry &g, const std::vector<int8_t> &s, const std::vector<uint32_t> &seeds) {
    std::vector<int8_t> v(g.slots()); for (int i = 0; i < g.slots(); i++) v[i] = i < int(s.size()) ? s[i] : ((seeds[i] >> 31) ? 1 : -1);
    return v;
}
inline std::vector<Beat> result_beats(const Geometry &g, const std::vector<int8_t> &slots, const Summary &m) {
    std::vector<Beat> out(g.spin_beats());
    for (int i = 0; i < g.slots(); i++) if (slots[i] > 0) put(out[i / 512], i % 512, 1, 1);
    out.push_back(summary_beat(m)); return out;
}
// slots from the spin beats read as 32-bit words; false if a bit from 16 G on is set
inline bool unpack_slots(const Geometry &g, const uint32_t *w, std::vector<int8_t> &slots) {
    slots.resize(g.slots()); for (int i = 0; i < g.slots(); i++) slots[i] = (w[i / 32] >> (i % 32) & 1) ? 1 : -1;
    for (int i = g.slots(); i < 512 * g.spin_beats(); i++) if (w[i / 32] >> (i % 32) & 1) return false;
    return true;
}
// H as the card forms it from its stored field: hs_i = H0_i + sum_j w'_ij (s_j - 1) (the all-(+1) field plus the update
// -2 w'_ij of every slot j at -1), H = sum_i s_i (hs_i - s_i) over the 16 G slots
inline int64_t field_H(const Problem &p, const std::vector<int8_t> &slots) {
    const auto h0 = h0_values(p); std::vector<int> row; int64_t H = 0;
    for (int i = 0; i < p.geo.slots(); i++) { wprime_row(p, i, row); int64_t hs = h0[i];
        for (int j = 0; j < p.geo.slots(); j++) hs += int64_t(row[j]) * (slots[j] - 1);
        H += slots[i] * (hs - slots[i]); }
    return H;
}
// H = sum_i s_i (sum_j w_ij s_j + hf_i) of n spins from the nonzero couplings (the host's check of every result)
class Energy {
public:
    explicit Energy(const Problem &p) : p_(p), off_(size_t(p.n) + 1, 0) {
        for (int i = 0; i < p.n; i++) { for (int j = 0; j < p.n; j++) if (int v = p.w[size_t(i) * p.n + j]) { col_.push_back(j); val_.push_back(v); } off_[i + 1] = int(col_.size()); }
    }
    int64_t H(const std::vector<int8_t> &s) const {
        int64_t H = 0;
        for (int i = 0; i < p_.n; i++) { int64_t f = p_.hf[i]; for (int k = off_[i]; k < off_[i + 1]; k++) f += int64_t(val_[k]) * s[col_[k]]; H += s[i] * f; }
        return H;
    }
private:
    const Problem &p_; std::vector<int> off_, col_, val_;
};

// ---- the card's view of the load beats (mock device; app_gen's round trip)
// apply() stores op1..op5 beats as the card's coupling cells, H0 and parameter registers. problem() rebuilds the problem they
// encode: it requires every load beat since the previous problem() call, w' read from the s_new = +1 cells to be symmetric with
// w'_ii = +1 and no padding coupling, every cell (both s_new, both signs) to hold exactly the encoding of that w', padding H0 = 1,
// stage_len = max(1, K / 256), and validate() to pass. Field latency: LAT / LAT_FAR.
class Card {
public:
    explicit Card(const Geometry &g) : g_(g), S_(g.slots()), cell_(size_t(2 * g.B) * S_ * 32 * 2, 0), cw_(size_t(2 * g.B) * S_ * 32, 0),
        h0_(S_, 0), hw_(g.G, 0), fourT_(NST, 0), qs_(NST, 0), qc_(NST, 0), tw4_(16, 0), tw5_(32, 0) {}
    bool dirty() const { return dirty_; }
    std::string apply(const Beat &b) {
        const int op = opcode(b), HW = g_.HW, FW = g_.fw(), QW = g_.qw();
        if (op == OP_COUPLING) {
            if (!only(b, {{0, g_.G}, {472, 6}, {480, 16}, {496, 4}, {504, 8}})) return "op1 beat with bits outside its fields";
            const int pl = int(get(b, 496, 4)), i = int(get(b, 480, 16)), a = int(get(b, 472, 6));
            if (pl >= 2 * g_.B || i >= S_ || a < 32) return "op1 plane / slot / address out of range";
            const size_t x = (size_t(pl) * S_ + i) * 32 + (a - 32); cell_[2 * x] = b[0]; cell_[2 * x + 1] = b[1]; cw_[x] = 1;
        } else if (op == OP_H0) {
            if (!only(b, {{0, 16 * HW}, {480, 8}, {504, 8}})) return "op2 beat with bits outside its fields";
            const int c = int(get(b, 480, 8)); if (c >= g_.G) return "op2 group out of range";
            for (int k = 0; k < GS; k++) h0_[c * GS + k] = sget(b, k * HW, HW);
            hw_[c] = 1;
        } else if (op == OP_PARAM) {
            if (!only(b, {{0, 20}, {20, 16}, {46, 1}, {48, 6}, {56, 3}, {59, 1}, {64, 12}, {504, 8}})) return "op3 beat with bits outside its fields";
            K_ = int(get(b, 0, 20)); sl_ = int(get(b, 20, 16)); mode_ = int(get(b, 46, 1)); ED_ = int(get(b, 48, 6)) + 3; mprop_ = int(get(b, 56, 3)) + 1;
            pvar_ = int(get(b, 59, 1)); n_ = int(get(b, 64, 12)); have3_ = true;
        } else if (op == OP_FOURT) {
            if (!only(b, {{0, 16 * FW}, {480, 8}, {504, 8}})) return "op4 beat with bits outside its fields";
            const int t = int(get(b, 480, 8)); if (t >= 16) return "op4 beat index out of range";
            for (int k = 0; k < 16; k++) fourT_[16 * t + k] = int32_t(get(b, k * FW, FW));
            tw4_[t] = 1;
        } else if (op == OP_Q) {
            if (!only(b, {{0, 16 * QW}, {480, 8}, {504, 8}})) return "op5 beat with bits outside its fields";
            const int t = int(get(b, 480, 8)); if (t >= 32) return "op5 beat index out of range";
            for (int k = 0; k < 8; k++) { qs_[8 * t + k] = int32_t(sget(b, k * 2 * QW, QW)); qc_[8 * t + k] = int32_t(sget(b, k * 2 * QW + QW, QW)); }
            tw5_[t] = 1;
        } else return "not a load beat (op " + std::to_string(op) + ")";
        dirty_ = true; return "";
    }
    std::string problem(Problem &p) {
        const long miss1 = std::count(cw_.begin(), cw_.end(), 0), miss2 = std::count(hw_.begin(), hw_.end(), 0),
                   miss4 = std::count(tw4_.begin(), tw4_.end(), 0), miss5 = std::count(tw5_.begin(), tw5_.end(), 0);
        if (miss1 || miss2 || !have3_ || miss4 || miss5)
            return "incomplete load: missing " + std::to_string(miss1) + " op1, " + std::to_string(miss2) + " op2, " + std::to_string(have3_ ? 0 : 1) + " op3, "
                   + std::to_string(miss4) + " op4, " + std::to_string(miss5) + " op5 beats";
        const int S = S_, n = n_;
        if (n < 2 || n > S) return "op3 n " + std::to_string(n) + " outside 2..16 G";
        auto bit = [&](int pl, int i, int a, int gi) { const size_t x = (size_t(pl) * S + i) * 32 + (a - 32); return int(cell_[2 * x + (gi >> 6)] >> (gi & 63) & 1); };
        std::vector<int> W(size_t(S) * S);
        for (int i = 0; i < S; i++) for (int j = 0; j < S; j++) { int v = 0;
            for (int b = 0; b < g_.B; b++) v += (bit(2 * b, i, 48 + (j & 15), j >> 4) - bit(2 * b + 1, i, 48 + (j & 15), j >> 4)) << b;
            W[size_t(i) * S + j] = v; }
        for (int i = 0; i < S; i++) { if (W[size_t(i) * S + i] != 1) return "self cell of slot " + std::to_string(i) + " is " + std::to_string(W[size_t(i) * S + i]) + ", not +1";
            for (int j = 0; j < S; j++) { const int v = W[size_t(i) * S + j];
                if (i != j && v != W[size_t(j) * S + i]) return "w' not symmetric at (" + std::to_string(i) + ", " + std::to_string(j) + ")";
                if (i != j && v && (i >= n || j >= n)) return "padding slot coupled: w'(" + std::to_string(i) + ", " + std::to_string(j) + ") = " + std::to_string(v); } }
        std::vector<int> row(S);
        for (int i = 0; i < S; i++) { for (int j = 0; j < S; j++) row[j] = W[size_t(i) * S + j];
            for (int pl = 0; pl < 2 * g_.B; pl++) for (int a = 32; a < 64; a++) { uint64_t c[2]; cell_bits(g_, row, pl, a, c);
                const size_t x = (size_t(pl) * S + i) * 32 + (a - 32);
                if (cell_[2 * x] != c[0] || cell_[2 * x + 1] != c[1])
                    return "cells of plane " + std::to_string(pl) + ", slot " + std::to_string(i) + ", address " + std::to_string(a) + " are not the encoding of w' (read from the s_new = +1 cells)"; } }
        Problem q; q.geo = g_; q.n = n; q.w.assign(size_t(n) * n, 0); q.hf.assign(n, 0);
        for (int i = 0; i < n; i++) { int64_t sum = 0;
            for (int j = 0; j < S; j++) { sum += W[size_t(i) * S + j]; if (j < n && j != i) q.w[size_t(i) * n + j] = int16_t(W[size_t(i) * S + j]); }
            const int64_t h = h0_[i] - sum; if (h < INT32_MIN || h > INT32_MAX) return "hf out of range"; q.hf[i] = int32_t(h); }
        for (int i = n; i < S; i++) if (h0_[i] != 1) return "padding slot " + std::to_string(i) + " has H0 " + std::to_string(h0_[i]) + ", not 1";
        q.K = K_; q.mode = mode_; q.mprop = mprop_; q.pvar = pvar_; q.ED = ED_; q.lat = LAT; q.lat_far = LAT_FAR; q.fourT = fourT_; q.qs = qs_; q.qc = qc_;
        if (sl_ != q.stage_len()) return "op3 stage_len " + std::to_string(sl_) + " != max(1, K / 256) = " + std::to_string(q.stage_len());
        const std::string e = validate(q); if (!e.empty()) return "loaded problem invalid: " + e;
        p = q;
        std::fill(cw_.begin(), cw_.end(), 0); std::fill(hw_.begin(), hw_.end(), 0); std::fill(tw4_.begin(), tw4_.end(), 0); std::fill(tw5_.begin(), tw5_.end(), 0);
        have3_ = false; dirty_ = false; return "";
    }
private:
    Geometry g_; int S_;
    std::vector<uint64_t> cell_; std::vector<uint8_t> cw_;
    std::vector<int64_t> h0_; std::vector<uint8_t> hw_;
    std::vector<int32_t> fourT_, qs_, qc_; std::vector<uint8_t> tw4_, tw5_;
    int K_ = 0, sl_ = 0, mode_ = 0, ED_ = 0, mprop_ = 0, pvar_ = 0, n_ = 0; bool have3_ = false, dirty_ = false;
};
}  // namespace app

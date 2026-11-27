// Image e host path of the Snowball-W V80 engine: seeds generated on the card (run command 7) and the compact summary result.
// After arm() the mover arguments stay programmed (src = the resident command-7 beat, dst = the result buffer, nin = 1,
// nout = RES_BEATS). Per run the host
//   writes the 64-bit trial ID into the resident command beat (one write_range ioctl, two 32-bit words),
//   starts the kernel, polls ap_done, reads the low word of the cycle counter, sends ap_continue,
//   reads the first `words` 32-bit words of the summary beat (2: flips, H; 3: + low word of the trial-ID echo; 4: full echo),
// and in verify mode instead reads the spin beats and the summary words in one read_range (68 words for N = 2000).
// A run whose summary reports a seed fault (a generated seed is zero, probability 4.9e-7) is repeated with explicit seeds
// (command 6, seeds(id)); the result is then the image-d result for that ID. A run whose ID echo differs from the ID just
// written (the kernel read the command beat before the posted ID write landed) is repeated once ("retry"); a second mismatch
// is an error. With words = 2 the echo is not read and not checked.
// The image-d host (host_sbw.cpp, v80::Device::run) is unchanged and also works on image e with command 6.
#pragma once
#include "v80_device.hpp"
#include "xsca_v80_hw.h"
#include "sbw_beats.hpp"
#include <chrono>
#include <stdexcept>
#include <string>
#include <vector>
namespace sbw_e {
using namespace sbw;
constexpr uint32_t CMD_OFF = 0x000000, RUN_OFF = 0x800000, ID_OFF = 0xA00000, ALT_OFF = 0xA01000, RES_OFF = 0xC00000;
constexpr uint32_t SUM_OFF = RES_OFF + uint32_t(RES_BEATS - 1) * 64;
constexpr int SPIN_W32 = (RES_BEATS - 1) * 16;          // 32-bit words of the spin beats
using clk = std::chrono::steady_clock;
inline double us(clk::time_point a, clk::time_point b) { return std::chrono::duration<double, std::micro>(b - a).count(); }

struct Run {
    uint64_t id = 0, cycles = 0, echo = 0;
    long flips = 0, H = 0;
    int cut = 0, op = 0, cut_spins = 0;    // cut from H; cut of the read spins (verify mode)
    bool fault = false, fallback = false, verified = false, retry = false;
    std::vector<int8_t> s;                 // spins (verify mode and fallback runs)
    double write_us = 0, run_us = 0, read_us = 0, total_us = 0;
};

class Engine {
public:
    Engine(v80::Device &d, const Graph &g) : d_(d), g_(g) {}
    // graph beats (once per session); returns the device cycles of the load
    uint64_t load_graph() {
        auto gb = graph_beats(g_); d_.write(CMD_OFF, &gb[0][0], gb.size() * 8, true);
        program(CMD_OFF, uint32_t(gb.size()), 0); armed_ = false;
        return start_poll(60000);
    }
    void load_params(const Params &p) {
        auto pb = param_beats(p); d_.write(RUN_OFF, &pb[0][0], pb.size() * 8, true);
        program(RUN_OFF, uint32_t(pb.size()), 0); armed_ = false;
        start_poll(60000);
    }
    // resident command-7 beat and the per-run mover arguments
    void arm() {
        Beat b = runid_beat(0); d_.write(ID_OFF, &b[0], 8, true);
        program(ID_OFF, 1, RES_BEATS); armed_ = true;
        if (!(d_.rd(0) & 4)) throw std::runtime_error("busy before the first run");
    }
    Run run(uint64_t id, bool verify, int words = 3, bool again = false) {
        if (!armed_) throw std::runtime_error("not armed");
        if (words < 2 || words > 4) throw std::runtime_error("summary words");
        Run r; r.id = id;
        uint32_t w[2] = {uint32_t(id), uint32_t(id >> 32)};
        auto t0 = clk::now();
        v80::check(ami_mem_bar_write_range(d_.h, 2, ID_OFF, 2, w), "Write trial ID");
        auto t1 = clk::now();
        r.cycles = start_poll(60000);
        auto t2 = clk::now();
        uint32_t buf[SPIN_W32 + 4];
        if (verify) read32(RES_OFF, SPIN_W32 + 4, buf); else read32(SUM_OFF, uint32_t(words), buf + SPIN_W32);
        auto t3 = clk::now();
        r.write_us = us(t0, t1); r.run_us = us(t1, t2); r.read_us = us(t2, t3); r.total_us = us(t0, t3);
        const uint32_t *m = buf + SPIN_W32;
        r.flips = long(m[0] & 0x7FFFFFFFu); r.fault = m[0] >> 31; r.H = long(int32_t(m[1])); r.cut = g_.cut_from_energy(r.H); r.op = 7;
        const int ew = verify ? 4 : words;
        if (ew >= 3) { r.echo = m[2]; if (ew == 4) r.echo |= uint64_t(m[3]) << 32;
            const uint64_t want = ew == 4 ? id : uint64_t(uint32_t(id));
            if (r.echo != want) {
                if (again) throw std::runtime_error("trial-ID echo mismatch twice for ID " + std::to_string(id));
                Run a = run(id, verify, words, true); a.retry = true; a.write_us += r.total_us; a.total_us += r.total_us; return a;
            } }
        if (verify) { spins(buf, r.s); r.cut_spins = g_.cut(r.s); r.verified = r.cut_spins == r.cut; }
        if (r.fault) {                      // repeat with explicit seeds; report the host time of both launches
            Run f = run_explicit(id);
            f.write_us += r.total_us; f.total_us += r.total_us; f.fallback = true;
            return f;
        }
        return r;
    }
private:
    v80::Device &d_; const Graph &g_; bool armed_ = false;
    void program(uint32_t src, uint32_t nin, uint32_t nout) {
        d_.wr64(XSCA_V80_CONTROL_ADDR_SRC_DATA, v80::HBM + src); d_.wr64(XSCA_V80_CONTROL_ADDR_DST_DATA, v80::HBM + RES_OFF);
        d_.wr(XSCA_V80_CONTROL_ADDR_NIN_DATA, nin); d_.wr(XSCA_V80_CONTROL_ADDR_NOUT_DATA, nout);
    }
    void read32(uint32_t off, uint32_t n, uint32_t *out) { v80::check(ami_mem_bar_read_range(d_.h, 2, off, n, out), "Read HBM"); }
    static void spins(const uint32_t *buf, std::vector<int8_t> &s) { s.resize(N); for (int i = 0; i < N; i++) s[i] = (buf[i / 32] >> (i % 32) & 1) ? 1 : -1; }
    // ap_ctrl_chain: start, poll ap_done, read the low counter word (runs are far below 2^32 cycles), ap_continue
    uint64_t start_poll(double timeout_ms) {
        const auto begin = clk::now();
        d_.wr(0, 1);
        while (!(d_.rd(0) & 2))
            if (std::chrono::duration<double, std::milli>(clk::now() - begin).count() > timeout_ms) throw std::runtime_error("kernel timeout");
        const uint64_t c = d_.rd(SCA_CYC_LO);
        if (!c) throw std::runtime_error("zero device cycles");
        d_.wr(0, 0x10);
        return c;
    }
    Run run_explicit(uint64_t id) {
        Run r; r.id = id; r.op = 6;
        auto rb = run_beats(seeds(id));
        auto t0 = clk::now();
        d_.write(ALT_OFF, &rb[0][0], rb.size() * 8, true);
        program(ALT_OFF, uint32_t(rb.size()), RES_BEATS);
        auto t1 = clk::now();
        r.cycles = start_poll(60000);
        auto t2 = clk::now();
        uint32_t buf[SPIN_W32 + 4]; read32(RES_OFF, SPIN_W32 + 4, buf);
        auto t3 = clk::now();
        program(ID_OFF, 1, RES_BEATS);      // back to the command-7 beat
        r.write_us = us(t0, t1); r.run_us = us(t1, t2); r.read_us = us(t2, t3); r.total_us = us(t0, t3);
        const uint32_t *m = buf + SPIN_W32;
        r.flips = long(m[0] & 0x7FFFFFFFu); r.H = long(int32_t(m[1])); r.cut = g_.cut_from_energy(r.H);
        spins(buf, r.s); r.cut_spins = g_.cut(r.s); r.verified = r.cut_spins == r.cut;
        if ((m[0] >> 31) || m[2] || m[3] || !r.verified) throw std::runtime_error("explicit-seed fallback run inconsistent for ID " + std::to_string(id));
        return r;
    }
};
}  // namespace sbw_e

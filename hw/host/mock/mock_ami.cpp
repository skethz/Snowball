// Test double of the V80 for the Snowball-W hosts: BAR0 = the sca_v80 control registers and timer, BAR2 = a 16 MiB HBM window.
// Starting the kernel runs the mover on the HBM beats (src, nin), decodes every command beat like sbw_core (image e: commands
// 1..7), computes each run with the bit-exact reference (lat 4, lat_far 5) and writes the result beats (dst, nout); a mismatch of
// nout and the produced beats, starting while done is pending, or a start without ap_continue are errors. ap_done appears after
// MOCK_POLLS control reads (default 3). MOCK_STALE_AT = n makes the n-th command-7 run use the previous command-7 ID (a posted ID
// write that landed after the kernel read the beat). The model also counts AMI calls and words.
#include "ami_mem_access.h"
#include "sbw_beats.hpp"
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <string>
using namespace sbw;
struct ami_device { int dummy; };
static ami_device g_dev;
static std::string g_err = "none";
static std::vector<uint32_t> hbm(0x01000000 / 4);
static uint32_t reg_src[2], reg_dst[2], nin, nout; static uint64_t cyc_done = 0;
static bool running = false, done = false; static int polls_left = 0;
static Graph cg; static Params cp; static bool have_graph = false;
static int seed_wait = 0; static std::vector<uint32_t> seed_buf;
long mock_n_wr = 0, mock_n_rd = 0, mock_n_wrr = 0, mock_n_rdr = 0, mock_w_wrr = 0, mock_w_rdr = 0, mock_runs = 0, mock_faults = 0;
static int fail(const std::string &e) { g_err = e; fprintf(stderr, "MOCK ERROR: %s\n", e.c_str()); return AMI_STATUS_ERROR; }
static uint64_t bits(const Beat &b, int lo, int n) { uint64_t v = 0; for (int k = 0; k < n; k++) v |= uint64_t((b[(lo + k) / 64] >> ((lo + k) % 64)) & 1) << k; return v; }
static void emit(std::deque<Beat> &out, const std::vector<uint32_t> &sd, const Summary &m0) {
    Params p = cp; p.lat = 4; p.lat_far = 5;
    Result r = run(cg, p, sd);
    for (int k = 0; k < RES_BEATS - 1; k++) { Beat b{}; for (int i = k * 512; i < N && i < (k + 1) * 512; i++) if (r.s[i] > 0) setbits(b, i - k * 512, 1, 1); out.push_back(b); }
    Summary m = m0; m.flips = r.flips; m.H = cg.energy(r.s); out.push_back(summary_beat(m)); mock_runs++; mock_faults += m.fault;
    cyc_done = uint64_t(p.K) + 433;
}
static int kernel() {
    const uint64_t s = (uint64_t(reg_src[1]) << 32 | reg_src[0]), d = (uint64_t(reg_dst[1]) << 32 | reg_dst[0]);
    if (s < 0x004000000000ull || d < 0x004000000000ull) return fail("src/dst outside the HBM window");
    const uint64_t so = s - 0x004000000000ull, dof = d - 0x004000000000ull;
    if (so + uint64_t(nin) * 64 > 0x01000000 || dof + uint64_t(nout) * 64 > 0x01000000) return fail("beyond the BAR2 window");
    std::deque<Beat> out; cyc_done = uint64_t(nin) * 8 / 5 + 300;
    for (uint32_t i = 0; i < nin; i++) {
        Beat b; std::memcpy(b.data(), &hbm[(so + uint64_t(i) * 64) / 4], 64);
        if (seed_wait) { for (int l = 0; l < 16; l++) seed_buf.push_back(uint32_t(bits(b, 32 * l, 32))); if (--seed_wait == 0) { seed_buf.resize(N + G); Summary m; m.op = 6; emit(out, seed_buf, m); } continue; }
        const int op = int(bits(b, 504, 8));
        if (op == 1) { int i0 = int(bits(b, 480, 11)), a = int(bits(b, 472, 6)), sig = (a >> 4) & 1, sel = a & 15;
            if (!have_graph) { cg.w.assign(size_t(N) * N, 0); cg.sumw = 0; have_graph = true; }
            if (sig) for (int gi = 0; gi < G; gi++) { int j = gi * GS + sel; if (j != i0) cg.w[size_t(i0) * N + j] = bits(b, gi, 1) ? 1 : -1; } }
        else if (op == 2) {}
        else if (op == 3) { cp.K = int(bits(b, 0, 20)); cp.stage_len = int(bits(b, 20, 16)); cp.mode = int(bits(b, 46, 1)); cp.echo_delay = int(bits(b, 48, 6)) + 3;
            cp.mprop = int(bits(b, 56, 3)) + 1; cp.pvar = int(bits(b, 59, 1)); cp.fourT.resize(NST); cp.qs.resize(NST); cp.qc.resize(NST); }
        else if (op == 4) { int base = int(bits(b, 480, 8)); for (int k = 0; k < 16; k++) cp.fourT[base * 16 + k] = uint16_t(bits(b, k * 12, 12)); }
        else if (op == 5) { int base = int(bits(b, 480, 8)); for (int k = 0; k < 16; k++) { cp.qs[base * 16 + k] = int16_t(int32_t(bits(b, k * 24, 12) << 20) >> 20); cp.qc[base * 16 + k] = int16_t(int32_t(bits(b, k * 24 + 12, 12) << 20) >> 20); } }
        else if (op == 6) { seed_wait = (N + G + 15) / 16; seed_buf.clear(); }
        else if (op == 7) { static uint64_t last = 0; static long n7 = 0; uint64_t id = b[0];
            if (getenv("MOCK_STALE_AT") && n7 == atol(getenv("MOCK_STALE_AT"))) id = last;
            n7++; last = b[0]; Summary m; m.op = 7; m.id = id; m.fault = seed_fault(id); emit(out, seeds_direct(id), m); }
        else return fail("unknown command " + std::to_string(op));
    }
    if (out.size() != nout) return fail("core produced " + std::to_string(out.size()) + " result beats, nout = " + std::to_string(nout) + " (the board would hang)");
    for (uint32_t i = 0; i < nout; i++) std::memcpy(&hbm[(dof + uint64_t(i) * 64) / 4], out[i].data(), 64);
    return AMI_STATUS_OK;
}
extern "C" {
const char *ami_get_last_error(void) { return g_err.c_str(); }
int ami_dev_find(const char *, ami_device **dev) { *dev = &g_dev; return AMI_STATUS_OK; }
void ami_dev_delete(ami_device **dev) { *dev = nullptr; }
int ami_dev_request_access(ami_device *) { return AMI_STATUS_OK; }
int ami_dev_read_uuid(ami_device *, char buf[AMI_LOGIC_UUID_SIZE]) { const char *u = getenv("MOCK_UUID") ? getenv("MOCK_UUID") : "mockuuid"; snprintf(buf, AMI_LOGIC_UUID_SIZE, "%s", u); return AMI_STATUS_OK; }
int ami_mem_bar_read(ami_device *, uint8_t idx, uint64_t off, uint32_t *v) {
    mock_n_rd++;
    if (idx != 0 || off < 0x01100000) return fail("register read outside BAR0 control");
    const uint64_t r = off - 0x01100000;
    if (r == 0) { if (running && --polls_left <= 0) { running = false; done = true; } *v = (done ? 2u : 0u) | (running ? 0u : 4u); }
    else if (r == 0x18) *v = 0x53434131; else if (r == 0x24) *v = uint32_t(cyc_done); else if (r == 0x2c) *v = uint32_t(cyc_done >> 32);
    else if (r == 0x28) *v = nin; else if (r == 0x30) *v = nout; else *v = 0;
    return AMI_STATUS_OK;
}
int ami_mem_bar_write(ami_device *, uint8_t idx, uint64_t off, uint32_t v) {
    mock_n_wr++;
    if (idx != 0 || off < 0x01100000) return fail("register write outside BAR0 control");
    const uint64_t r = off - 0x01100000;
    if (r == 0) {
        if (v == 0x10) { done = false; return AMI_STATUS_OK; }
        if (v != 1) return fail("unexpected control value");
        if (running || done) return fail("start while running or before ap_continue");
        int rc = kernel(); if (rc) return rc;
        running = true; polls_left = getenv("MOCK_POLLS") ? atoi(getenv("MOCK_POLLS")) : 3; return AMI_STATUS_OK;
    }
    if (running) return fail("argument write while running");
    if (r == 0x10) reg_src[0] = v; else if (r == 0x14) reg_src[1] = v; else if (r == 0x1c) reg_dst[0] = v; else if (r == 0x20) reg_dst[1] = v;
    else if (r == 0x28) nin = v; else if (r == 0x30) nout = v; else if (r == 0x04) {} else return fail("write to an unknown register");
    return AMI_STATUS_OK;
}
int ami_mem_bar_read_range(ami_device *, uint8_t idx, uint64_t off, uint32_t n, uint32_t *v) {
    mock_n_rdr++; mock_w_rdr += n;
    if (idx != 2 || off % 4 || off + uint64_t(n) * 4 > 0x01000000) return fail("HBM read range");
    std::memcpy(v, &hbm[off / 4], size_t(n) * 4); return AMI_STATUS_OK;
}
int ami_mem_bar_write_range(ami_device *, uint8_t idx, uint64_t off, uint32_t n, uint32_t *v) {
    mock_n_wrr++; mock_w_wrr += n;
    if (idx != 2 || off % 4 || off + uint64_t(n) * 4 > 0x01000000) return fail("HBM write range");
    if (running) return fail("HBM write while the kernel runs");
    std::memcpy(&hbm[off / 4], v, size_t(n) * 4); return AMI_STATUS_OK;
}
}

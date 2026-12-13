// Test double of the V80 for the Snowball-W hosts: BAR0 = the sca_v80 control registers and timer, BAR2 = a 16 MiB HBM window.
// Starting the kernel runs the mover on the HBM beats (src, nin), decodes every command beat like sbw_core (the K2000 image: commands
// 1..7), computes each run with the bit-exact reference (lat 4, lat_far 5) and writes the result beats (dst, nout); a mismatch of
// nout and the produced beats, starting while done is pending, or a start without ap_continue are errors. ap_done appears after
// MOCK_POLLS control reads (default 3). MOCK_STALE_AT = n makes the n-th command-7 run use the previous command-7 ID (a posted ID
// write that landed after the kernel read the beat). The model also counts AMI calls and words; with MOCK_COUNTS = FILE it writes
// them to FILE at exit ("writes W ...": W = register writes + HBM write ranges).
// The two configurations of applications/ (beat contract app_beats.hpp): when MOCK_UUID names an entry of images.json ($SBW_IMAGES, else APP_IMAGES_JSON), the
// mock is that image. Load beats (op1..op5) go to an app::Card, which rebuilds the problem at the first run after a load and
// rejects an incomplete or inconsistent load. Runs go to the model at the image's geometry (app_model.hpp: model/sbm_lib.cpp):
// command 7 without a seed fault through sbm_run_batch, command 6 and a faulty command 7 (a generated seed is zero; the fault bit
// is set) through gsbw::run from the seeds. H is the card's H from the decoded H0 and w' (app::field_H); all 16 G slots are
// returned. MOCK_STALE_AT works for both kinds of image.
#include "ami_mem_access.h"
#include "app_model.hpp"
#include "sbw_beats.hpp"
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <map>
#include <memory>
#include <string>
#ifndef APP_IMAGES_JSON
#define APP_IMAGES_JSON ""
#endif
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
long mock_n_find = 0, mock_n_access = 0;
static struct CountReport {          // MOCK_COUNTS: AMI calls of the process, written at exit
    ~CountReport() {
        const char *f = getenv("MOCK_COUNTS"); if (!f) return;
        if (FILE *o = fopen(f, "w")) {
            fprintf(o, "writes %ld reg_writes %ld hbm_write_ranges %ld hbm_write_words %ld reg_reads %ld hbm_read_ranges %ld dev_finds %ld accesses %ld\n",
                    mock_n_wr + mock_n_wrr, mock_n_wr, mock_n_wrr, mock_w_wrr, mock_n_rd, mock_n_rdr, mock_n_find, mock_n_access);
            fclose(o); }
    }
} count_report;
static int fail(const std::string &e) { g_err = e; fprintf(stderr, "MOCK ERROR: %s\n", e.c_str()); return AMI_STATUS_ERROR; }
static uint64_t bits(const Beat &b, int lo, int n) { uint64_t v = 0; for (int k = 0; k < n; k++) v |= uint64_t((b[(lo + k) / 64] >> ((lo + k) % 64)) & 1) << k; return v; }
// ---- the 1,536-spin and 688-spin configurations
static int app_mode = -1;                                  // -1 not decided, 0 the K2000 image, 1 an image of images.json
static app::Geometry ageo; static std::unique_ptr<app::Card> acard; static app::Problem aprob; static std::unique_ptr<app::Model> amodel;
static bool is_app() {
    if (app_mode >= 0) return app_mode == 1;
    app_mode = 0;
    const char *u = getenv("MOCK_UUID"), *env = getenv("SBW_IMAGES"); const std::string path = env && *env ? env : APP_IMAGES_JSON;
    std::map<std::string, app::ImageSpec> im;
    if (u && !path.empty() && app::read_images(path, im).empty() && im.count(u)) { app_mode = 1; ageo = im[u].geo; acard.reset(new app::Card(ageo)); }
    return app_mode == 1;
}
// one run of such an image: the problem of the last complete load, the model run, the result beats
static int app_emit(std::deque<Beat> &out, const std::vector<uint32_t> &sd, app::Summary m, bool by_id) {
    if (acard->dirty()) {
        amodel.reset();
        const std::string e = acard->problem(aprob); if (!e.empty()) return fail("image " + ageo.str() + ": " + e);
        try { amodel.reset(new app::Model(aprob)); } catch (const std::exception &x) { return fail(x.what()); }
    }
    if (!amodel) return fail("run command before a complete load");
    app::ModelRun r;
    try { r = by_id ? amodel->runs({int64_t(m.id)}, 1)[0] : amodel->run_seeds(sd); } catch (const std::exception &x) { return fail(x.what()); }
    m.flips = r.flips; m.H = app::field_H(aprob, r.slots);
    try { for (const auto &b : app::result_beats(ageo, r.slots, m)) out.push_back(b); } catch (const std::exception &x) { return fail(x.what()); }
    mock_runs++; mock_faults += m.fault; cyc_done = uint64_t(aprob.K) + 433;
    return 0;
}
static int app_beat(const Beat &b, std::deque<Beat> &out) {
    const int op = int(bits(b, 504, 8));
    if (op >= app::OP_COUPLING && op <= app::OP_Q) { const std::string e = acard->apply(b); return e.empty() ? 0 : fail(e); }
    if (op == app::OP_RUN_SEEDS) { if (!app::only(b, {{504, 8}})) return fail("op6 beat with bits outside the opcode");
        seed_wait = ageo.seed_beats(); seed_buf.clear(); return 0; }
    if (op == app::OP_RUN_ID) {
        if (!app::only(b, {{0, 64}, {504, 8}})) return fail("op7 beat with bits outside its fields");
        static uint64_t last = 0; static long n7 = 0; uint64_t id = b[0];
        if (getenv("MOCK_STALE_AT") && n7 == atol(getenv("MOCK_STALE_AT"))) id = last;
        n7++; last = b[0];
        app::Summary m; m.op = 7; m.id = id; m.fault = app::seed_fault(id, ageo.G);
        return app_emit(out, app::direct_seeds(id, ageo.G), m, !m.fault);
    }
    return fail("unknown command " + std::to_string(op));
}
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
    const bool appm = is_app();
    for (uint32_t i = 0; i < nin; i++) {
        Beat b; std::memcpy(b.data(), &hbm[(so + uint64_t(i) * 64) / 4], 64);
        if (appm && seed_wait) {
            for (int l = 0; l < 16; l++) seed_buf.push_back(uint32_t(bits(b, 32 * l, 32)));
            if (--seed_wait == 0) {
                for (size_t k = size_t(ageo.nseeds()); k < seed_buf.size(); k++) if (seed_buf[k]) return fail("seed lane past 17 G not zero");
                seed_buf.resize(size_t(ageo.nseeds())); app::Summary m; m.op = 6;
                const int rc = app_emit(out, seed_buf, m, false); if (rc) return rc; }
            continue; }
        if (appm) { const int rc = app_beat(b, out); if (rc) return rc; continue; }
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
int ami_dev_find(const char *, ami_device **dev) { mock_n_find++; *dev = &g_dev; return AMI_STATUS_OK; }
void ami_dev_delete(ami_device **dev) { *dev = nullptr; }
int ami_dev_request_access(ami_device *) { mock_n_access++; return AMI_STATUS_OK; }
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

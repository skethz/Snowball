// Test vectors of the two configurations (beat contract hw/host/app_beats.hpp) for a problem file (hw/host/problem.hpp), with
// the expected results from the model at the problem's geometry (hw/host/app_model.hpp: model/sbm_lib.cpp, G = the problem's G).
// usage: app_gen PROBLEM OUTDIR [--cmd 7|6|mix] [--threads N]
//   OUTDIR/beats.hex   every command beat, one 512-bit beat per line (hex, bit 511 first): the load beats, then per run the
//                      command-7 beat (after a seed fault also the command-6 beats of the host's fallback) or the command-6 beats
//   OUTDIR/expect.hex  the result beats of every launch (ceil(16 G / 512) spin beats, then the summary beat)
//   OUTDIR/trials.txt  one line per launch: id command H flips fault
//   OUTDIR/expect.res  the result file host_app must write (after fallbacks; cycles and times 0)
//   stdout             the number of beats in beats.hex
//   --cmd 7 (default, the host's protocol), 6 (explicit seeds for every run) or mix (7, 6, 7, ...); --threads (default all)
// Checks (exit 4 if one fails): the load beats decode (app::Card) back to the problem; run_seeds(id, G) equals the model's
// gsbw::seeds; the run from those seeds through gsbw::run equals sbm_run_batch's run (spins, flips, E); H = 2 E - sum_i hf_i s_i
// equals field_H (the card's H from H0 and w') and Energy::H for every launch.
//        app_gen --make mock1536|mock688|fault SCHEDULE OUT.prob    the problems of hw/host/mock/run_mock_test.sh
//        app_gen --find-fault G [ID0]                          the first ID >= ID0 with seed_direct(id, k) = 0 for a k < 17 G
//        app_gen --compare EXPECT.res RESULT.res               ids, spins, flips, H and fallback of every run: PASS (exit 0) or
//                                                              FAIL (exit 1)
// Exit 2: bad arguments or a problem the beats or the model cannot carry.
#include "app_model.hpp"
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <string>
#include <sys/stat.h>
#include <thread>
using namespace app;

// The smallest trial ID with seed_direct(id, k) == 0 for some k < 17 * 96: k = 1498, a padding slot of mock1536's n = 1,316.
// Found by scanning IDs 0, 1, 2, ... with sbw::seed_direct (`app_gen --find-fault 96`); --make fault repeats the scan.
constexpr uint64_t FAULT_ID = 184746;

static void hexline(FILE *f, const Beat &b) { for (int w = 7; w >= 0; w--) fprintf(f, "%016llx", (unsigned long long)b[w]); fputc('\n', f); }
static int die(int code, const std::string &m) { fprintf(stderr, "app_gen: %s\n", m.c_str()); return code; }
static int first_zero(uint64_t id, int G) { for (int k = 0; k < 17 * G; k++) if (sbw::seed_direct(id, k) == 0) return k; return -1; }
static uint64_t find_fault(int G, uint64_t id0) { for (uint64_t id = id0;; id++) if (first_zero(id, G) >= 0) return id; }

// ---- the mock-test problems
static Problem make_problem(const std::string &name, const sbw::Schedule &sc) {
    Problem p; uint64_t z;
    auto rnd = [&] { return sbw::splitmix(z); };
    if (name == "mock1536" || name == "fault") {          // 1,536 spins: four copies of a sparse 329-spin +-1/0 problem with a local field
        p.geo = {96, 1, 13, 1}; z = 0x5EED0A; const int m = 329, n = 4 * m; p.n = n;
        std::vector<int> wb(size_t(m) * m, 0), hb(m);
        for (int i = 0; i < m; i++) for (int j = i + 1; j < m; j++) { const int r = int(rnd() % 100), v = r < 3 ? 1 : r < 6 ? -1 : 0; wb[size_t(i) * m + j] = wb[size_t(j) * m + i] = v; }
        for (int i = 0; i < m; i++) hb[i] = int(rnd() % 33) - 16;
        p.w.assign(size_t(n) * n, 0); p.hf.assign(n, 0);
        for (int c = 0; c < 4; c++) for (int i = 0; i < m; i++) { p.hf[c * m + i] = hb[i];
            for (int j = 0; j < m; j++) p.w[size_t(c * m + i) * n + c * m + j] = int16_t(wb[size_t(i) * m + j]); }
        p.K = 3000; p.mode = 1; p.mprop = 8; p.pvar = 1; p.ED = 12;
        for (int k = 0; k < NST; k++) { p.fourT.push_back(2 * sc.fourT[k]); p.qs.push_back(sc.qs[k]); p.qc.push_back(sc.qc[k]); }   // fourT up to 2^12 + : the XB bit
        if (name == "mock1536") for (int t = 0; t < 8; t++) p.ids.push_back(905000 + t);
        else p.ids = {int64_t(FAULT_ID), 905000};
    } else if (name == "mock688") {                      // 688 spins: w uniform in -63..63 with half zeros, local field in -500..500
        p.geo = {43, 6, 18, 7}; z = 0x5EED0B; const int n = 688; p.n = n; p.w.assign(size_t(n) * n, 0); p.hf.assign(n, 0);
        for (int i = 0; i < n; i++) for (int j = i + 1; j < n; j++) { if (rnd() & 1) continue;
            const int v = int(1 + rnd() % 63) * ((rnd() & 1) ? -1 : 1); p.w[size_t(i) * n + j] = p.w[size_t(j) * n + i] = int16_t(v); }
        for (int i = 0; i < n; i++) p.hf[i] = int(rnd() % 1001) - 500;
        p.K = 2000; p.mode = 0; p.mprop = 1; p.pvar = 0; p.ED = 20;
        for (int k = 0; k < NST; k++) { p.fourT.push_back(64 * sc.fourT[k]); p.qs.push_back(64 * sc.qs[k] * (k % 2 ? -1 : 1)); p.qc.push_back(64 * sc.qc[k]); }
        for (int t = 0; t < 8; t++) p.ids.push_back(905100 + t);
    } else throw std::runtime_error("unknown problem " + name);
    p.lat = LAT; p.lat_far = LAT_FAR;
    return p;
}

static int compare(const std::string &a, const std::string &b) {
    ResultFile x, y; std::string e = read_result(a, x); if (e.empty()) e = read_result(b, y);
    if (!e.empty()) return die(2, e);
    if (x.n != y.n || x.runs.size() != y.runs.size()) { printf("compare: n or run count differ (%d/%zu vs %d/%zu): FAIL\n", x.n, x.runs.size(), y.n, y.runs.size()); return 1; }
    int bad = 0, fb = 0;
    for (size_t r = 0; r < x.runs.size(); r++) { const auto &u = x.runs[r], &v = y.runs[r];
        const bool ok = u.id == v.id && u.flips == v.flips && u.H == v.H && u.fallback == v.fallback && u.spins == v.spins;
        fb += v.fallback;
        if (!ok && bad++ < 5) printf("  run %zu: id %lld/%lld flips %lld/%lld H %lld/%lld fallback %d/%d spins %s\n", r, (long long)u.id, (long long)v.id,
                                    (long long)u.flips, (long long)v.flips, (long long)u.H, (long long)v.H, u.fallback, v.fallback, u.spins == v.spins ? "equal" : "differ"); }
    printf("compare %s: %zu runs, n %d, spins/flips/H/fallback equal to %s: %s (fallbacks %d)\n", b.c_str(), x.runs.size(), x.n, a.c_str(), bad ? "FAIL" : "PASS", fb);
    return bad ? 1 : 0;
}

int main(int argc, char **argv) {
    try {
        if (argc >= 2 && !strcmp(argv[1], "--compare")) { if (argc != 4) return die(2, "usage: app_gen --compare EXPECT.res RESULT.res"); return compare(argv[2], argv[3]); }
        if (argc >= 2 && !strcmp(argv[1], "--find-fault")) {
            if (argc < 3 || argc > 4) return die(2, "usage: app_gen --find-fault G [ID0]");
            const int G = atoi(argv[2]); if (G < 1 || G > G_MAX) return die(2, "G");
            const uint64_t id = find_fault(G, argc == 4 ? strtoull(argv[3], nullptr, 10) : 0);
            printf("%llu k %d\n", (unsigned long long)id, first_zero(id, G)); return 0;
        }
        if (argc >= 2 && !strcmp(argv[1], "--make")) {
            if (argc != 5) return die(2, "usage: app_gen --make mock1536|mock688|fault SCHEDULE OUT.prob");
            sbw::Schedule sc; if (!sbw::read_schedule(argv[3], sc)) return die(2, std::string("schedule ") + argv[3]);
            const std::string name = argv[2];
            if (name == "fault") {                         // FAULT_ID is the first faulting ID at G 96, as its comment says
                const uint64_t f = find_fault(96, 0);
                if (f != FAULT_ID || first_zero(FAULT_ID, 96) != 1498) return die(4, "FAULT_ID is not the first ID with a zero seed below 17 * 96 (scan: " + std::to_string(f) + ")");
                fprintf(stderr, "fault ID %llu: first ID with a generated seed of zero below 17 * 96 (k = 1498)\n", (unsigned long long)FAULT_ID); }
            const Problem p = make_problem(name, sc);
            std::string e = validate(p); if (!e.empty()) return die(4, name + ": " + e);
            e = write_problem(argv[4], p); if (!e.empty()) return die(2, e);
            return 0;
        }
        if (argc < 3) return die(2, "usage: app_gen PROBLEM OUTDIR [--cmd 7|6|mix] [--threads N]");
        std::string cmd = "7"; int threads = int(std::thread::hardware_concurrency());
        for (int a = 3; a < argc; a++) {
            if (!strcmp(argv[a], "--cmd") && a + 1 < argc) cmd = argv[++a];
            else if (!strcmp(argv[a], "--threads") && a + 1 < argc) threads = atoi(argv[++a]);
            else return die(2, std::string("option ") + argv[a]); }
        if (cmd != "7" && cmd != "6" && cmd != "mix") return die(2, "--cmd must be 7, 6 or mix");
        Problem p; std::string e = read_problem(argv[1], p); if (e.empty()) e = validate(p);
        if (!e.empty()) return die(2, e);
        if (p.lat != LAT || p.lat_far != LAT_FAR) return die(2, "both configurations have field latency 4 / 5 (lat / lat_far)");
        const Geometry &g = p.geo; const std::string dir = argv[2];
        // load beats, and their decoding by the card model
        const std::vector<Beat> lb = load_beats(p);
        { Card card(g); Problem q;
            for (const auto &b : lb) { e = card.apply(b); if (!e.empty()) return die(4, "load beat: " + e); }
            e = card.problem(q); if (!e.empty()) return die(4, "decoding the load beats: " + e);
            if (q.n != p.n || q.w != p.w || q.hf != p.hf || q.K != p.K || q.mode != p.mode || q.mprop != p.mprop || q.pvar != p.pvar || q.ED != p.ED
                || q.fourT != p.fourT || q.qs != p.qs || q.qc != p.qc) return die(4, "the load beats decode to another problem"); }
        std::unique_ptr<Model> mp;
        try { mp.reset(new Model(p)); } catch (const std::exception &x) { return die(2, x.what()); }
        const Model &model = *mp;
        const std::vector<ModelRun> R = model.runs(p.ids, threads);
        const Energy en(p);
        if (mkdir(dir.c_str(), 0755) && errno != EEXIST) return die(2, "cannot create " + dir);
        FILE *fb = fopen((dir + "/beats.hex").c_str(), "w"), *fe = fopen((dir + "/expect.hex").c_str(), "w"), *ft = fopen((dir + "/trials.txt").c_str(), "w");
        if (!fb || !fe || !ft) return die(2, "cannot write into " + dir);
        long nb = 0;
        for (const auto &b : lb) { hexline(fb, b); nb++; }
        auto check_H = [&](const ModelRun &m, const char *what, int64_t id) {
            const std::vector<int8_t> s(m.slots.begin(), m.slots.begin() + p.n);
            if (m.H != field_H(p, m.slots) || m.H != en.H(s)) throw std::runtime_error(std::string("H relation fails for the ") + what + " run of ID " + std::to_string(id));
        };
        auto launch = [&](const std::vector<Beat> &cb, const ModelRun &m, const Summary &sm) {
            for (const auto &b : cb) { hexline(fb, b); nb++; }
            for (const auto &b : result_beats(g, m.slots, sm)) hexline(fe, b);
            fprintf(ft, "%llu %d %lld %lld %d\n", (unsigned long long)sm.id, sm.op, (long long)sm.H, (long long)sm.flips, int(sm.fault));
        };
        ResultFile res; res.n = p.n;
        for (size_t t = 0; t < p.ids.size(); t++) {
            const int64_t id = p.ids[t]; const ModelRun &m = R[t];
            const std::vector<uint32_t> s6 = run_seeds(uint64_t(id), g.G);
            if (s6 != model.model_seeds(id)) return die(4, "run_seeds differs from the model's gsbw::seeds for ID " + std::to_string(id));
            const ModelRun m6 = model.run_seeds(s6);
            if (m6.slots != m.slots || m6.flips != m.flips || m6.E != m.E) return die(4, "gsbw::run from run_seeds differs from sbm_run_batch for ID " + std::to_string(id));
            check_H(m, "model", id);
            const bool c7 = cmd == "7" || (cmd == "mix" && t % 2 == 0), fault = c7 && seed_fault(uint64_t(id), g.G);
            Summary s; s.flips = m.flips; s.H = m.H;
            if (c7) {
                Summary s7 = s; s7.op = 7; s7.id = uint64_t(id);
                if (!fault) launch({runid_beat(uint64_t(id))}, m, s7);
                else { const ModelRun mf = model.run_seeds(direct_seeds(uint64_t(id), g.G)); check_H(mf, "faulty command-7", id);
                    s7.flips = mf.flips; s7.H = mf.H; s7.fault = true; launch({runid_beat(uint64_t(id))}, mf, s7); }
            }
            if (!c7 || fault) { Summary s6m = s; s6m.op = 6; launch(run_beats(s6), m, s6m); }
            RunResult rr; rr.id = id; rr.flips = m.flips; rr.H = m.H; rr.fallback = fault; rr.spins.resize(p.n);
            for (int i = 0; i < p.n; i++) rr.spins[i] = m.slots[i] > 0;
            res.runs.push_back(rr);
        }
        fclose(fb); fclose(fe); fclose(ft);
        e = write_result(dir + "/expect.res", res); if (!e.empty()) return die(2, e);
        printf("%ld\n", nb);
        return 0;
    } catch (const std::exception &x) { return die(4, x.what()); }
}

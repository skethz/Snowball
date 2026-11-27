// Host for the Snowball-W V80 image: loads the graph and schedule once, then runs seeded trials one per launch.
// Every returned state is scored from the raw edge list; with --exact it must equal the CPU reference bit for bit.
// usage: host_sbw GRAPH.rud UUID MHZ OUTDIR ID0 TRIALS K SCHEDULE ED LAT LATFAR MODE [--exact] [--noload] [--m M] [--pv PV]
//   --m, --pv: random-scan proposals per group and cycle (1..8, default 1) and their order (0 nibbles, 1 odd stride); image d
// SCHEDULE: file with 256 lines "fourT qs qc" (Q.4). ED: history length of the inertia rule (3..66).
// LAT/LATFAR describe the image (field latency within and across the two halves); they only enter the CPU reference.
#include "v80_device.hpp"
#include "xsca_v80_hw.h"
#include "sbw_beats.hpp"
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <stdexcept>
#include <sys/stat.h>
#include <thread>
#include <atomic>
#include <algorithm>
using namespace sbw;
static const uint32_t CMD_OFF = 0x000000, RUN_OFF = 0x800000, RES_OFF = 0xC00000;
static void launch_in(v80::Device &d, const std::vector<Beat> &b, uint32_t off) { d.write(off, &b[0][0], b.size() * 8, true); }
int main(int argc, char **argv) {
    try {
        if (argc < 13) throw std::runtime_error("arguments");
        std::string gpath = argv[1], uuid = argv[2], outdir = argv[4]; double mhz = atof(argv[3]); long id0 = atol(argv[5]); int trials = atoi(argv[6]);
        Params p; p.K = atoi(argv[7]); std::string sched = argv[8]; p.echo_delay = atoi(argv[9]); p.lat = atoi(argv[10]); p.lat_far = atoi(argv[11]); p.mode = atoi(argv[12]);
        if (p.echo_delay < 3 || p.echo_delay > 66) throw std::runtime_error("history length");
        bool exact = false, load = true; for (int a = 13; a < argc; a++) { if (!strcmp(argv[a], "--exact")) exact = true; if (!strcmp(argv[a], "--noload")) load = false;
            if (!strcmp(argv[a], "--m") && a + 1 < argc) p.mprop = atoi(argv[++a]); else if (!strcmp(argv[a], "--pv") && a + 1 < argc) p.pvar = atoi(argv[++a]); }
        if (p.mprop < 1 || p.mprop > 8 || p.pvar < 0 || p.pvar > 1) throw std::runtime_error("proposals");
        Schedule sc; if (!read_schedule(sched.c_str(), sc)) throw std::runtime_error("schedule file");
        p.stage_len = std::max(1, p.K / NST); p.fourT = sc.fourT; p.qs = sc.qs; p.qc = sc.qc;
        Graph g; FILE *f = fopen(gpath.c_str(), "r"); int n; long m; if (!f || fscanf(f, "%d %ld", &n, &m) != 2 || n != N) throw std::runtime_error("graph");
        g.w.assign(size_t(N) * N, 0);
        for (long e = 0; e < m; e++) { int i, j, w; if (fscanf(f, "%d %d %d", &i, &j, &w) != 3) throw std::runtime_error("edge"); g.w[size_t(i - 1) * N + j - 1] = w; g.w[size_t(j - 1) * N + i - 1] = w; g.sumw += w; }
        fclose(f);
        if (mkdir(outdir.c_str(), 0700) != 0) throw std::runtime_error("output directory exists");
        v80::Device dev; if (dev.uuid() != uuid) throw std::runtime_error("unexpected image UUID " + dev.uuid());
        dev.access(); dev.require_timer_idle();
        dev.wr(0x04, 0);
        uint64_t load_cycles = 0;
        if (load) {
            auto gb = graph_beats(g); launch_in(dev, gb, CMD_OFF);
            dev.wr64(XSCA_V80_CONTROL_ADDR_SRC_DATA, v80::HBM + CMD_OFF); dev.wr64(XSCA_V80_CONTROL_ADDR_DST_DATA, v80::HBM + RES_OFF);
            dev.wr(XSCA_V80_CONTROL_ADDR_NIN_DATA, uint32_t(gb.size())); dev.wr(XSCA_V80_CONTROL_ADDR_NOUT_DATA, 0);
            load_cycles = dev.run(60000);
        }
        { auto pb = param_beats(p); launch_in(dev, pb, RUN_OFF);
          dev.wr64(XSCA_V80_CONTROL_ADDR_SRC_DATA, v80::HBM + RUN_OFF); dev.wr64(XSCA_V80_CONTROL_ADDR_DST_DATA, v80::HBM + RES_OFF);
          dev.wr(XSCA_V80_CONTROL_ADDR_NIN_DATA, uint32_t(pb.size())); dev.wr(XSCA_V80_CONTROL_ADDR_NOUT_DATA, 0); dev.run(60000); }
        // device phase: one launch per trial, results kept in memory
        std::vector<std::vector<int8_t>> S(trials, std::vector<int8_t>(N)); std::vector<uint64_t> CY(trials); std::vector<long> FL(trials);
        for (int t = 0; t < trials; t++) {
            auto rb = run_beats(seeds(id0 + t)); launch_in(dev, rb, RUN_OFF);
            dev.wr(XSCA_V80_CONTROL_ADDR_NIN_DATA, uint32_t(rb.size())); dev.wr(XSCA_V80_CONTROL_ADDR_NOUT_DATA, RES_BEATS);
            CY[t] = dev.run(60000);
            auto r = dev.read(RES_OFF, RES_BEATS * 8);
            for (int i = 0; i < N; i++) S[t][i] = (r[i / 64] >> (i % 64) & 1) ? 1 : -1;
            FL[t] = long(r[(RES_BEATS - 1) * 8] & 0xFFFFFFFFu);
        }
        // scoring and (with --exact) comparison with the CPU reference, in parallel
        std::vector<int> CUT(trials); std::vector<char> MATCH(trials, 1); std::atomic<int> nx(0); std::vector<std::thread> th;
        unsigned nth = std::max(1u, std::min(20u, std::thread::hardware_concurrency()));
        for (unsigned k = 0; k < nth; k++) th.emplace_back([&] { for (;;) { int t = nx++; if (t >= trials) break;
            CUT[t] = g.cut(S[t]);
            if (exact) { Result ref = run(g, p, seeds(id0 + t)); MATCH[t] = ref.s == S[t] && ref.flips == FL[t]; } } });
        for (auto &x : th) x.join();
        FILE *out = fopen((outdir + "/trials.jsonl").c_str(), "w"); FILE *sp = fopen((outdir + "/spins.bin").c_str(), "wb");
        int ok = 0, mism = 0; double tsum = 0;
        for (int t = 0; t < trials; t++) {
            double ms = CY[t] / (mhz * 1e3); tsum += ms; ok += CUT[t] >= 33000; if (!MATCH[t]) mism++;
            fprintf(out, "{\"id\":%ld,\"cut\":%d,\"success\":%s,\"cycles\":%llu,\"device_ms\":%.6f,\"flips\":%ld%s}\n", id0 + t, CUT[t], CUT[t] >= 33000 ? "true" : "false",
                    (unsigned long long)CY[t], ms, FL[t], exact ? (MATCH[t] ? ",\"exact\":true" : ",\"exact\":false") : "");
            fwrite(S[t].data(), 1, N, sp);
        }
        fclose(out); fclose(sp);
        double pp = double(ok) / trials, tm = tsum / trials, R = pp >= 1 ? 1 : pp > 0 ? std::max(1.0, std::log(0.01) / std::log(1 - pp)) : INFINITY;
        char sum[1024];
        // whole-run TTS uses ceil(R); the interval is the Clopper-Pearson 95% interval of p (computed by the analysis script)
        snprintf(sum, sizeof sum, "{\"trials\":%d,\"successes\":%d,\"mean_device_ms\":%.6f,\"tts99_ms\":%.6f,\"mismatches\":%d,\"exact_checked\":%s,\"load_cycles\":%llu,\"K\":%d,\"schedule\":\"%s\",\"ed\":%d,\"lat\":%d,\"lat_far\":%d,\"mode\":%d,\"mprop\":%d,\"pvar\":%d,\"mhz\":%.7f,\"id0\":%ld,\"uuid\":\"%s\"}\n",
                 trials, ok, tm, tm * R, mism, exact ? "true" : "false", (unsigned long long)load_cycles, p.K, sched.substr(sched.find_last_of('/') + 1).c_str(), p.echo_delay, p.lat, p.lat_far, p.mode, p.mprop, p.pvar, mhz, id0, uuid.c_str());
        fputs(sum, stdout);
        FILE *fs = fopen((outdir + "/summary.json").c_str(), "w"); fputs(sum, fs); fclose(fs);
        return (exact && mism) ? 3 : 0;
    } catch (const std::exception &e) { fprintf(stderr, "ERROR: %s\n", e.what()); return 1; }
}

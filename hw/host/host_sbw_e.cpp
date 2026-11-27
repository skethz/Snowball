// Host for Snowball-W image e: loads the graph and schedule once, then runs one launch per trial with the on-card seeds
// (command 7: only the trial ID is written) and reads the compact summary (flips, H, ID echo); the cut comes from H.
// --spins: verify mode, every launch also reads the spins (spins.bin is written; cut of the spins must equal the cut from H).
// --exact: every trial is compared with the CPU reference (seeds(id)): cut and flips, and with --spins the spins bit for bit.
// Seed faults (a generated seed is zero) are repeated with explicit seeds (command 6) and counted as "fallbacks".
// usage: host_sbw_e GRAPH.rud UUID MHZ OUTDIR ID0 TRIALS K SCHEDULE ED LAT LATFAR MODE [--exact] [--spins] [--noload] [--m M] [--pv PV]
//        [--words W]   (same positional arguments as host_sbw; W = summary words read per fast launch, 2..4, default 3)
#include "sbw_e_host.hpp"
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <sys/stat.h>
#include <thread>
using namespace sbw;
int main(int argc, char **argv) {
    try {
        if (argc < 13) throw std::runtime_error("arguments");
        std::string gpath = argv[1], uuid = argv[2], outdir = argv[4]; double mhz = atof(argv[3]); long id0 = atol(argv[5]); int trials = atoi(argv[6]);
        Params p; p.K = atoi(argv[7]); std::string sched = argv[8]; p.echo_delay = atoi(argv[9]); p.lat = atoi(argv[10]); p.lat_far = atoi(argv[11]); p.mode = atoi(argv[12]);
        if (p.echo_delay < 3 || p.echo_delay > 66) throw std::runtime_error("history length");
        bool exact = false, load = true, spins = false; int words = 3;
        for (int a = 13; a < argc; a++) { if (!strcmp(argv[a], "--exact")) exact = true; else if (!strcmp(argv[a], "--noload")) load = false; else if (!strcmp(argv[a], "--spins")) spins = true;
            else if (!strcmp(argv[a], "--m") && a + 1 < argc) p.mprop = atoi(argv[++a]); else if (!strcmp(argv[a], "--pv") && a + 1 < argc) p.pvar = atoi(argv[++a]);
            else if (!strcmp(argv[a], "--words") && a + 1 < argc) words = atoi(argv[++a]); else throw std::runtime_error(std::string("option ") + argv[a]); }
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
        sbw_e::Engine eng(dev, g);
        uint64_t load_cycles = load ? eng.load_graph() : 0;
        eng.load_params(p); eng.arm();
        // device phase: one launch per trial, results kept in memory
        std::vector<sbw_e::Run> R(trials);
        for (int t = 0; t < trials; t++) R[t] = eng.run(uint64_t(id0 + t), spins, words);
        // comparison with the CPU reference, in parallel
        std::vector<char> MATCH(trials, 1); std::atomic<int> nx(0); std::vector<std::thread> th;
        unsigned nth = std::max(1u, std::min(20u, std::thread::hardware_concurrency()));
        if (exact) for (unsigned k = 0; k < nth; k++) th.emplace_back([&] { for (;;) { int t = nx++; if (t >= trials) break;
            Result ref = run(g, p, seeds(uint64_t(id0 + t)));
            bool ok = ref.flips == R[t].flips && g.cut(ref.s) == R[t].cut;
            if (!R[t].s.empty()) ok = ok && ref.s == R[t].s && R[t].verified;
            MATCH[t] = ok; } });
        for (auto &x : th) x.join();
        FILE *out = fopen((outdir + "/trials.jsonl").c_str(), "w"); FILE *sp = spins ? fopen((outdir + "/spins.bin").c_str(), "wb") : nullptr;
        int ok = 0, mism = 0, fb = 0, bad_verify = 0, rt = 0; double tsum = 0, hw = 0, hr = 0, hd = 0, ht = 0;
        for (int t = 0; t < trials; t++) {
            const auto &r = R[t]; double ms = r.cycles / (mhz * 1e3); tsum += ms; ok += r.cut >= 33000; if (!MATCH[t]) mism++; fb += r.fallback;
            if (spins && !r.verified) bad_verify++;
            rt += r.retry;
            hw += r.write_us; hd += r.run_us; hr += r.read_us; ht += r.total_us;
            fprintf(out, "{\"id\":%ld,\"cut\":%d,\"success\":%s,\"cycles\":%llu,\"device_ms\":%.6f,\"flips\":%ld,\"write_us\":%.3f,\"run_us\":%.3f,\"read_us\":%.3f,\"total_us\":%.3f%s%s%s}\n",
                    id0 + t, r.cut, r.cut >= 33000 ? "true" : "false", (unsigned long long)r.cycles, ms, r.flips, r.write_us, r.run_us, r.read_us, r.total_us,
                    r.fallback ? ",\"fallback\":true" : (r.retry ? ",\"retry\":true" : ""), spins ? (r.verified ? ",\"cut_spins_ok\":true" : ",\"cut_spins_ok\":false") : "",
                    exact ? (MATCH[t] ? ",\"exact\":true" : ",\"exact\":false") : "");
            if (sp) { if (r.s.size() != size_t(N)) throw std::runtime_error("missing spins"); fwrite(r.s.data(), 1, N, sp); }
        }
        fclose(out); if (sp) fclose(sp);
        double pp = double(ok) / trials, tm = tsum / trials, Rr = pp >= 1 ? 1 : pp > 0 ? std::max(1.0, std::log(0.01) / std::log(1 - pp)) : INFINITY;
        char sum[1400];
        snprintf(sum, sizeof sum, "{\"trials\":%d,\"successes\":%d,\"mean_device_ms\":%.6f,\"tts99_ms\":%.6f,\"mismatches\":%d,\"exact_checked\":%s,\"load_cycles\":%llu,\"K\":%d,\"schedule\":\"%s\",\"ed\":%d,\"lat\":%d,\"lat_far\":%d,\"mode\":%d,\"mprop\":%d,\"pvar\":%d,\"mhz\":%.7f,\"id0\":%ld,\"uuid\":\"%s\","
                 "\"path\":\"e\",\"spins_read\":%s,\"summary_words\":%d,\"fallbacks\":%d,\"echo_retries\":%d,\"verify_failures\":%d,\"mean_write_us\":%.3f,\"mean_run_us\":%.3f,\"mean_read_us\":%.3f,\"mean_total_us\":%.3f}\n",
                 trials, ok, tm, tm * Rr, mism, exact ? "true" : "false", (unsigned long long)load_cycles, p.K, sched.substr(sched.find_last_of('/') + 1).c_str(), p.echo_delay, p.lat, p.lat_far, p.mode, p.mprop, p.pvar, mhz, id0, uuid.c_str(),
                 spins ? "true" : "false", spins ? 4 : words, fb, rt, bad_verify, hw / trials, hd / trials, hr / trials, ht / trials);
        fputs(sum, stdout);
        FILE *fs = fopen((outdir + "/summary.json").c_str(), "w"); fputs(sum, fs); fclose(fs);
        return ((exact && mism) || bad_verify) ? 3 : 0;
    } catch (const std::exception &e) { fprintf(stderr, "ERROR: %s\n", e.what()); return 1; }
}

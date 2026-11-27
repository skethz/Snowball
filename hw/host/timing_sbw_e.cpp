// Host-side launch timing of Snowball-W image e versus the run length K (same JSON lines as timing_sbw.cpp for image d).
// Loads the graph once; per K writes the PARAM beats, arms the command-7 path, and runs TRIALS launches (IDs ID0..), recording
//   write_us  trial ID written into the resident command beat (two 32-bit words, no readback),
//   run_us    start register write .. ap_done seen, low cycle-counter word read, ap_continue,
//   read_us   summary words read back (flips, H, ID echo),
//   cycles    the on-card cycle counter between start and done (the t_a of the TTS tables), cut from H.
// Then VERIFY more launches per K repeat IDs ID0..ID0+VERIFY-1 in verify mode (spins read back; cut of the spins must equal the
// cut from H, and cut and flips must equal the fast launch of the same ID); with --exact those trials are also compared with
// the CPU reference bit for bit (spins and flips).
// usage: timing_sbw_e GRAPH.rud UUID MHZ OUTFILE ID0 TRIALS SCHEDULE ED LAT LATFAR K1,K2,... [--verify V] [--words W] [--exact]
//        [--mode M] [--m MPROP] [--pv PVAR]
#include "sbw_e_host.hpp"
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <sstream>
#include <thread>
using namespace sbw;
int main(int argc, char **argv) {
    try {
        if (argc < 12) throw std::runtime_error("arguments");
        std::string gpath = argv[1], uuid = argv[2], outf = argv[4]; double mhz = atof(argv[3]); long id0 = atol(argv[5]); int trials = atoi(argv[6]);
        std::string sched = argv[7]; Params p; p.echo_delay = atoi(argv[8]); p.lat = atoi(argv[9]); p.lat_far = atoi(argv[10]); p.mode = 0;
        std::vector<int> Ks; { std::stringstream ss(argv[11]); std::string k; while (std::getline(ss, k, ',')) Ks.push_back(atoi(k.c_str())); }
        int nver = 4, words = 3; bool exact = false;
        for (int a = 12; a < argc; a++) { std::string k = argv[a];
            if (k == "--verify" && a + 1 < argc) nver = atoi(argv[++a]); else if (k == "--words" && a + 1 < argc) words = atoi(argv[++a]);
            else if (k == "--exact") exact = true; else if (k == "--mode" && a + 1 < argc) p.mode = atoi(argv[++a]);
            else if (k == "--m" && a + 1 < argc) p.mprop = atoi(argv[++a]); else if (k == "--pv" && a + 1 < argc) p.pvar = atoi(argv[++a]);
            else throw std::runtime_error("option " + k); }
        if (nver < 0 || nver > trials) throw std::runtime_error("verify count");
        Schedule sc; if (!read_schedule(sched.c_str(), sc)) throw std::runtime_error("schedule file");
        p.fourT = sc.fourT; p.qs = sc.qs; p.qc = sc.qc;
        Graph g; FILE *f = fopen(gpath.c_str(), "r"); int n; long m; if (!f || fscanf(f, "%d %ld", &n, &m) != 2 || n != N) throw std::runtime_error("graph");
        g.w.assign(size_t(N) * N, 0);
        for (long e = 0; e < m; e++) { int i, j, w; if (fscanf(f, "%d %d %d", &i, &j, &w) != 3) throw std::runtime_error("edge"); g.w[size_t(i - 1) * N + j - 1] = w; g.w[size_t(j - 1) * N + i - 1] = w; g.sumw += w; }
        fclose(f);
        FILE *out = fopen(outf.c_str(), "wx"); if (!out) throw std::runtime_error("output file exists");
        v80::Device dev; if (dev.uuid() != uuid) throw std::runtime_error("unexpected image UUID " + dev.uuid());
        dev.access(); dev.require_timer_idle();
        dev.wr(0x04, 0);
        sbw_e::Engine eng(dev, g);
        { auto t0 = sbw_e::clk::now(); uint64_t c = eng.load_graph(); auto t1 = sbw_e::clk::now();
          fprintf(out, "{\"phase\":\"graph\",\"beats\":%d,\"total_us\":%.3f,\"cycles\":%llu,\"device_us\":%.3f,\"path\":\"e\"}\n", N * 32 + G, sbw_e::us(t0, t1), (unsigned long long)c, c / mhz); }
        int bad = 0;
        for (int K : Ks) {
            p.K = K; p.stage_len = std::max(1, K / NST);
            eng.load_params(p); eng.arm();
            std::vector<sbw_e::Run> fast(trials), ver(nver);
            for (int t = 0; t < trials; t++) fast[t] = eng.run(uint64_t(id0 + t), false, words);
            for (int t = 0; t < nver; t++) ver[t] = eng.run(uint64_t(id0 + t), true);
            std::vector<int> ex(nver, -1);
            if (exact) { std::atomic<int> nx(0); std::vector<std::thread> th; unsigned nth = std::max(1u, std::min(20u, std::thread::hardware_concurrency()));
                for (unsigned k = 0; k < nth; k++) th.emplace_back([&] { for (;;) { int t = nx++; if (t >= nver) break; Result r = sbw::run(g, p, seeds(uint64_t(id0 + t)));
                    ex[t] = r.s == ver[t].s && r.flips == ver[t].flips; } });
                for (auto &x : th) x.join(); }
            auto rec = [&](const sbw_e::Run &r, bool v, int e) {
                fprintf(out, "{\"phase\":\"run\",\"K\":%d,\"id\":%llu,\"cycles\":%llu,\"device_us\":%.3f,\"write_us\":%.3f,\"run_us\":%.3f,\"read_us\":%.3f,\"total_us\":%.3f,\"cut\":%d,"
                        "\"flips\":%ld,\"path\":\"e\",\"verify\":%s,\"words\":%d,\"fault\":%s,\"fallback\":%s,\"retry\":%s%s%s}\n",
                        K, (unsigned long long)r.id, (unsigned long long)r.cycles, r.cycles / mhz, r.write_us, r.run_us, r.read_us, r.total_us, r.cut, r.flips,
                        v ? "true" : "false", v ? 4 : words, r.fault ? "true" : "false", r.fallback ? "true" : "false", r.retry ? "true" : "false",
                        v ? (r.verified ? ",\"cut_spins_ok\":true" : ",\"cut_spins_ok\":false") : "", e < 0 ? "" : (e ? ",\"exact\":true" : ",\"exact\":false")); };
            for (int t = 0; t < trials; t++) rec(fast[t], false, -1);
            for (int t = 0; t < nver; t++) { rec(ver[t], true, ex[t]);
                if (!ver[t].verified || ver[t].cut != fast[t].cut || ver[t].flips != fast[t].flips || ex[t] == 0) bad++; }
            fflush(out);
        }
        fclose(out);
        if (bad) { fprintf(stderr, "ERROR: %d verify-mode inconsistencies\n", bad); return 3; }
        return 0;
    } catch (const std::exception &e) { fprintf(stderr, "ERROR: %s\n", e.what()); return 1; }
}

// Test vectors for the RTL: beats.hex (one 512-bit beat per line) and expect.hex (result beats per trial).
// usage: sbw_gen K LAT LAT_FAR MODE TRIALS STAGE_LEN ED [graph.rud]   (without a graph file: random +-1 complete graph, seed 7)
// The inertia tables are synthetic and exercise negative and positive values: qs falls from +6 to -20 (Q.4 x16), qc from +25 to +1.
// Image e: SBW_CMD = 6 (explicit seed beats, default), 7 (trial ID, seeds generated on the card) or mix (7, 6, 7, ...);
// SBW_IDS = comma-separated trial IDs (default 905000, 905001, ...; "fK" = an ID whose generated seed K is zero, i.e. a seed fault).
// The last result beat of a trial is the summary beat (flips, fault, H = sum s_i f_i, trial ID, command); the generator checks
// that the cut obtained from H equals Graph::cut of the final spins. trials.txt lists id, command, cut, H, flips, fault per trial.
#include "sbw_beats.hpp"
#include "sbw_test_ids.hpp"
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
using namespace sbw;
static void put(FILE *f, const Beat &b) { for (int w = 7; w >= 0; w--) fprintf(f, "%016llx", (unsigned long long)b[w]); fputc('\n', f); }
int main(int argc, char **argv) {
    Params p; p.K = atoi(argv[1]); p.lat = atoi(argv[2]); p.lat_far = atoi(argv[3]); p.mode = atoi(argv[4]); int trials = atoi(argv[5]); p.stage_len = atoi(argv[6]); p.echo_delay = atoi(argv[7]);
    if (getenv("SBW_M")) p.mprop = atoi(getenv("SBW_M")); if (getenv("SBW_PV")) p.pvar = atoi(getenv("SBW_PV"));   // random-scan proposals (image d)
    std::string cmd = getenv("SBW_CMD") ? getenv("SBW_CMD") : "6";
    std::vector<uint64_t> ids;
    if (getenv("SBW_IDS")) { std::string s = getenv("SBW_IDS"); size_t a = 0;
        while (a < s.size()) { size_t e = s.find(',', a); if (e == std::string::npos) e = s.size(); std::string t = s.substr(a, e - a);
            ids.push_back(t[0] == 'f' ? zero_seed_id(atoi(t.c_str() + 1)) : strtoull(t.c_str(), nullptr, 10)); a = e + 1; } }
    while (int(ids.size()) < trials) ids.push_back(905000 + ids.size());
    Schedule sc = constant_q(40, 4, 0); p.fourT = sc.fourT; p.qs.resize(NST); p.qc.resize(NST);
    for (int k = 0; k < NST; k++) { p.qs[k] = int16_t(96 - (k * 416) / (NST - 1)); p.qc[k] = int16_t(400 - (k * 384) / (NST - 1)); }
    Graph g; g.w.assign(size_t(N) * N, 0);
    if (argc > 8) { FILE *f = fopen(argv[8], "r"); int n; long m; if (!f || fscanf(f, "%d %ld", &n, &m) != 2 || n != N) return 2;
        for (long e = 0; e < m; e++) { int i, j, w; if (fscanf(f, "%d %d %d", &i, &j, &w) != 3) return 3; g.w[size_t(i - 1) * N + j - 1] = w; g.w[size_t(j - 1) * N + i - 1] = w; g.sumw += w; }
        fclose(f);
    } else { uint64_t z = 7; for (int i = 0; i < N; i++) for (int j = i + 1; j < N; j++) { int w = (splitmix(z) >> 40 & 1) ? 1 : -1; g.w[size_t(i) * N + j] = w; g.w[size_t(j) * N + i] = w; g.sumw += w; } }
    FILE *fb = fopen("beats.hex", "w"), *fe = fopen("expect.hex", "w"), *ft = fopen("trials.txt", "w"); long nb = 0;
    for (auto &b : graph_beats(g)) { put(fb, b); nb++; }
    for (auto &b : param_beats(p)) { put(fb, b); nb++; }
    int badcut = 0;
    for (int t = 0; t < trials; t++) {
        const uint64_t id = ids[t]; const bool gen = cmd == "7" || (cmd == "mix" && t % 2 == 0);
        Summary m; m.op = gen ? 7 : 6; std::vector<uint32_t> sd;
        if (gen) { put(fb, runid_beat(id)); nb++; sd = seeds_direct(id); m.fault = seed_fault(id); m.id = id; }
        else { sd = seeds(id); for (auto &b : run_beats(sd)) { put(fb, b); nb++; } }
        Result r = run(g, p, sd);
        for (int k = 0; k < RES_BEATS - 1; k++) { Beat b{}; for (int i = k * 512; i < N && i < (k + 1) * 512; i++) if (r.s[i] > 0) setbits(b, i - k * 512, 1, 1); put(fe, b); }
        m.flips = r.flips; m.H = g.energy(r.s); put(fe, summary_beat(m));
        const int cut = g.cut(r.s); if (g.cut_from_energy(m.H) != cut) badcut++;
        fprintf(ft, "%llu %d %d %ld %ld %d\n", (unsigned long long)id, m.op, cut, m.H, r.flips, int(m.fault));
        fprintf(stderr, "trial %d id %llu cmd %d cut %d H %ld flips %ld fault %d\n", t, (unsigned long long)id, m.op, cut, m.H, r.flips, int(m.fault)); }
    fclose(fb); fclose(fe); fclose(ft); printf("%ld\n", nb);
    if (badcut) { fprintf(stderr, "cut_from_energy != cut for %d trials\n", badcut); return 4; }
    return 0;
}

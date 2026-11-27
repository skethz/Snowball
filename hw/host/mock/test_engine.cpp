// Host-path test of image e against the mock V80 (mock_ami.cpp): fast and verify launches, a seed-fault ID (fallback to
// command 6), the ID echo, and the AMI calls per launch. usage: test_engine GRAPH.rud SCHEDULE K MODE MPROP PVAR
#include "sbw_e_host.hpp"
#include "sbw_test_ids.hpp"
#include <cstdio>
#include <cstdlib>
using namespace sbw;
extern long mock_n_wr, mock_n_rd, mock_n_wrr, mock_n_rdr, mock_w_wrr, mock_w_rdr, mock_runs, mock_faults;
int main(int argc, char **argv) {
    if (argc != 7) return 2;
    Params p; p.K = atoi(argv[3]); p.mode = atoi(argv[4]); p.mprop = atoi(argv[5]); p.pvar = atoi(argv[6]); p.echo_delay = 12; p.lat = 4; p.lat_far = 5;
    p.stage_len = std::max(1, p.K / NST);
    Schedule sc; if (!read_schedule(argv[2], sc)) return 2; p.fourT = sc.fourT; p.qs = sc.qs; p.qc = sc.qc;
    Graph g; FILE *f = fopen(argv[1], "r"); int n; long m; if (!f || fscanf(f, "%d %ld", &n, &m) != 2 || n != N) return 2; g.w.assign(size_t(N) * N, 0);
    for (long e = 0; e < m; e++) { int i, j, w; if (fscanf(f, "%d %d %d", &i, &j, &w) != 3) return 3; g.w[size_t(i - 1) * N + j - 1] = w; g.w[size_t(j - 1) * N + i - 1] = w; g.sumw += w; }
    fclose(f);
    v80::Device dev; dev.access(); dev.require_timer_idle(); dev.wr(0x04, 0);
    sbw_e::Engine eng(dev, g);
    eng.load_graph(); eng.load_params(p); eng.arm();
    const uint64_t fid = zero_seed_id(7);                        // generated spin seed 7 is zero: the card flags a fault
    std::vector<uint64_t> ids = {940000, 940001, 940777, 941023, fid, 0xFEDCBA9876543210ull};
    int bad = 0;
    for (int v = 0; v < 2; v++) for (int words = 2; words <= (v ? 2 : 4); words++) for (uint64_t id : ids) {
        long a0 = mock_n_wr, a1 = mock_n_rd, a2 = mock_n_wrr, a3 = mock_n_rdr, a4 = mock_w_wrr, a5 = mock_w_rdr;
        sbw_e::Run r = eng.run(id, v == 1, words);
        Result ref = run(g, p, seeds(id));
        bool ok = r.flips == ref.flips && r.cut == g.cut(ref.s) && r.fallback == seed_fault(id) && (!v || (r.s == ref.s && r.verified));
        bad += !ok;
        printf("%s id %016llx %s words %d: cut %d (ref %d) flips %ld (ref %ld) fallback %d retry %d | AMI calls: reg writes %ld, reg reads %ld, write_range %ld (%ld words), read_range %ld (%ld words)\n",
               ok ? "ok  " : "BAD ", (unsigned long long)id, v ? "verify" : "fast  ", v ? 4 : words, r.cut, g.cut(ref.s), r.flips, ref.flips, int(r.fallback), int(r.retry),
               mock_n_wr - a0, mock_n_rd - a1, mock_n_wrr - a2, mock_w_wrr - a4, mock_n_rdr - a3, mock_w_rdr - a5);
    }
    printf("mock runs %ld, faults flagged by the card model %ld, failures %d\n%s\n", mock_runs, mock_faults, bad, bad ? "FAIL" : "PASS");
    return bad != 0;
}

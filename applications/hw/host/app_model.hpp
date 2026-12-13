// The model at the geometry of a problem, for app_gen and the mock device (not for the board host): model/sbm_lib.cpp, the
// batch library over the cycle-level model snowball_model.cpp, with SbmParams::G = the problem's G. There is no engine code here.
//   runs(ids)        sbm_run_batch (seeds gsbw::seeds(id, 16 G, G) inside the library)
//   run_seeds(seeds) explicit seeds (command 6, and the on-card seeds of a command-7 run with a seed fault): gsbw::run on the
//                    library's own graph and parameters (dense_graph, model_params at G), the call sbm_run_batch makes per run;
//                    app_gen checks for every ID that run_seeds(run_seeds(id, G)) equals runs({id}).
// Outputs of a run: final spins s (n), flips, E = final_e = sum_{i<j} w_ij s_i s_j + sum_i hf_i s_i. Derived here:
// H = 2 E - sum_i hf_i s_i (the card's H, app_beats.hpp) and the 16 G slots (padding slots at the top bit of their seeds).
#pragma once
#include "sbm_lib.cpp"
#include "app_beats.hpp"
namespace app {
struct ModelRun { std::vector<int8_t> slots; int64_t flips = 0, E = 0, H = 0; };
class Model {
public:
    // throws if the library refuses the problem (its own checks: parameters, G, couplings, datapath width at n)
    explicit Model(const Problem &p) : p_(p) {
        sp_.K = p.K; sp_.ED = p.ED; sp_.lat = p.lat; sp_.lat_far = p.lat_far; sp_.mode = p.mode; sp_.mprop = p.mprop; sp_.pvar = p.pvar;
        sp_.upd = 0; sp_.xb = p.geo.XB; sp_.B = p.geo.B; sp_.track_best = 0; sp_.G = p.geo.G;
        if (p.fourT.size() != size_t(NST) || p.qs.size() != size_t(NST) || p.qc.size() != size_t(NST)) throw std::runtime_error("model: schedule table size");
        for (int k = 0; k < NST; k++) { sp_.fourT[k] = p.fourT[k]; sp_.qs[k] = p.qs[k]; sp_.qc[k] = p.qc[k]; }
        int rc = check_params(&sp_);
        if (!rc) rc = check_groups(p.n, &sp_);
        if (!rc) rc = check_problems(1, p.n, p.w.data(), p.hf.data(), p.geo.B);
        if (rc) throw std::runtime_error(std::string("model/sbm_lib.cpp refuses the problem: ") + sbm_strerror(rc));
        gsbw::XB = p.geo.XB;
        dense_graph(g_, p.n, p.w.data(), p.hf.data(), p.geo.G); gp_ = model_params(&sp_); gp_.track_best = false;
        if (g_.np != p.geo.slots() || g_.G != p.geo.G) throw std::runtime_error("model: graph geometry");
    }
    const SbmParams &params() const { return sp_; }
    // gsbw::seeds of the model for trial ID id at this geometry (16 G spin and G group generators)
    std::vector<uint32_t> model_seeds(int64_t id) const { return gsbw::seeds(uint64_t(id), g_.np, g_.G); }
    std::vector<ModelRun> runs(const std::vector<int64_t> &ids, int threads) const {
        const size_t R = ids.size(), n = size_t(p_.n);
        std::vector<int8_t> s(R * n); std::vector<int64_t> E(R), F(R);
        const int rc = sbm_run_batch(1, p_.n, p_.w.data(), p_.hf.data(), int(R), ids.data(), &sp_, threads, s.data(), nullptr, nullptr, E.data(), F.data());
        if (rc) throw std::runtime_error(std::string("sbm_run_batch: ") + sbm_strerror(rc));
        std::vector<ModelRun> out(R);
        for (size_t r = 0; r < R; r++) out[r] = finish(std::vector<int8_t>(s.begin() + r * n, s.begin() + (r + 1) * n), F[r], E[r], app::run_seeds(uint64_t(ids[r]), p_.geo.G));
        return out;
    }
    ModelRun run_seeds(const std::vector<uint32_t> &seeds) const {
        if (seeds.size() != size_t(p_.geo.nseeds())) throw std::runtime_error("model: need 17 G seeds");
        gsbw::XB = p_.geo.XB;
        const auto r = gsbw::run(g_, gp_, seeds);
        return finish(r.s, r.flips, g_.energy(r.s), seeds);
    }
private:
    const Problem &p_; SbmParams sp_{}; gsbw::Graph g_; gsbw::Params gp_;
    ModelRun finish(const std::vector<int8_t> &s, int64_t flips, int64_t E, const std::vector<uint32_t> &seeds) const {
        ModelRun m; m.flips = flips; m.E = E; int64_t hs = 0;
        for (int i = 0; i < p_.n; i++) hs += int64_t(p_.hf[i]) * s[i];
        m.H = 2 * E - hs; m.slots = slot_spins(p_.geo, s, seeds);
        return m;
    }
};
}  // namespace app

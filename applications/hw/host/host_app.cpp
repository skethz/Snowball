// Host program of the two configurations (1,536 and 688 spins): beat contract app_beats.hpp; problem files, result files and
// images.json problem.hpp.
// usage: host_app UUID JOBDIR [--loop-s SECONDS]
//   images.json: $SBW_IMAGES, else the path compiled in as APP_IMAGES_JSON (compile_hosts.sh, run_mock_test.sh: hw/host/images.json).
//   Its path and the SHA-256 of the bytes read are printed with every problem ("images_json", "images_sha256").
// Before any device write: UUID must be in images.json; every JOBDIR/*.prob is read and checked (validate) and must have the
// image's G, B, HW, XB and the images' field latency 4 / 5; no NAME.res or NAME.host.json may exist beside a NAME.prob; the card's
// UUID must be UUID.
// Then for every problem, in name order:
//   load  all load beats (couplings, H0, parameters) staged at HBM 0 in chunks of at most 8 MiB, one launch each, then the
//         resident command-7 beat. Every staged range is read back and compared (as hw/host/host_sbw_e.cpp does for the K2000 image). load_cycles: device
//         cycles of the load launches. Host time, split: encode (the beats from the problem), write (HBM writes), verify
//         (readback and compare), launch (programming and polling the load launches), arm (programming the resident command-7
//         beat and the idle check). load_host_us = from encoding to the armed engine (the .res field; the sum of the five),
//         load_host_us_no_verify = load_host_us - verify.
//   runs  per trial ID: the ID written into the resident command-7 beat, one launch, every result beat read
//         (the spins of every run and the summary). The summary must report command 7; an echo of another ID (the launch read
//         the beat before the posted ID write landed) repeats the launch once, a second mismatch is an error. A seed fault
//         repeats the run with explicit seeds (command 6, run_seeds(id, G)) and sets fallback.
//         The final launch of a run is the one whose result it reports: the command-6 launch after a seed fault, the repeated
//         launch after an ID-echo mismatch, else its only launch. The .res cycles and host_us
//         of a run are its final launch's: device cycles, and host time from the ID write (command 6: from encoding its seed
//         beats) to the end of the result read (command 6: and re-arming command 7). NAME.host.json also holds, per run, the
//         sums over all its launches (cycles_all, host_us_all), the launch count, and the final launch's split into write
//         (ID write; command 6: seed beats encoded, written, verified, programmed), run (start to done) and read (the result
//         beats: spins and summary).
//   check after the runs: padding slots hold the top bit of their seeds, no bit past 16 G is set, and H is the H of the
//         returned spins (Energy); a failure is an error.
//   --loop-s S (power measurement): after the first pass over the IDs, the IDs run again in the same order, pass after pass,
//         until S seconds have passed since the first pass began; every later run must equal its first-pass run (spins, flips,
//         H), else an error. The .res and the per-run arrays hold the first pass; "loop" gives the passes, runs, launches, the
//         sums of the final launches' cycles and host time, the wall time, and its start and end on the system clock (s since
//         the epoch, for the power samples).
//   NAME.host.json (summary and per-run arrays, through NAME.host.json.tmp), then NAME.res (through NAME.res.tmp); stdout: the
//   summary as one JSON line per problem.
// Exit: 0 done; 3 refused before any device write: UUID not in images.json, a problem's G/B/HW/XB other than the image's or its
//   lat/lat_far other than 4/5, or the card's UUID other than UUID; 2 refused before any device write for other input errors
//   (arguments, images.json, no or an invalid problem file, an existing .res or .host.json); 1 device or run error.
#include "v80_device.hpp"
#include "xsca_v80_hw.h"
#include "app_beats.hpp"
#include "sha256.hpp"
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <dirent.h>
#include <stdexcept>
#include <string>
#include <sys/stat.h>
#include <vector>
#ifndef APP_IMAGES_JSON
#define APP_IMAGES_JSON ""
#endif
using namespace app;
namespace {
constexpr uint32_t CMD_OFF = 0x000000, CHUNK_BYTES = 0x800000, ID_OFF = 0xA00000, ALT_OFF = 0xA01000, RES_OFF = 0xC00000;
using clk = std::chrono::steady_clock;
double us(clk::time_point a, clk::time_point b) { return std::chrono::duration<double, std::micro>(b - a).count(); }
double epoch_s() { return std::chrono::duration<double>(std::chrono::system_clock::now().time_since_epoch()).count(); }
struct Refused : std::runtime_error { int code; Refused(int c, const std::string &m) : std::runtime_error(m), code(c) {} };

struct LoadTimes { uint64_t cycles = 0; int chunks = 0; size_t beats = 0; double encode_us = 0, write_us = 0, verify_us = 0, launch_us = 0, arm_us = 0, total_us = 0; };
struct Launch { uint64_t cycles = 0; double write_us = 0, run_us = 0, read_us = 0, host_us = 0; };
struct RunOut {
    uint64_t id = 0; int64_t flips = 0, H = 0; bool fallback = false; int retries = 0, launches = 0;
    uint64_t cycles_all = 0; double host_us_all = 0; Launch fin; std::vector<int8_t> slots;
};

class Engine {
public:
    Engine(v80::Device &d, const Geometry &g) : d_(d), g_(g), sw_(uint32_t(g.spin_beats()) * 16), nres_(uint32_t(g.res_beats())) {}
    void load(const Problem &p, LoadTimes &lt) {
        lt = LoadTimes();
        const auto t0 = clk::now();
        const std::vector<Beat> b = load_beats(p);
        lt.encode_us = us(t0, clk::now()); lt.beats = b.size();
        const size_t per = CHUNK_BYTES / 64;
        for (size_t a = 0; a < b.size(); a += per) { const size_t nb = std::min(per, b.size() - a);
            stage(CMD_OFF, &b[a][0], nb * 8, lt);
            const auto l0 = clk::now(); program(CMD_OFF, uint32_t(nb), 0); lt.cycles += start_poll(60000); lt.launch_us += us(l0, clk::now()); lt.chunks++; }
        const Beat r = runid_beat(0); stage(ID_OFF, &r[0], 8, lt);
        const auto a0 = clk::now(); program(ID_OFF, 1, nres_);
        if (!(d_.rd(0) & 4)) throw std::runtime_error("engine busy after the load");
        const auto a1 = clk::now(); lt.arm_us = us(a0, a1); lt.total_us = us(t0, a1);
    }
    RunOut run(uint64_t id) {
        RunOut r; r.id = id; std::vector<uint32_t> buf(sw_ + 5);
        for (int attempt = 0;; attempt++) {
            uint32_t w[2] = {uint32_t(id), uint32_t(id >> 32)};
            Launch L; const auto t0 = clk::now();
            v80::check(ami_mem_bar_write_range(d_.h, 2, ID_OFF, 2, w), "Write trial ID");
            const auto t1 = clk::now(); L.cycles = start_poll(60000);
            const auto t2 = clk::now(); read32(RES_OFF, sw_ + 5, buf.data());
            const auto t3 = clk::now();
            L.write_us = us(t0, t1); L.run_us = us(t1, t2); L.read_us = us(t2, t3); L.host_us = us(t0, t3);
            count(r, L);
            const Summary m = parse_summary(buf.data() + sw_);
            if (m.op != 7) throw std::runtime_error("summary of a command-7 launch reports command " + std::to_string(m.op));
            if (m.id != id) {
                if (attempt) throw std::runtime_error("trial-ID echo mismatch twice for ID " + std::to_string(id));
                r.retries++; continue; }
            if (m.fault) { fallback(r); return r; }
            r.flips = m.flips; r.H = m.H;
            if (!unpack_slots(g_, buf.data(), r.slots)) throw std::runtime_error("spin bits past 16 G set for ID " + std::to_string(id));
            return r;
        }
    }
private:
    v80::Device &d_; Geometry g_; uint32_t sw_, nres_;
    static void count(RunOut &r, const Launch &L) { r.launches++; r.cycles_all += L.cycles; r.host_us_all += L.host_us; r.fin = L; }
    // HBM write, then the readback compare, timed apart
    void stage(uint32_t off, const uint64_t *data, size_t words, LoadTimes &lt) {
        const auto t0 = clk::now(); d_.write(off, data, words, false);
        const auto t1 = clk::now();
        if (std::memcmp(d_.read(off, words).data(), data, words * 8)) throw std::runtime_error("HBM staging readback mismatch");
        lt.write_us += us(t0, t1); lt.verify_us += us(t1, clk::now());
    }
    void fallback(RunOut &r) {           // command 6 with run_seeds(id, G), then back to the resident command-7 beat
        Launch L; const auto t0 = clk::now();
        const std::vector<Beat> rb = run_beats(run_seeds(r.id, g_.G));
        d_.write(ALT_OFF, &rb[0][0], rb.size() * 8, true); program(ALT_OFF, uint32_t(rb.size()), nres_);
        const auto t1 = clk::now(); L.cycles = start_poll(60000);
        const auto t2 = clk::now();
        std::vector<uint32_t> buf(sw_ + 5); read32(RES_OFF, sw_ + 5, buf.data());
        const auto t3 = clk::now();
        program(ID_OFF, 1, nres_);
        L.write_us = us(t0, t1); L.run_us = us(t1, t2); L.read_us = us(t2, t3); L.host_us = us(t0, clk::now());
        count(r, L); r.fallback = true;
        const Summary m = parse_summary(buf.data() + sw_);
        if (m.fault || m.id || m.op != 6) throw std::runtime_error("command-6 fallback run inconsistent for ID " + std::to_string(r.id));
        r.flips = m.flips; r.H = m.H;
        if (!unpack_slots(g_, buf.data(), r.slots)) throw std::runtime_error("spin bits past 16 G set for ID " + std::to_string(r.id));
    }
    void program(uint32_t src, uint32_t nin, uint32_t nout) {
        d_.wr64(XSCA_V80_CONTROL_ADDR_SRC_DATA, v80::HBM + src); d_.wr64(XSCA_V80_CONTROL_ADDR_DST_DATA, v80::HBM + RES_OFF);
        d_.wr(XSCA_V80_CONTROL_ADDR_NIN_DATA, nin); d_.wr(XSCA_V80_CONTROL_ADDR_NOUT_DATA, nout);
    }
    void read32(uint32_t off, uint32_t n, uint32_t *out) { v80::check(ami_mem_bar_read_range(d_.h, 2, off, n, out), "Read HBM"); }
    // ap_ctrl_chain: start, poll ap_done, read the low counter word (launches are far below 2^32 cycles), ap_continue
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
};

// later passes of --loop-s: counts and sums over every run (the first pass included)
struct Loop { int passes = 0; long runs = 0, launches = 0, fallbacks = 0; double cycles_final = 0, host_us_final = 0, wall_s = 0, t_start = 0, t_end = 0;
    void add(const RunOut &r) { runs++; launches += r.launches; fallbacks += r.fallback; cycles_final += double(r.fin.cycles); host_us_final += r.fin.host_us; } };

// reads and checks a problem for the image: 0, or 2 (unreadable or invalid) / 3 (another image or latency) with the reason
int check_problem(const std::string &path, const ImageSpec &img, Problem &p, std::string &why) {
    why = read_problem(path, p); if (!why.empty()) return 2;
    if (p.geo != img.geo) { why = path + ": problem for " + p.geo.str() + ", image " + img.uuid + " (" + img.name + ") has " + img.geo.str(); return 3; }
    if (p.lat != LAT || p.lat_far != LAT_FAR) { why = path + ": field latency " + std::to_string(p.lat) + " / " + std::to_string(p.lat_far) + ", the images have 4 / 5"; return 3; }
    why = validate(p); if (!why.empty()) { why = path + ": " + why; return 2; }
    return 0;
}
bool exists(const std::string &path) { struct stat st; return stat(path.c_str(), &st) == 0; }
std::string jstr(const std::string &s) {
    std::string o = "\"";
    for (const char c : s) { if (c == '"' || c == '\\') { o += '\\'; o += c; }
        else if ((unsigned char)c < 0x20) { char b[8]; snprintf(b, sizeof b, "\\u%04x", unsigned(c)); o += b; } else o += c; }
    return o + "\"";
}
std::string fnum(double v, int digits = 3) { char b[64]; snprintf(b, sizeof b, "%.*f", digits, v); return b; }
std::string inum(long long v) { return std::to_string(v); }
// full precision (round trip of a double): the clock, so device times use the image table's value, not a rounded one
std::string gnum(double v) { char b[64]; snprintf(b, sizeof b, "%.17g", v); return b; }
template <class F> std::string jarr(size_t n, F f) { std::string o = "["; for (size_t i = 0; i < n; i++) { if (i) o += ","; o += f(i); } return o + "]"; }
// text to path through path.tmp, renamed when complete; "" or the error
std::string write_text(const std::string &path, const std::string &text) {
    const std::string tmp = path + ".tmp"; FILE *f = fopen(tmp.c_str(), "wb"); if (!f) return "cannot write " + tmp;
    const bool ok = fwrite(text.data(), 1, text.size(), f) == text.size();
    if (fclose(f) || !ok) return "write error " + tmp;
    if (rename(tmp.c_str(), path.c_str())) return "cannot rename " + tmp;
    return "";
}
}  // namespace

int main(int argc, char **argv) {
    try {
        double loop_s = 0;
        if (argc == 5 && std::string(argv[3]) == "--loop-s") {
            char *e = nullptr; loop_s = strtod(argv[4], &e);
            if (e == argv[4] || *e || !(loop_s > 0) || loop_s > 86400) throw Refused(2, "--loop-s needs a number of seconds in (0, 86400]");
        } else if (argc != 3) throw Refused(2, "usage: host_app UUID JOBDIR [--loop-s SECONDS]");
        const std::string uuid = argv[1], dir = argv[2];
        const char *env = getenv("SBW_IMAGES"); const std::string ipath = env && *env ? env : APP_IMAGES_JSON;
        if (ipath.empty()) throw Refused(2, "no images.json: set SBW_IMAGES or compile with -DAPP_IMAGES_JSON");
        std::map<std::string, ImageSpec> images; std::string itext; std::string why = read_images(ipath, images, &itext);
        if (!why.empty()) throw Refused(2, why);
        const std::string isha = sha256_hex(itext);
        const auto it = images.find(uuid);
        if (it == images.end()) throw Refused(3, "UUID " + uuid + " is not in " + ipath);
        const ImageSpec img = it->second;
        std::vector<std::string> names;
        if (DIR *d = opendir(dir.c_str())) { while (const dirent *e = readdir(d)) { const std::string s = e->d_name;
                if (s.size() > 5 && s.compare(s.size() - 5, 5, ".prob") == 0) names.push_back(s); }
            closedir(d); }
        else throw Refused(2, "cannot read the job directory " + dir);
        std::sort(names.begin(), names.end());
        if (names.empty()) throw Refused(2, "no .prob file in " + dir);
        for (const auto &nm : names) {
            Problem p; const int rc = check_problem(dir + "/" + nm, img, p, why);
            if (rc) throw Refused(rc, why);
            const std::string base = dir + "/" + nm.substr(0, nm.size() - 5);
            for (const char *sfx : {".res", ".host.json"}) if (exists(base + sfx)) throw Refused(2, base + sfx + " exists");
        }
        v80::Device dev;
        const std::string card = dev.uuid();
        if (card != uuid) throw Refused(3, "the card's image UUID is " + card + ", not " + uuid);
        dev.access(); dev.require_timer_idle();
        dev.wr(0x04, 0);
        Engine eng(dev, img.geo);
        for (const auto &nm : names) {
            const std::string path = dir + "/" + nm, base = dir + "/" + nm.substr(0, nm.size() - 5);
            Problem p; if (check_problem(path, img, p, why)) throw std::runtime_error("problem changed during the run: " + why);
            ResultFile res; res.n = p.n; res.mhz = img.mhz;
            LoadTimes lt; eng.load(p, lt); res.load_cycles = lt.cycles; res.load_host_us = lt.total_us;
            std::vector<RunOut> R; R.reserve(p.ids.size());
            const double e0 = epoch_s(); const auto s0 = clk::now();
            for (int64_t id : p.ids) R.push_back(eng.run(uint64_t(id)));
            Loop lp;
            if (loop_s > 0) {
                for (const auto &r : R) lp.add(r);
                lp.passes = 1;
                while (us(s0, clk::now()) < loop_s * 1e6) {
                    for (size_t k = 0; k < p.ids.size(); k++) {
                        const RunOut x = eng.run(uint64_t(p.ids[k]));
                        if (x.flips != R[k].flips || x.H != R[k].H || x.slots != R[k].slots)
                            throw std::runtime_error("loop pass " + std::to_string(lp.passes) + ": the run of ID " + std::to_string(p.ids[k]) + " differs from its first run");
                        lp.add(x);
                    }
                    lp.passes++;
                }
                lp.wall_s = us(s0, clk::now()) / 1e6; lp.t_start = e0; lp.t_end = epoch_s();
            }
            // checks of every run, outside the timed launches
            const Energy en(p); const int S = p.geo.slots(); int fb = 0, rt = 0; long nl = 0;
            double cyc = 0, hus = 0, rus = 0, cyc_all = 0, hus_all = 0;
            for (const auto &r : R) {
                const std::vector<uint32_t> sd = r.fallback ? run_seeds(r.id, p.geo.G) : std::vector<uint32_t>();
                for (int i = p.n; i < S; i++) { const uint32_t seed = r.fallback ? sd[i] : sbw::seed_direct(r.id, i);
                    if (r.slots[i] != ((seed >> 31) ? 1 : -1)) throw std::runtime_error("padding slot " + std::to_string(i) + " changed in the run of ID " + std::to_string(r.id)); }
                const std::vector<int8_t> s(r.slots.begin(), r.slots.begin() + p.n);
                if (en.H(s) != r.H) throw std::runtime_error("H " + std::to_string(r.H) + " of ID " + std::to_string(r.id) + " is not the H of its spins, " + std::to_string(en.H(s)));
                RunResult x; x.id = int64_t(r.id); x.flips = r.flips; x.H = r.H; x.fallback = r.fallback; x.cycles = r.fin.cycles; x.host_us = r.fin.host_us;
                x.spins.resize(p.n); for (int i = 0; i < p.n; i++) x.spins[i] = s[i] > 0;
                res.runs.push_back(x); fb += r.fallback; rt += r.retries; nl += r.launches;
                cyc += double(r.fin.cycles); hus += r.fin.host_us; rus += r.fin.read_us; cyc_all += double(r.cycles_all); hus_all += r.host_us_all;
            }
            const double nr = std::max<double>(1, double(R.size()));
            std::string sum = "{\"problem\":" + jstr(nm) + ",\"uuid\":" + jstr(uuid) + ",\"image\":" + jstr(img.name) + ",\"n\":" + inum(p.n) +
                ",\"K\":" + inum(p.K) + ",\"runs\":" + inum(long(R.size())) + ",\"fallbacks\":" + inum(fb) + ",\"echo_retries\":" + inum(rt) +
                ",\"launches\":" + inum(nl) + ",\"load_cycles\":" + inum((long long)lt.cycles) + ",\"load_host_us\":" + fnum(lt.total_us) +
                ",\"load_host_us_no_verify\":" + fnum(lt.total_us - lt.verify_us) + ",\"load_encode_us\":" + fnum(lt.encode_us) +
                ",\"load_write_us\":" + fnum(lt.write_us) + ",\"load_verify_us\":" + fnum(lt.verify_us) + ",\"load_launch_us\":" + fnum(lt.launch_us) +
                ",\"load_arm_us\":" + fnum(lt.arm_us) + ",\"load_chunks\":" + inum(lt.chunks) + ",\"load_beats\":" + inum(long(lt.beats)) +
                ",\"mean_cycles_final\":" + fnum(cyc / nr) + ",\"mean_host_us_final\":" + fnum(hus / nr) + ",\"mean_read_us_final\":" + fnum(rus / nr) +
                ",\"mean_cycles_all\":" + fnum(cyc_all / nr) + ",\"mean_host_us_all\":" + fnum(hus_all / nr) + ",\"mhz\":" + gnum(img.mhz) +
                ",\"images_json\":" + jstr(ipath) + ",\"images_sha256\":" + jstr(isha);
            if (loop_s > 0)
                sum += ",\"loop\":{\"seconds\":" + fnum(loop_s) + ",\"passes\":" + inum(lp.passes) + ",\"runs\":" + inum(lp.runs) + ",\"launches\":" + inum(lp.launches) +
                       ",\"fallbacks\":" + inum(lp.fallbacks) + ",\"cycles_final_sum\":" + fnum(lp.cycles_final, 0) + ",\"host_us_final_sum\":" + fnum(lp.host_us_final) +
                       ",\"wall_s\":" + fnum(lp.wall_s, 6) + ",\"t_start\":" + fnum(lp.t_start, 6) + ",\"t_end\":" + fnum(lp.t_end, 6) + "}";
            sum += "}";
            const size_t n = R.size();
            const std::string per = "{\"id\":" + jarr(n, [&](size_t i) { return inum((long long)R[i].id); }) +
                ",\"launches\":" + jarr(n, [&](size_t i) { return inum(R[i].launches); }) +
                ",\"retries\":" + jarr(n, [&](size_t i) { return inum(R[i].retries); }) +
                ",\"fallback\":" + jarr(n, [&](size_t i) { return inum(R[i].fallback); }) +
                ",\"cycles_final\":" + jarr(n, [&](size_t i) { return inum((long long)R[i].fin.cycles); }) +
                ",\"host_us_final\":" + jarr(n, [&](size_t i) { return fnum(R[i].fin.host_us); }) +
                ",\"write_us_final\":" + jarr(n, [&](size_t i) { return fnum(R[i].fin.write_us); }) +
                ",\"run_us_final\":" + jarr(n, [&](size_t i) { return fnum(R[i].fin.run_us); }) +
                ",\"read_us_final\":" + jarr(n, [&](size_t i) { return fnum(R[i].fin.read_us); }) +
                ",\"cycles_all\":" + jarr(n, [&](size_t i) { return inum((long long)R[i].cycles_all); }) +
                ",\"host_us_all\":" + jarr(n, [&](size_t i) { return fnum(R[i].host_us_all); }) + "}";
            why = write_text(base + ".host.json", "{\"summary\":" + sum + ",\"per_run\":" + per + "}\n"); if (!why.empty()) throw std::runtime_error(why);
            why = write_result(base + ".res.tmp", res); if (!why.empty()) throw std::runtime_error(why);
            if (rename((base + ".res.tmp").c_str(), (base + ".res").c_str())) throw std::runtime_error("cannot rename " + base + ".res.tmp");
            printf("%s\n", sum.c_str());
            fflush(stdout);
        }
        return 0;
    } catch (const Refused &r) { fprintf(stderr, "REFUSED: %s\n", r.what()); return r.code; }
    catch (const std::exception &e) { fprintf(stderr, "ERROR: %s\n", e.what()); return 1; }
}

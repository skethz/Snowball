// Problem and result files of the two configurations (and of any geometry of the parameterized RTL), and the image table
// images.json: readers, writers and checks for host_app, app_gen and the mock device. common/card.py writes and reads the same
// layouts. Files are little-endian and packed (no padding between fields):
//   problem  "SBAP", u32 version 1, i32 n, G, B, HW, XB, K, mode, mprop, pvar, ED, lat, lat_far, n_runs,
//            i16 w[n n] (row-major, symmetric, zero diagonal), i32 hf[n], i32 fourT[256], qs[256], qc[256], i64 ids[n_runs]
//   result   "SBAR", u32 version 1, i32 n, n_runs, f64 mhz, u64 load_cycles, f64 load_host_us,
//            then per run: i64 id, i64 flips, i32 fallback, i64 H, u64 cycles, f64 host_us, u8 spins[n] (1 = +1, 0 = -1)
//   images.json  {"UUID": {"name": "1536", "G": 96, "B": 1, "HW": 13, "XB": 1, "mhz": 250.0}, ...}; other keys of an entry are
//            ignored.
//   The result's per-run cycles and host_us are those of the run's final launch (host_app.cpp).
// Geometry: G groups of 16 spins (16 G spin slots), B coupling planes per sign (|w| <= 2^B - 1), field width HW bits, XB extra
// threshold bits, with the model's rules (common/engine.py): HW = bit_length((2^B - 1) 16 G - 1) + 2,
// XB = bit_length(2^B - 2) + 1. Engine parameters as the model (model/sbm_lib.cpp SbmParams): K cycles, mode 0 roulette-wheel /
// 1 random scan with mprop proposals in order pvar, ED history window, field latency lat / lat_far, Q.4 tables fourT, qs, qc.
#pragma once
#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <string>
#include <vector>
static_assert(__BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__, "problem and result files are little-endian");
namespace app {
constexpr int GS = 16, NST = 256, G_MAX = 128, B_MAX = 8;   // B_MAX: the 4-bit plane field of op1 holds 2B planes
inline int bit_length(uint64_t v) { int b = 0; while (v) { b++; v >>= 1; } return b; }
inline int hw_rule(int B, int G) { return bit_length(((uint64_t(1) << B) - 1) * uint64_t(GS * G) - 1) + 2; }
inline int xb_rule(int B) { return bit_length((uint64_t(1) << B) - 2) + 1; }

struct Geometry {
    int G = 0, B = 0, HW = 0, XB = 0;
    int slots() const { return GS * G; }                   // spin slots 0 .. 16 G - 1
    int nseeds() const { return 17 * G; }                  // 16 G spin generators, then G group generators
    int fw() const { return 12 + XB; }                     // fourT lane width
    int qw() const { return 12 + XB; }                     // qs / qc lane width
    int spin_beats() const { return (slots() + 511) / 512; }
    int res_beats() const { return spin_beats() + 1; }     // spin beats, then the summary beat
    int seed_beats() const { return (nseeds() + 15) / 16; }
    bool operator==(const Geometry &o) const { return G == o.G && B == o.B && HW == o.HW && XB == o.XB; }
    bool operator!=(const Geometry &o) const { return !(*this == o); }
    std::string str() const { return "G " + std::to_string(G) + ", B " + std::to_string(B) + ", HW " + std::to_string(HW) + ", XB " + std::to_string(XB); }
    std::string check() const {                            // "" if the beat contract can carry this geometry
        if (G < 1 || G > G_MAX) return "G " + std::to_string(G) + " outside 1.." + std::to_string(G_MAX);
        if (B < 1 || B > B_MAX) return "B " + std::to_string(B) + " outside 1.." + std::to_string(B_MAX);
        if (HW != hw_rule(B, G)) return "HW " + std::to_string(HW) + " != bit_length((2^B - 1) 16 G - 1) + 2 = " + std::to_string(hw_rule(B, G));
        if (XB != xb_rule(B)) return "XB " + std::to_string(XB) + " != bit_length(2^B - 2) + 1 = " + std::to_string(xb_rule(B));
        return "";
    }
};

struct Problem {
    Geometry geo;
    int n = 0, K = 0, mode = 0, mprop = 1, pvar = 0, ED = 12, lat = 4, lat_far = 5;
    std::vector<int16_t> w;                  // n n
    std::vector<int32_t> hf;                 // n
    std::vector<int32_t> fourT, qs, qc;      // NST each
    std::vector<int64_t> ids;                // trial IDs, one run each
    int stage_len() const { return std::max(1, K / NST); }
};

// "" if p is a problem the beat contract and the image datapath of its geometry carry exactly; otherwise the first violation
inline std::string validate(const Problem &p) {
    std::string e = p.geo.check(); if (!e.empty()) return e;
    const int n = p.n;
    if (n < 2 || n > p.geo.slots()) return "n " + std::to_string(n) + " outside 2..16 G = " + std::to_string(p.geo.slots());
    if (p.K < 1 || p.K >= (1 << 20)) return "K outside 1..2^20 - 1";
    if (p.mode != 0 && p.mode != 1) return "mode not 0 or 1";
    if (p.mprop < 1 || p.mprop > 8) return "mprop outside 1..8";
    if (p.pvar != 0 && p.pvar != 1) return "pvar not 0 or 1";
    if (p.ED < 3 || p.ED > 66) return "ED outside 3..66";
    if (p.lat < 1 || p.lat_far < 0) return "need lat >= 1 and lat_far >= 0";
    if (p.w.size() != size_t(n) * n || p.hf.size() != size_t(n)) return "w / hf size";
    if (p.fourT.size() != size_t(NST) || p.qs.size() != size_t(NST) || p.qc.size() != size_t(NST)) return "schedule table size";
    const long wmax = (1L << p.geo.B) - 1, rowmax = (1L << (p.geo.HW - 1)) - 1;
    for (int i = 0; i < n; i++) {
        long row = std::labs(long(p.hf[i])) + 1;
        for (int j = 0; j < n; j++) { const int v = p.w[size_t(i) * n + j];
            if (i == j && v) return "nonzero diagonal w[" + std::to_string(i) + "][" + std::to_string(i) + "]";
            if (v != p.w[size_t(j) * n + i]) return "w not symmetric at (" + std::to_string(i) + ", " + std::to_string(j) + ")";
            if (std::abs(v) > wmax) return "|w[" + std::to_string(i) + "][" + std::to_string(j) + "]| > 2^B - 1";
            row += std::abs(v); }
        if (row > rowmax) return "row " + std::to_string(i) + ": sum_j |w_ij| + |hf_i| + 1 = " + std::to_string(row) + " > 2^(HW-1) - 1 = " + std::to_string(rowmax);
    }
    const long fmax = 4095L << p.geo.XB, qlo = -(2048L << p.geo.XB), qhi = (2048L << p.geo.XB) - 1;
    for (int k = 0; k < NST; k++) {
        if (p.fourT[k] < 1 || p.fourT[k] > fmax) return "fourT[" + std::to_string(k) + "] outside 1..4095 * 2^XB";
        if (p.qs[k] < qlo || p.qs[k] > qhi || p.qc[k] < qlo || p.qc[k] > qhi) return "qs/qc[" + std::to_string(k) + "] outside -2048 * 2^XB..2047 * 2^XB"; }
    return "";
}

namespace io {
struct In {
    FILE *f = nullptr; bool ok = true;
    template <class T> T get() { T v{}; if (fread(&v, sizeof v, 1, f) != 1) ok = false; return v; }
    template <class T> void arr(std::vector<T> &v, size_t n) { v.assign(n, T{}); if (n && fread(v.data(), sizeof(T), n, f) != n) ok = false; }
};
struct Out {
    FILE *f = nullptr; bool ok = true;
    template <class T> void put(T v) { if (fwrite(&v, sizeof v, 1, f) != 1) ok = false; }
    template <class T> void arr(const std::vector<T> &v) { if (!v.empty() && fwrite(v.data(), sizeof(T), v.size(), f) != v.size()) ok = false; }
};
inline long long file_size(FILE *f) { if (fseeko(f, 0, SEEK_END)) return -1; long long s = ftello(f); if (fseeko(f, 0, SEEK_SET)) return -1; return s; }
}  // namespace io

constexpr uint32_t FILE_VERSION = 1;
constexpr long long PROBLEM_HEADER = 8 + 13 * 4, RESULT_HEADER = 8 + 2 * 4 + 8 + 8 + 8, RUN_FIXED = 8 + 8 + 4 + 8 + 8 + 8;

// reads a problem file (format, sizes and file length; the values are checked by validate()); "" or the error
inline std::string read_problem(const std::string &path, Problem &p) {
    FILE *f = fopen(path.c_str(), "rb"); if (!f) return "cannot open " + path;
    io::In in{f}; const long long size = io::file_size(f);
    char magic[4] = {}; const bool m = fread(magic, 1, 4, f) == 4 && !memcmp(magic, "SBAP", 4);
    const uint32_t ver = in.get<uint32_t>();
    int32_t h[13]; for (auto &x : h) x = in.get<int32_t>();
    auto bad = [&](const std::string &e) { fclose(f); return path + ": " + e; };
    if (!m || !in.ok) return bad("not a problem file");
    if (ver != FILE_VERSION) return bad("version " + std::to_string(ver));
    const int n = h[0], nr = h[12];
    if (n < 2 || n > GS * G_MAX || nr < 0) return bad("n or n_runs out of range");
    if (size != PROBLEM_HEADER + 2LL * n * n + 4LL * n + 3LL * 4 * NST + 8LL * nr) return bad("file length does not match n and n_runs");
    p = Problem(); p.n = n; p.geo.G = h[1]; p.geo.B = h[2]; p.geo.HW = h[3]; p.geo.XB = h[4]; p.K = h[5]; p.mode = h[6]; p.mprop = h[7]; p.pvar = h[8];
    p.ED = h[9]; p.lat = h[10]; p.lat_far = h[11];
    in.arr(p.w, size_t(n) * size_t(n)); in.arr(p.hf, size_t(n)); in.arr(p.fourT, NST); in.arr(p.qs, NST); in.arr(p.qc, NST); in.arr(p.ids, size_t(nr));
    if (!in.ok) return bad("short read");
    fclose(f); return "";
}
inline std::string write_problem(const std::string &path, const Problem &p) {
    FILE *f = fopen(path.c_str(), "wb"); if (!f) return "cannot write " + path;
    io::Out o{f}; if (fwrite("SBAP", 1, 4, f) != 4) o.ok = false;
    o.put<uint32_t>(FILE_VERSION);
    for (int v : {p.n, p.geo.G, p.geo.B, p.geo.HW, p.geo.XB, p.K, p.mode, p.mprop, p.pvar, p.ED, p.lat, p.lat_far, int(p.ids.size())}) o.put<int32_t>(v);
    o.arr(p.w); o.arr(p.hf); o.arr(p.fourT); o.arr(p.qs); o.arr(p.qc); o.arr(p.ids);
    if (fclose(f) || !o.ok) return "write error " + path;
    return "";
}

struct RunResult { int64_t id = 0, flips = 0, H = 0; int32_t fallback = 0; uint64_t cycles = 0; double host_us = 0; std::vector<uint8_t> spins; };
struct ResultFile { int n = 0; double mhz = 0; uint64_t load_cycles = 0; double load_host_us = 0; std::vector<RunResult> runs; };
inline std::string read_result(const std::string &path, ResultFile &r) {
    FILE *f = fopen(path.c_str(), "rb"); if (!f) return "cannot open " + path;
    io::In in{f}; const long long size = io::file_size(f);
    char magic[4] = {}; const bool m = fread(magic, 1, 4, f) == 4 && !memcmp(magic, "SBAR", 4);
    const uint32_t ver = in.get<uint32_t>(); const int32_t n = in.get<int32_t>(), nr = in.get<int32_t>();
    auto bad = [&](const std::string &e) { fclose(f); return path + ": " + e; };
    if (!m || !in.ok) return bad("not a result file");
    if (ver != FILE_VERSION) return bad("version " + std::to_string(ver));
    if (n < 2 || n > GS * G_MAX || nr < 0 || size != RESULT_HEADER + nr * (RUN_FIXED + n)) return bad("n, n_runs or file length");
    const size_t ns = size_t(n);
    r = ResultFile(); r.n = n; r.mhz = in.get<double>(); r.load_cycles = in.get<uint64_t>(); r.load_host_us = in.get<double>(); r.runs.resize(size_t(nr));
    for (auto &x : r.runs) { x.id = in.get<int64_t>(); x.flips = in.get<int64_t>(); x.fallback = in.get<int32_t>(); x.H = in.get<int64_t>();
        x.cycles = in.get<uint64_t>(); x.host_us = in.get<double>(); in.arr(x.spins, ns); }
    if (!in.ok) return bad("short read");
    fclose(f); return "";
}
inline std::string write_result(const std::string &path, const ResultFile &r) {
    FILE *f = fopen(path.c_str(), "wb"); if (!f) return "cannot write " + path;
    io::Out o{f}; if (fwrite("SBAR", 1, 4, f) != 4) o.ok = false;
    o.put<uint32_t>(FILE_VERSION); o.put<int32_t>(r.n); o.put<int32_t>(int32_t(r.runs.size())); o.put<double>(r.mhz); o.put<uint64_t>(r.load_cycles); o.put<double>(r.load_host_us);
    for (const auto &x : r.runs) { if (x.spins.size() != size_t(r.n)) o.ok = false;
        o.put<int64_t>(x.id); o.put<int64_t>(x.flips); o.put<int32_t>(x.fallback); o.put<int64_t>(x.H); o.put<uint64_t>(x.cycles); o.put<double>(x.host_us); o.arr(x.spins); }
    if (fclose(f) || !o.ok) return "write error " + path;
    return "";
}

// ---- images.json: a JSON object UUID -> {name, G, B, HW, XB, mhz}
struct ImageSpec { std::string uuid, name; Geometry geo; double mhz = 0; };
namespace json {
struct Value { int t = 0; std::string s; double num = 0; std::vector<std::pair<std::string, Value>> obj; };   // t: 0 null/bool/array, 1 string, 2 number, 3 object
struct Parser {
    const std::string &x; size_t i = 0; std::string err;
    void ws() { while (i < x.size() && isspace((unsigned char)x[i])) i++; }
    bool fail(const std::string &m) { if (err.empty()) err = m + " at byte " + std::to_string(i); return false; }
    bool str(std::string &out) {
        if (i >= x.size() || x[i] != '"') return fail("expected a string");
        for (i++; i < x.size() && x[i] != '"'; i++) { if (x[i] == '\\') { if (++i >= x.size()) break; } out += x[i]; }
        if (i >= x.size()) return fail("unterminated string");
        i++; return true;
    }
    bool value(Value &v, int depth) {
        ws(); if (i >= x.size()) return fail("unexpected end"); if (depth > 8) return fail("nested too deep");
        const char c = x[i];
        if (c == '"') { v.t = 1; return str(v.s); }
        if (c == '{') { v.t = 3; i++; ws(); if (i < x.size() && x[i] == '}') { i++; return true; }
            for (;;) { ws(); std::string k; if (!str(k)) return false; ws(); if (i >= x.size() || x[i] != ':') return fail("expected ':'"); i++;
                Value e; if (!value(e, depth + 1)) return false; v.obj.emplace_back(k, e); ws();
                if (i < x.size() && x[i] == ',') { i++; continue; } if (i < x.size() && x[i] == '}') { i++; return true; } return fail("expected ',' or '}'"); } }
        if (c == '[') { v.t = 0; i++; ws(); if (i < x.size() && x[i] == ']') { i++; return true; }
            for (;;) { Value e; if (!value(e, depth + 1)) return false; ws();
                if (i < x.size() && x[i] == ',') { i++; continue; } if (i < x.size() && x[i] == ']') { i++; return true; } return fail("expected ',' or ']'"); } }
        for (const char *kw : {"true", "false", "null"}) if (!x.compare(i, strlen(kw), kw)) { v.t = 0; i += strlen(kw); return true; }
        const char *b = x.c_str() + i; char *e = nullptr; v.num = strtod(b, &e);
        if (e == b) return fail("unexpected character");
        v.t = 2; i += size_t(e - b); return true;
    }
};
}  // namespace json
// text (optional): the bytes that were parsed (host_app records their SHA-256). Keys other than name, G, B, HW, XB,
// mhz are ignored.
inline std::string read_images(const std::string &path, std::map<std::string, ImageSpec> &out, std::string *text_out = nullptr) {
    FILE *f = fopen(path.c_str(), "rb"); if (!f) return "cannot open " + path;
    std::string text; char buf[4096]; size_t k; while ((k = fread(buf, 1, sizeof buf, f)) > 0) text.append(buf, k); fclose(f);
    if (text_out) *text_out = text;
    json::Parser ps{text, 0, ""}; json::Value top;
    if (!ps.value(top, 0)) return path + ": " + ps.err;
    ps.ws(); if (ps.i != text.size()) return path + ": text after the top-level object";
    if (top.t != 3) return path + ": top level is not an object";
    out.clear();
    for (const auto &[uuid, e] : top.obj) {
        if (e.t != 3) return path + ": entry " + uuid + " is not an object";
        ImageSpec s; s.uuid = uuid; bool have[6] = {};
        for (const auto &[key, v] : e.obj) {
            if (key == "name") { if (v.t != 1) return path + ": " + uuid + ".name is not a string"; s.name = v.s; have[0] = true; continue; }
            int *dst = key == "G" ? &s.geo.G : key == "B" ? &s.geo.B : key == "HW" ? &s.geo.HW : key == "XB" ? &s.geo.XB : nullptr;
            if (dst) { if (v.t != 2 || v.num != std::floor(v.num) || std::fabs(v.num) > 1e6) return path + ": " + uuid + "." + key + " is not an integer";
                *dst = int(v.num); have[key == "G" ? 1 : key == "B" ? 2 : key == "HW" ? 3 : 4] = true; continue; }
            if (key == "mhz") { if (v.t != 2 || !(v.num > 0)) return path + ": " + uuid + ".mhz is not a positive number"; s.mhz = v.num; have[5] = true; }
        }
        for (bool h : have) if (!h) return path + ": entry " + uuid + " lacks one of name, G, B, HW, XB, mhz";
        const std::string g = s.geo.check(); if (!g.empty()) return path + ": entry " + uuid + ": " + g;
        if (out.count(uuid)) return path + ": duplicate UUID " + uuid;
        out[uuid] = s;
    }
    return "";
}
}  // namespace app

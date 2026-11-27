// V80 access through AMI (AVED) for the single-engine images.
// Control: BAR0 0x01100000 (HLS s_axilite map + passive timer from prepare_ip.py). HBM: BAR2 window (16 MiB),
// kernel-visible address 0x004000000000 + offset.
#pragma once
#include <ami.h>
#include <ami_device.h>
#include <ami_mem_access.h>
#include <algorithm>
#include <cctype>
#include <chrono>
#include <cstdint>
#include <cstring>
#include <stdexcept>
#include <string>
#include <vector>

// PCIe address of the card as given to ami_tool -d (override with -DV80_BDF=\"bb:dd.f\").
#ifndef V80_BDF
#define V80_BDF "01:00.0"
#endif

#ifndef SCA_TIMER_ID
#error "compile with -include build/sca_timer_offsets_<variant>.h (from prepare_ip.py)"
#endif

namespace v80 {
constexpr uint64_t CONTROL = 0x01100000, HBM = 0x004000000000;
constexpr uint32_t BAR2_SIZE = 0x01000000, TIMER_MAGIC = 0x53434131;  // "SCA1"

inline void check(int status, const char* what) {
    if (status != AMI_STATUS_OK) throw std::runtime_error(std::string(what) + ": " + ami_get_last_error());
}

struct Device {
    ami_device* h = nullptr;
    Device() { check(ami_dev_find(V80_BDF, &h), "Find V80"); }
    ~Device() { if (h) ami_dev_delete(&h); }
    Device(const Device&) = delete;
    Device& operator=(const Device&) = delete;
    std::string uuid() {
        char v[AMI_LOGIC_UUID_SIZE] = {};
        check(ami_dev_read_uuid(h, v), "Read UUID");
        std::string r(v);
        while (!r.empty() && std::isspace((unsigned char)r.back())) r.pop_back();
        return r;
    }
    void access() { check(ami_dev_request_access(h), "request AMI access"); }
    uint32_t rd(uint32_t off) { uint32_t v = 0; check(ami_mem_bar_read(h, 0, CONTROL + off, &v), "Read control"); return v; }
    void wr(uint32_t off, uint32_t v) { check(ami_mem_bar_write(h, 0, CONTROL + off, v), "Write control"); }
    void wr64(uint32_t off, uint64_t v) { wr(off, uint32_t(v)); wr(off + 4, uint32_t(v >> 32)); }
    std::vector<uint64_t> read(uint32_t off, size_t words) {
        if (uint64_t(off) + words * 8 > BAR2_SIZE || off % 8) throw std::runtime_error("HBM read range");
        std::vector<uint32_t> r(words * 2);
        for (size_t w = 0; w < r.size(); w += 4096)
            check(ami_mem_bar_read_range(h, 2, off + uint32_t(w * 4), uint32_t(std::min<size_t>(4096, r.size() - w)), r.data() + w),
                  "Read HBM");
        std::vector<uint64_t> out(words);
        std::memcpy(out.data(), r.data(), words * 8);
        return out;
    }
    void write(uint32_t off, const uint64_t* data, size_t words, bool verify = true) {
        if (uint64_t(off) + words * 8 > BAR2_SIZE || off % 8) throw std::runtime_error("HBM write range");
        std::vector<uint32_t> w(words * 2);
        std::memcpy(w.data(), data, words * 8);
        for (size_t i = 0; i < w.size(); i += 4096)
            check(ami_mem_bar_write_range(h, 2, off + uint32_t(i * 4), uint32_t(std::min<size_t>(4096, w.size() - i)), w.data() + i),
                  "Write HBM");
        if (verify && std::memcmp(read(off, words).data(), data, words * 8)) throw std::runtime_error("HBM staging readback mismatch");
    }
    uint64_t cycles() { return uint64_t(rd(SCA_CYC_LO)) | (uint64_t(rd(SCA_CYC_HI)) << 32); }
    void require_timer_idle() {
        if (rd(SCA_TIMER_ID) != TIMER_MAGIC) throw std::runtime_error("timer identity missing");
        if (!(rd(0) & 4)) throw std::runtime_error("engine busy");
    }
    // ap_ctrl_chain: start, poll ap_done, read the counter, then ap_continue.
    uint64_t run(double timeout_ms) {
        const auto begin = std::chrono::steady_clock::now();
        if (!(rd(0) & 4)) throw std::runtime_error("busy before launch");
        wr(0, 1);
        while (!(rd(0) & 2)) {
            if (std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - begin).count() > timeout_ms)
                throw std::runtime_error("kernel timeout");
        }
        const uint64_t c = cycles();
        if (!c) throw std::runtime_error("zero device cycles");
        wr(0, 0x10);
        return c;
    }
};
}  // namespace v80

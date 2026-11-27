// Test vectors for the on-card seed generator (image e, rtl/tb_seedgen.v): ids.hex (one 64-bit ID per line), gseeds.hex (the NB
// expected 512-bit beats per ID: outputs 16b..16b+15 of the direct splitmix64 stream, padding lanes included) and gfault.hex
// (1 if one of the first N+G outputs is zero). For IDs without a fault the beats are also checked against run_beats(seeds(id)).
// usage: sbw_gen_seeds   (writes the three files into the current directory and prints the number of IDs)
#include "sbw_beats.hpp"
#include "sbw_test_ids.hpp"
#include <cstdio>
using namespace sbw;
int main() {
    const int NB = (N + G + 15) / 16;
    std::vector<uint64_t> ids; std::vector<const char *> why;
    auto add = [&](uint64_t id, const char *w) { ids.push_back(id); why.push_back(w); };
    for (uint64_t i = 940000; i < 941024; i++) add(i, "holdout d");         // image-d holdout, all 1,024
    for (uint64_t i = 900000; i < 900256; i += 17) add(i, "tuning");
    for (uint64_t i = 905000; i < 905016; i++) add(i, "bring-up");
    for (uint64_t i = 960000; i < 960064; i += 9) add(i, "timing");
    add(0, "zero"); add(~0ull, "all ones"); add(0x8000000000000000ull, "msb");
    { uint64_t z = 12345; for (int i = 0; i < 16; i++) add(splitmix(z), "random 64-bit"); }
    for (int k : {0, 1, 15, 16, N - 1, N, N + G - 1}) add(zero_seed_id(k), "zero seed (fault)");
    for (int k = N + G; k < 16 * NB; k++) add(zero_seed_id(k), "zero in padding lane (no fault)");
    FILE *fi = fopen("ids.hex", "w"), *fs = fopen("gseeds.hex", "w"), *ff = fopen("gfault.hex", "w");
    int nf = 0, bad = 0;
    for (size_t t = 0; t < ids.size(); t++) {
        uint64_t id = ids[t]; fprintf(fi, "%016llx\n", (unsigned long long)id);
        bool fault = seed_fault(id); nf += fault; fprintf(ff, "%x\n", fault ? 1 : 0);
        std::vector<Beat> rb; if (!fault) rb = run_beats(seeds(id));
        for (int b = 0; b < NB; b++) {
            Beat x{}; for (int l = 0; l < 16; l++) setbits(x, l * 32, 32, seed_direct(id, 16 * b + l));
            if (!fault) for (int l = 0; l < 16 && 16 * b + l < N + G; l++) if (((x[l / 2] >> (32 * (l % 2))) & 0xFFFFFFFFu) != ((rb[b + 1][l / 2] >> (32 * (l % 2))) & 0xFFFFFFFFu)) bad++;
            for (int w = 7; w >= 0; w--) fprintf(fs, "%016llx", (unsigned long long)x[w]); fputc('\n', fs);
        }
    }
    fclose(fi); fclose(fs); fclose(ff);
    fprintf(stderr, "%zu IDs, %d with a fault, seeds_direct vs seeds() lane mismatches (fault-free IDs): %d\n", ids.size(), nf, bad);
    printf("%zu\n", ids.size()); return bad ? 1 : 0;
}

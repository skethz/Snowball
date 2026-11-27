// Test-only helpers (image e): trial IDs whose directly generated seed k is zero, by inverting the splitmix64 finalizer.
#pragma once
#include "sbw_ref.hpp"
namespace sbw {
inline uint64_t inv64(uint64_t a) { uint64_t x = a; for (int i = 0; i < 6; i++) x *= 2 - a * x; return x; }   // a odd
inline uint64_t unmix64(uint64_t r) {
    r ^= (r >> 31) ^ (r >> 62); r *= inv64(0x94D049BB133111EBull); r ^= (r >> 27) ^ (r >> 54); r *= inv64(0xBF58476D1CE4E5B9ull); r ^= (r >> 30) ^ (r >> 60);
    return r;
}
// an ID with seed_direct(id, k) == 0 (the upper half of mix64 is zero for the chosen z)
inline uint64_t zero_seed_id(int k, uint32_t low = 0x9ABCDEF1u) {
    uint64_t z = unmix64(uint64_t(low ^ uint32_t(k)));
    uint64_t id = (z - uint64_t(k + 1) * SEED_GAMMA - SEED_A) * inv64(SEED_M);
    if (mix64(z) >> 32 || seed_direct(id, k) != 0) { fprintf(stderr, "zero_seed_id failed\n"); exit(9); }
    return id;
}
}

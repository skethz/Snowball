// Host steps of the heuristic (C ABI, loaded by stocks/heuristic.py; one thread). adj: n x n bytes 0/1, symmetric, empty diagonal.
//
// mis_reduce: repeats two passes over the remaining nodes until neither changes anything.
//   Degree:     v in increasing index, if v has at most one remaining neighbor -> v is taken, its neighbor dropped.
//   Domination: u in increasing index, for its remaining neighbors v in increasing index, if every neighbor of v is also one of u (both
//               counted as their own neighbors) -> u is dropped.
//   The largest independent set of the graph is the taken nodes plus the largest one of the rest.
//
// mis_descend: the (1,2)-swap local search of Andrade, Resende and Werneck (2012), without their perturbation.
//   (i)   add free nodes (no neighbor in the set) in increasing index;
//   (ii)  for a set node x in increasing index: among the nodes whose only set neighbor is x, take the first non-adjacent pair, swap it for x;
//   (iii) start again at (i) after a swap, stop when no node x allows one.
//
// mis_repair: the rule of stocks/graph.py repair, same set and same return value.
#include <cstdint>
#include <vector>

typedef std::uint64_t u64;

extern "C" {

int mis_reduce(int n, const std::uint8_t* adj, std::uint8_t* alive, std::uint8_t* forced) {
    const int W = (n + 63) / 64;
    std::vector<u64> A((size_t)n * W, 0), al(W, 0);
    for (int i = 0; i < n; i++) {
        for (int j = 0; j < n; j++)
            if (adj[(size_t)i * n + j]) A[(size_t)i * W + j / 64] |= u64(1) << (j % 64);
        if (alive[i]) al[i / 64] |= u64(1) << (i % 64);
    }
    auto kill = [&](int v) { al[v / 64] &= ~(u64(1) << (v % 64)); alive[v] = 0; };
    int removed = 0;
    for (int before = -1; before != removed;) {
        before = removed;
        for (int v = 0; v < n; v++) {
            if (!alive[v]) continue;
            int deg = 0, nb = -1;
            for (int w = 0; w < W && deg <= 1; w++) {
                u64 x = A[(size_t)v * W + w] & al[w];
                while (x && deg <= 1) {
                    nb = w * 64 + __builtin_ctzll(x);
                    deg++;
                    x &= x - 1;
                }
            }
            if (deg > 1) continue;
            forced[v] = 1;
            kill(v);
            removed++;
            if (deg == 1) { kill(nb); removed++; }
        }
        for (int u = 0; u < n; u++) {
            if (!alive[u]) continue;
            bool dropped = false;
            for (int w = 0; w < W && !dropped; w++) {
                u64 x = A[(size_t)u * W + w] & al[w];
                while (x && !dropped) {
                    int v = w * 64 + __builtin_ctzll(x);
                    x &= x - 1;
                    bool sub = true;
                    for (int k = 0; k < W && sub; k++) {
                        u64 nv = A[(size_t)v * W + k], nu = A[(size_t)u * W + k];
                        if (k == v / 64) nv |= u64(1) << (v % 64);
                        if (k == u / 64) nu |= u64(1) << (u % 64);
                        if ((nv & al[k] & ~nu) != 0) sub = false;
                    }
                    if (sub) { kill(u); removed++; dropped = true; }
                }
            }
        }
    }
    return removed;
}

int mis_descend(int n, const std::uint8_t* adj, std::uint8_t* b) {
    std::vector<int> cnt(n, 0);                               // set neighbors of every node
    auto add = [&](int v) { b[v] = 1; for (int j = 0; j < n; j++) cnt[j] += adj[(size_t)v * n + j]; };
    auto del = [&](int v) { b[v] = 0; for (int j = 0; j < n; j++) cnt[j] -= adj[(size_t)v * n + j]; };
    for (int v = 0; v < n; v++) if (b[v]) for (int j = 0; j < n; j++) cnt[j] += adj[(size_t)v * n + j];
    int swaps = 0;
    std::vector<int> cand;
    for (bool found = true; found;) {
        for (int v = 0; v < n; v++) if (!b[v] && cnt[v] == 0) add(v);
        found = false;
        for (int x = 0; x < n && !found; x++) {
            if (!b[x]) continue;
            cand.clear();
            for (int v = 0; v < n; v++) if (!b[v] && cnt[v] == 1 && adj[(size_t)x * n + v]) cand.push_back(v);
            for (size_t i = 0; i < cand.size() && !found; i++)
                for (size_t j = i + 1; j < cand.size() && !found; j++)
                    if (!adj[(size_t)cand[i] * n + cand[j]]) {
                        del(x); add(cand[i]); add(cand[j]);
                        swaps++;
                        found = true;
                    }
        }
    }
    return swaps;
}

int mis_repair(int n, const std::uint8_t* adj, std::uint8_t* b) {
    std::vector<int> sel;
    for (int v = 0; v < n; v++) if (b[v]) sel.push_back(v);
    const int m = (int)sel.size();
    std::vector<int> cnt(m, 0);                               // set neighbors of sel[i]; -1 once it is dropped
    for (int i = 0; i < m; i++) {
        const std::uint8_t* row = adj + (size_t)sel[i] * n;
        for (int j = 0; j < m; j++) cnt[i] += row[sel[j]];
    }
    int dropped = 0;
    for (;;) {
        int top = -1, most = 0;
        for (int i = 0; i < m; i++) if (cnt[i] > most) { most = cnt[i]; top = i; }
        if (top < 0) break;
        const std::uint8_t* row = adj + (size_t)sel[top] * n;
        b[sel[top]] = 0;
        cnt[top] = -1;
        for (int j = 0; j < m; j++) if (cnt[j] >= 0) cnt[j] -= row[sel[j]];
        dropped++;
    }
    std::vector<std::uint8_t> blocked(n, 0);                  // 1: has a set neighbor
    auto block = [&](int v) { const std::uint8_t* row = adj + (size_t)v * n; for (int j = 0; j < n; j++) blocked[j] |= row[j]; };
    for (int v = 0; v < n; v++) if (b[v]) block(v);
    for (int v = 0; v < n; v++) if (!b[v] && !blocked[v]) { b[v] = 1; block(v); }
    return dropped;
}

}

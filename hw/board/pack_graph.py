#!/usr/bin/env python3
"""Packed coupling matrix of a +-1 instance (data/K2000.bin of the build). The image does not read it: image_manifest.py records
its hash as the 'graph' entry (the engine gets the graph from the .rud edge list at run time, hw/host/*.cpp).
Format: 8-byte magic 'SNOWGPU1', uint32 n (little endian), then n rows of 32 uint64 words (little endian); bit j of row i is 1
iff J_ij = +1, i.e. the cut weight w_ij = -1; diagonal and padding bits are 0.
For WK2000_1.rud the output has SHA256 a3058db6cffdbb632bc46223958cc7f8dce17da22eb2e4bbed6f60f811e6c0e9 (512,012 bytes).
usage: pack_graph.py GRAPH.rud[.gz] OUT.bin"""
import gzip
import struct
import sys

WORDS = 32
src, dst = sys.argv[1], sys.argv[2]
with (gzip.open(src, 'rt') if src.endswith('.gz') else open(src)) as f:
    n, m = map(int, f.readline().split())
    assert 0 < n <= 64 * WORDS
    rows = [[0] * WORDS for _ in range(n)]
    for _ in range(m):
        i, j, w = map(int, f.readline().split())
        assert w in (1, -1) and i != j
        i -= 1; j -= 1
        if w == -1:
            rows[i][j >> 6] |= 1 << (j & 63)
            rows[j][i >> 6] |= 1 << (i & 63)
with open(dst, 'wb') as f:
    f.write(b'SNOWGPU1' + struct.pack('<I', n))
    for r in rows:
        f.write(struct.pack(f'<{WORDS}Q', *r))

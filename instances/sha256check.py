#!/usr/bin/env python3
"""Check instance files against SHA256SUMS (paths relative to this folder).
usage: sha256check.py [PREFIX ...]   checks the listed files whose path starts with one of the prefixes (all if none given);
exit status 1 if a file is missing or differs."""
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def expected():
    out = {}
    for line in open(os.path.join(HERE, 'SHA256SUMS')):
        if line.strip():
            h, p = line.split(None, 1)
            out[p.strip()] = h
    return out


def check(prefixes=()):
    bad = 0
    for p, h in expected().items():
        if prefixes and not any(p.startswith(x) for x in prefixes):
            continue
        f = os.path.join(HERE, p)
        if not os.path.exists(f):
            print(f'MISSING {p}'); bad += 1
        elif sha256(f) != h:
            print(f'DIFFERS {p}'); bad += 1
        else:
            print(f'ok      {p}')
    return bad == 0


if __name__ == '__main__':
    sys.exit(0 if check(tuple(sys.argv[1:])) else 1)

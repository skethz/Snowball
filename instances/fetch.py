#!/usr/bin/env python3
"""Download the public benchmark instances and check their SHA-256 (SHA256SUMS).

  gset/G<k>.txt   Gset graphs of the Stanford collection, https://web.stanford.edu/~yyye/yyye/Gset/G<k>:
                  G6, G61, G18, G64, G11, G62 (Table III) and G7, G12, G19 (choice of the Snowball setting for Table III).
                  The files are stored in a normalized form: one line per row, fields separated by one space, LF line ends,
                  final newline. (The Stanford files differ only in white space: G61 has CRLF line ends.) All readers in this
                  repository split on white space, so the normalized files give the same results.
  WK2000_1.rud    complete graph K_2000 with +-1 weights (Tables IV, V, VIII), from https://github.com/hariby/SA-complete-graph
                  (MIT license), pinned to commit 9a236ea2cfc387aac4ddbef683c8b2be35adcc17; stored byte for byte.

usage: fetch.py [--from DIR] [--dry-run] [gset | WK2000_1 | G<k> ...]   (default: everything)
  --from DIR  copy from a local folder (G<k>, G<k>.txt or WK2000_1.rud) instead of downloading
  --dry-run   print the sources only
Files already present with the right hash are kept."""
import argparse
import os
import shutil
import sys
import urllib.request

from sha256check import HERE, expected, sha256

GSET_URL = 'https://web.stanford.edu/~yyye/yyye/Gset/{}'
WK_URL = 'https://raw.githubusercontent.com/hariby/SA-complete-graph/9a236ea2cfc387aac4ddbef683c8b2be35adcc17/WK2000_1.rud'
GSET = ['G6', 'G61', 'G18', 'G64', 'G11', 'G62', 'G7', 'G12', 'G19']


def normalize(data):
    lines = [b' '.join(l.split()) for l in data.splitlines()]
    return b'\n'.join(l for l in lines if l) + b'\n'


def get(url, local):
    if local is not None:
        with open(local, 'rb') as f:
            return f.read()
    with urllib.request.urlopen(url, timeout=120) as r:
        return r.read()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('names', nargs='*')
    ap.add_argument('--from', dest='src')
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    names = a.names or ['gset', 'WK2000_1']
    todo = []
    for n in names:
        if n == 'gset': todo += [(g, f'gset/{g}.txt', GSET_URL.format(g), True) for g in GSET]
        elif n == 'WK2000_1': todo.append((n, 'WK2000_1.rud', WK_URL, False))
        elif n in GSET: todo.append((n, f'gset/{n}.txt', GSET_URL.format(n), True))
        else: sys.exit(f'unknown instance {n}')
    want = expected(); bad = 0
    for name, rel, url, norm in todo:
        dst = os.path.join(HERE, rel)
        local = None
        if a.src:
            cands = [os.path.join(a.src, x) for x in (name, name + '.txt', name + '.rud')]
            local = next((c for c in cands if os.path.exists(c)), None)
            if local is None:
                print(f'not found in {a.src}: {name}'); bad += 1; continue
        if a.dry_run:
            print(f'{rel:16s} <- {local or url}'); continue
        if os.path.exists(dst) and sha256(dst) == want[rel]:
            print(f'ok      {rel} (present)'); continue
        data = get(url, local)
        if norm:
            data = normalize(data)
        os.makedirs(os.path.dirname(dst) or HERE, exist_ok=True)
        tmp = dst + '.part'
        with open(tmp, 'wb') as f:
            f.write(data)
        if sha256(tmp) != want[rel]:
            print(f'DIFFERS {rel} (kept as {rel}.part)'); bad += 1; continue
        shutil.move(tmp, dst)
        print(f'ok      {rel}')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()

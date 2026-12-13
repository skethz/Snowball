"""What may be in the repository: no private paths or addresses in any tracked file, and nothing from the licensed market data.

FORBIDDEN=FILE adds regular expressions of your own to the first check, one per line, case ignored (names of machines, for example)."""
import os
import re
import subprocess
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
ROOT = APP.parent
PATTERNS = {
    'home or scratch directory': r'/(?:Users|home|scratch)/\w',
    'e-mail address or login': r'\b[\w.+-]+@[A-Za-z][\w-]*(?:\.[a-z]{2,}|:)',
    'IP address': r'(?<![\d.v])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])',
    'key': r'BEGIN (?:RSA |OPENSSH )?PRIVATE KEY',
}

def tracked():
    r = subprocess.run(['git', '-C', str(ROOT), 'ls-files', '-z'], capture_output=True)
    return [ROOT / x.decode() for x in r.stdout.split(b'\0') if x] if r.returncode == 0 else []


class Files(unittest.TestCase):
    def setUp(self):
        self.files = tracked()
        if not self.files:
            self.skipTest('not a git checkout')

    def test_no_private_names(self):
        patterns = dict(PATTERNS)
        if os.environ.get('FORBIDDEN'):
            lines = Path(os.environ['FORBIDDEN']).read_text().splitlines()
            patterns.update({x: x for x in lines if x.strip()})
        found = []
        for f in self.files:
            data = f.read_bytes()
            if b'\0' in data:                                                # a picture or an archive
                continue
            for name, p in patterns.items():
                m = re.search(p, data.decode('utf-8', 'replace'), re.I if p == name else 0)
                if m:
                    found.append(f'{f.relative_to(ROOT)}: {name}: {m[0]}')
        self.assertEqual(found, [])

    def test_no_market_data(self):
        """No graph, no table of returns and nothing measured on the market graphs is tracked."""
        self.assertEqual([str(f) for f in self.files if f.suffix in ('.graph', '.metis') or '.csv' in f.name and APP in f.parents], [])
        self.assertEqual({f.name for f in self.files if f.parent == APP / 'data'}, {'hardware.json', 'genes.json', 'haplotypes.json', 'runs.json'})


if __name__ == '__main__':
    unittest.main()

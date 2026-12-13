"""The host program against a software model of the card, called from Python as for the card; the geometry of the two configurations in
every file that states it. The RTL has its own simulation (hw/sim/run_app_sim.sh)."""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
except ImportError:
    raise unittest.SkipTest('needs numpy')

APP = Path(__file__).resolve().parents[1]
TOP = APP.parent
sys.path[:0] = [str(APP), str(APP / 'hw' / 'host')]
CXX = shutil.which('g++') or shutil.which('c++')
if not (CXX and shutil.which('make')):
    raise unittest.SkipTest('needs make and a C++17 compiler')
subprocess.run(['make', '-s', '-C', str(APP / 'model')], check=True)

import measure  # noqa: E402
from common import card  # noqa: E402
from common.engine import CONFIGS  # noqa: E402
from common.ids import RunIds  # noqa: E402


class Configurations(unittest.TestCase):
    def test_same_geometry_everywhere(self):
        images = json.loads((APP / 'hw' / 'host' / 'images.json').read_text())
        table4 = json.loads((APP / 'data' / 'hardware.json').read_text())['configurations']
        for name, c in CONFIGS.items():
            i, t = images[c.uuid], table4[name]
            self.assertEqual((i['name'], i['G'], i['B'], i['HW'], i['XB'], i['mhz']), (name, c.G, c.B, c.HW, c.XB, c.mhz))
            self.assertEqual((t['groups'], t['bit_planes_per_sign'], t['field_bits'], t['clock_mhz'], t['fixed_cycles'], t['logic_uuid'], t['spins']),
                             (c.G, c.B, c.HW, c.mhz, c.c, c.uuid, 16 * c.G))


class Host(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        cls.host, host, mock = Path(cls.dir.name) / 'host_app', APP / 'hw' / 'host', TOP / 'hw' / 'host' / 'mock'
        subprocess.run([CXX, '-O2', '-std=c++17', '-include', str(mock / 'sca_timer_offsets_sbw.h'), *(f'-I{d}' for d in (
            mock, host, TOP / 'hw' / 'host', APP / 'model', TOP / 'model')), f'-DAPP_IMAGES_JSON="{host / "images.json"}"',
            str(host / 'host_app.cpp'), str(host / 'mock' / 'mock_ami.cpp'), '-o', str(cls.host), '-pthread'], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    def test_runs_equal_the_model(self):
        for config in CONFIGS:
            s = {'K': 512, **measure.SCHEDULE}
            for lam in (0, 3.2):                                                 # with and without the calibration of the inertia
                job = card.Job('p', measure.random_problem(config), {**s, 'lam': lam}, RunIds(1, 1, 77), 4)
                r = card.run([job], config, host=self.host, uuid=f'mock-{config}', compare=True)['p']
                self.assertEqual((len(r.spins), r.n_cal), (4, 16 if lam else 0))
                self.assertGreater(r.host_s, 0)

    def test_wrong_image_is_refused(self):
        job = card.Job('p', measure.random_problem('688'), {'K': 256, **measure.SCHEDULE}, RunIds(1, 1, 78), 1)
        with self.assertRaisesRegex(RuntimeError, 'exit code 3'):
            card.run([job], '688', host=self.host, uuid='mock-1536')

    def test_sha256(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'a.cpp').write_text('#include "sha256.hpp"\n#include <iostream>\n#include <iterator>\nint main() { std::string s((std::istreambuf_iterator<char>'
                                           '(std::cin)), {}); std::cout << app::sha256_hex(s); }\n')
            subprocess.run([CXX, '-std=c++17', f'-I{APP / "hw" / "host"}', f'{d}/a.cpp', '-o', f'{d}/a'], check=True)
            for n in (0, 1, 55, 56, 63, 64, 65, 1000):
                data = np.random.default_rng(n).bytes(n)
                self.assertEqual(subprocess.run([f'{d}/a'], input=data, capture_output=True).stdout.decode(), hashlib.sha256(data).hexdigest())


if __name__ == '__main__':
    unittest.main()

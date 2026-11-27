"""TTS(0.99), Clopper-Pearson intervals and number formatting shared by the table and figure scripts (standard library only).
The interval and restart count are those of experiments/v80/tts_table.py."""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'experiments' / 'v80'))
from tts_table import clopper_pearson, restarts  # noqa: E402,F401


def tts(t_a, k, n):
    """TTS(0.99) and its 95% interval: the Clopper-Pearson interval of P_a carried through the TTS formula."""
    lo, hi = clopper_pearson(k, n)
    return t_a * restarts(k / n), (t_a * restarts(hi), t_a * restarts(lo))


def sig3(x):
    """Three significant digits, thousands separator, no exponent (the format of the paper's tables)."""
    if math.isinf(x):
        return '∞'
    d = max(0, 2 - math.floor(math.log10(abs(x))))
    return f'{x:,.{d}f}'


def interval(lo, hi):
    return f"{sig3(lo)}–{sig3(hi)}"

"""Success probability with a bootstrap interval, and TTS(0.99)."""
import math

import numpy as np


def p_success(values, target, sense: str, nboot: int = 2000, conf: float = 0.95, seed: int = 0):
    """(p, lo, hi): fraction of runs whose value reaches the target (sense 'min': value <= target; 'max': >=) and the
    percentile bootstrap interval over runs (resampling Bernoulli successes is exactly a binomial draw)."""
    if sense not in ("min", "max"):
        raise ValueError(f"sense must be 'min' or 'max', got {sense!r}")
    v = np.asarray(values)
    if v.size == 0:
        raise ValueError("no values")
    ok = v <= target if sense == "min" else v >= target
    R, k = ok.size, int(ok.sum())
    boot = np.random.default_rng(seed).binomial(R, k / R, size=nboot) / R
    a = (1 - conf) / 2
    return k / R, float(np.quantile(boot, a)), float(np.quantile(boot, 1 - a))


def tts99(p: float, t: float) -> float:
    """Time to reach the target with probability 0.99 by repeating runs of duration t: t ln(0.01) / ln(1 - p); t for p >= 0.99,
    infinity for p <= 0."""
    if p <= 0:
        return math.inf
    if p >= 0.99:
        return float(t)
    return float(t * math.log(0.01) / math.log1p(-p))

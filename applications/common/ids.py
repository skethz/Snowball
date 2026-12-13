"""Run IDs of the applications: the 64-bit ID of a run fixes its random numbers, on the card and in the model. Every (app, split, instance)
owns a block of 2^31 consecutive run IDs; the blocks of different triples never overlap, and all IDs lie in [0, 2^63). Layout (int64):
    id = ((2 * app + split) << 55) | (instance << 31) | k,   k in [0, 2^31), instance in [0, 2^24).
app is 1 (genes), 2 (stocks) or 3 (haplotypes); split is 0 (choice of the settings) or 1 (evaluation)."""
import numpy as np

PER_INSTANCE = 1 << 31
MAX_INSTANCE = 1 << 24


class RunIds:
    def __init__(self, app: int, split: int, instance: int):
        for name, v in (("app", app), ("split", split), ("instance", instance)):
            if isinstance(v, (bool, np.bool_)) or not isinstance(v, (int, np.integer)):
                raise ValueError(f"{name} must be an integer, got {v!r}")
        if app not in (1, 2, 3):
            raise ValueError(f"app must be 1, 2 or 3, got {app}")
        if split not in (0, 1):
            raise ValueError(f"split must be 0 (settings) or 1 (evaluation), got {split}")
        if not 0 <= instance < MAX_INSTANCE:
            raise ValueError(f"instance must be in [0, {MAX_INSTANCE}), got {instance}")
        self._base = (((2 * int(app) + int(split)) << 55) | (int(instance) << 31))
        self.used = 0

    def take(self, n: int) -> np.ndarray:
        """The next n run IDs (int64), consecutive. RuntimeError, with `used` unchanged, if the block of 2^31 would overflow."""
        if isinstance(n, (bool, np.bool_)) or not isinstance(n, (int, np.integer)) or n < 0:
            raise ValueError(f"n must be a non-negative integer, got {n!r}")
        n = int(n)
        if self.used + n > PER_INSTANCE:
            raise RuntimeError(f"run-ID block exhausted: {self.used} used + {n} requested > {PER_INSTANCE}")
        ids = self._base + self.used + np.arange(n, dtype=np.int64)
        self.used += n
        return ids

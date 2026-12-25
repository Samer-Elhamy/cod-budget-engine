"""Common random numbers (CRN) — deterministic sub-streams per policy/week/day."""

from __future__ import annotations

import numpy as np


class CRN:
    def __init__(self, seed: int) -> None:
        self._seed = int(seed)
        self._root = np.random.default_rng(self._seed)

    def stream(self, *keys: int | str) -> np.random.Generator:
        h = hash((self._seed, *(str(k) for k in keys))) & 0xFFFFFFFFFFFF
        return np.random.default_rng(h)
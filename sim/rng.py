"""Common random numbers with stable sub-streams across processes."""

from __future__ import annotations

import hashlib

import numpy as np


class CRN:
    def __init__(self, seed: int) -> None:
        self._seed = int(seed)

    def stream(self, *keys: int | str) -> np.random.Generator:
        # Python's built-in hash is salted per process. Using it here made the
        # same seed produce different random streams in separate processes.
        parts = [str(self._seed), *(f"{type(key).__name__}:{key}" for key in keys)]
        payload = "\x1f".join(parts).encode("utf-8")
        digest = hashlib.blake2b(payload, digest_size=8).digest()
        stream_seed = int.from_bytes(digest, byteorder="big", signed=False)
        return np.random.default_rng(stream_seed)

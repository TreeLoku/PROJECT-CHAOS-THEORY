"""Seeded randomness. Every draw is a function of (world seed, purpose, position), never of wall-clock time,
so replaying a tick after a crash gives the same result."""

import hashlib
import random


def rng_for(seed: int, *scope: object) -> random.Random:
    digest = hashlib.sha256("|".join([str(seed), *map(str, scope)]).encode()).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))

"""Draws the 30 fault types that only the benchmark uses (Phase 2 design §7).

The draw was made once, with the seed fixed in the plan beforehand, and is
recorded in catalog.json. Run this from v2/ to see that it gives the same 30:

    PYTHONPATH=src:. python3 -m data_engine.draw_split
"""

import random
from collections.abc import Sequence
from pathlib import Path

from data_engine.catalog import BENCHMARK_TRAPS, CATEGORIES, SEED, CatalogError, FaultType, parse_catalog

_MAX_TRIES = 10_000  # seeds 1 to 20 need 12 at most


def draw(types: Sequence[FaultType], seed: int) -> frozenset[str]:
    """The ids of the benchmark types. It ignores the split each type has now.

    Families stay whole, every category gets its count from CATEGORIES, and
    exactly BENCHMARK_TRAPS are traps. A try that misses any of these is
    thrown away whole. Only rng.random() is used: Python keeps its sequence
    the same between versions.
    """
    rng = random.Random(seed)  # nosec B311 - a repeatable draw, not security
    for _ in range(_MAX_TRIES):
        drawn = _try(types, rng)
        if drawn is not None and sum(t.kind == "trap" for t in drawn) == BENCHMARK_TRAPS:
            return frozenset(t.id for t in drawn)
    raise CatalogError("no draw fits the counts per category and the number of traps")


def _try(types: Sequence[FaultType], rng: random.Random) -> list[FaultType] | None:
    """One draw with the right count in every category, or None."""
    drawn: list[FaultType] = []
    for category, (_, wanted) in CATEGORIES.items():
        families: dict[str, list[FaultType]] = {}
        for t in types:
            if t.category == category:
                families.setdefault(t.family, []).append(t)
        taken: list[FaultType] = []
        for family in sorted(families, key=lambda _: rng.random()):
            if len(taken) + len(families[family]) <= wanted:
                taken += families[family]
        if len(taken) != wanted:
            return None
        drawn += taken
    return drawn


if __name__ == "__main__":
    listed = parse_catalog((Path(__file__).parent / "catalog.json").read_text(encoding="utf-8"))
    chosen = draw(listed, SEED)
    for t in listed:
        if t.id in chosen:
            print(f"{t.category:10} {t.id}{' (trap)' if t.kind == 'trap' else ''}")

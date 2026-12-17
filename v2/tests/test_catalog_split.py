"""catalog.json: the 100 fault types, and which 30 only the benchmark uses (Phase 2 design §5, §7, §8)."""

import json
from collections import Counter
from pathlib import Path

from data_engine.catalog import BENCHMARK_TRAPS, CATEGORIES, SEED, TRAPS, parse_catalog
from data_engine.draw_split import draw

TEXT = (Path(__file__).parents[1] / "data_engine" / "catalog.json").read_text(encoding="utf-8")
TYPES = parse_catalog(TEXT)
BENCHMARK = frozenset(t.id for t in TYPES if t.split == "benchmark")


def counts(benchmark):
    """Per category: (types, benchmark types)."""
    total = Counter(t.category for t in TYPES)
    held_out = Counter(t.category for t in TYPES if t.id in benchmark)
    return {category: (total[category], held_out[category]) for category in CATEGORIES}


def test_counts_match_the_design():
    assert counts(BENCHMARK) == dict(CATEGORIES)
    assert (len(TYPES), len(BENCHMARK)) == (100, 30)


def test_traps_match_the_design():
    traps = [t for t in TYPES if t.kind == "trap"]
    assert len(traps) == TRAPS
    assert len([t for t in traps if t.split == "benchmark"]) == BENCHMARK_TRAPS
    assert len({t.category for t in traps}) >= 6


def test_no_family_is_on_both_sides():
    sides = {}
    for t in TYPES:
        sides.setdefault(t.family, set()).add(t.split)
    assert [family for family, splits in sides.items() if len(splits) > 1] == []


def test_recorded_split_is_the_draw():
    """Nobody moves a type by hand, and nobody draws again with another seed."""
    assert json.loads(TEXT)["seed"] == SEED == 20261217
    assert draw(TYPES, SEED) == BENCHMARK


def test_draw_changes_with_the_seed():
    draws = [draw(TYPES, seed) for seed in range(1, 21)]
    assert len(set(draws)) > 10
    for drawn in draws:
        assert counts(drawn) == dict(CATEGORIES)
        assert len([t for t in TYPES if t.kind == "trap" and t.id in drawn]) == BENCHMARK_TRAPS

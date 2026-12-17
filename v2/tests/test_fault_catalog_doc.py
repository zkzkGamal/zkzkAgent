"""v2/docs/fault-catalog.md: its example is the real fault file, and its numbers are the catalog's."""

import re
from pathlib import Path

from data_engine.catalog import CATEGORIES, cases, parse_catalog, parse_fault

V2 = Path(__file__).parents[1]
DOC = (V2 / "docs" / "fault-catalog.md").read_text(encoding="utf-8")
TYPES = {t.id: t for t in parse_catalog((V2 / "data_engine" / "catalog.json").read_text(encoding="utf-8"))}


def test_doc_example_is_valid():
    [example] = re.findall(r"^```json\n(.*?)^```$", DOC, re.MULTILINE | re.DOTALL)
    fault = parse_fault(example)
    assert cases(TYPES[fault.id], fault)
    assert fault == parse_fault((V2 / "data_engine" / "faults" / f"{fault.id}.json").read_text(encoding="utf-8"))


def test_doc_counts_match():
    rows = re.findall(r"^\| [^|]+ \| `(\w+)` \| (\d+) \| (\d+) \|", DOC, re.MULTILINE)
    assert {category: (int(types), int(benchmark)) for category, types, benchmark in rows} == dict(CATEGORIES)

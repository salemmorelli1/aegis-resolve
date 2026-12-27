"""Use catalog indexes to propose cross-source pairs."""

from collections import defaultdict
from collections.abc import Iterable, Iterator
from itertools import combinations

from aegis_resolve.ontology.models import CatalogRow, Pair


def clean(value: str | None) -> str:
    return "".join(c for c in (value or "").upper() if c.isalnum())


def keys(row: CatalogRow) -> Iterator[tuple[str, str, str]]:
    for channel, value in (
        ("maker", clean(row.maker)),
        ("series", clean(row.series)),
        ("stem", clean(row.part_no)[:7]),
    ):
        if value:
            yield row.family, channel, value
    if row.size_mm and row.pack_qty:
        yield row.family, "unit", f"{row.size_mm}/{row.pack_qty}"


def candidates(rows: Iterable[CatalogRow]) -> tuple[Pair, ...]:
    buckets: dict[tuple[str, str, str], list[str]] = defaultdict(list)
    seen: dict[str, CatalogRow] = {}
    for row in rows:
        if row.row_id in seen:
            raise ValueError("Duplicate catalog row ID")
        seen[row.row_id] = row
        for key in keys(row):
            buckets[key].append(row.row_id)
    pairs: set[Pair] = set()
    for bucket in buckets.values():
        for left, right in combinations(sorted(bucket), 2):
            a, b = seen[left], seen[right]
            if a.source == b.source:
                continue
            if a.size_mm and b.size_mm and a.size_mm != b.size_mm:
                continue
            if a.pack_qty and b.pack_qty and a.pack_qty != b.pack_qty:
                continue
            pairs.add((left, right))
    return tuple(sorted(pairs))

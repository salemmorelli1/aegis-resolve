"""Field-level agreements. A missing value contributes no likelihood ratio."""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

from aegis_resolve.ontology.models import CatalogRow, Pair
from aegis_resolve.resolution.blocking import candidates, clean

FIELDS = ("part_no", "maker", "series", "material")
LEVELS = ("Different", "Compatible", "Exact")
Matrix = npt.NDArray[np.int8]


def part_number(a: str, b: str) -> int:
    if not a or not b:
        return -1
    if a == b and len(a) == 8:
        return 2
    if min(len(a), len(b)) == 7 and a[:7] == b[:7]:
        return 1
    return 0


def text_grade(a: str, b: str) -> int:
    if not a or not b:
        return -1
    if a == b:
        return 2
    if len(a) > len(b):
        a, b = b, a
    if len(b) - len(a) == 1 and any(b[:i] + b[i + 1 :] == a for i in range(len(b))):
        return 1
    return 0


@dataclass(frozen=True)
class Batch:
    rows: dict[str, CatalogRow]
    pairs: tuple[Pair, ...]
    values: Matrix


def prepare(rows: Sequence[CatalogRow]) -> Batch:
    pairs = candidates(rows)
    index = {r.row_id: r for r in rows}
    normalized = {
        r.row_id: (clean(r.part_no), clean(r.maker), clean(r.series), clean(r.material))
        for r in rows
    }
    values = np.empty((len(pairs), len(FIELDS)), dtype=np.int8)
    for i, (left, right) in enumerate(pairs):
        a, b = normalized[left], normalized[right]
        values[i] = (part_number(a[0], b[0]), *(text_grade(a[j], b[j]) for j in (1, 2, 3)))
    values.setflags(write=False)
    return Batch(index, pairs, values)

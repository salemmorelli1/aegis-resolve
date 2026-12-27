"""Five fictitious catalog exports. Only the offline evaluator sees the answer key."""

import random
from dataclasses import dataclass

from aegis_resolve.ontology.models import CatalogRow, Family, Source

MAKERS = (
    "Kindred",
    "Bayline",
    "Vale Works",
    "Emberwell",
    "Morrow",
    "Crestline",
    "Redgate",
    "Albion",
    "Graywave",
    "Arch Mill",
    "Northstar",
    "Wren Works",
)
SERIES = (
    "Orchard",
    "Cliff",
    "Fern",
    "Summit",
    "Ridge",
    "Iris",
    "Aster",
    "Juniper",
    "Canyon",
    "Tide",
    "Arbor",
    "Grove",
    "Brook",
    "Flint",
    "Pine",
    "Atlas",
    "Echo",
    "Cove",
    "River",
    "Vega",
    "Cedar",
    "Delta",
    "Dune",
    "Cypress",
)
MATERIALS = ("Brass", "Steel", "Polymer", "Bronze", "Alloy")
SIZES = (16, 20, 25, 32, 38, 45, 50, 64, 70, 75)
PACKS = (1, 2, 4, 6, 10, 12)


@dataclass(frozen=True)
class Sample:
    rows: tuple[CatalogRow, ...]
    truth: dict[str, int]


def _dirty(value: str, rate: float, rng: random.Random) -> str | None:
    if rng.random() >= rate:
        return value
    op = rng.random()
    if op < 0.45:
        return None
    if op < 0.75:
        return value.upper().replace(" ", "-")
    index = rng.randrange(1, len(value))
    return value[:index] + value[index + 1 :]


def generate(products: int, noise: float, seed: int) -> Sample:
    """One row per source for each distinct variant. Different streams for noise and parts."""
    if not 1 <= products <= 5000 or not 0 <= noise <= 1:
        raise ValueError("Expected 1-5000 products and a noise rate in [0, 1]")
    clean = random.Random(f"parts-{seed}")
    rng = random.Random(f"noise-{seed}")
    tags = random.Random(f"rows-{seed}").sample(range(100000, 1000000), products * len(Source))
    stems = clean.sample(range(10000, 100000), (products + 1) // 2)
    rows: list[CatalogRow] = []
    truth: dict[str, int] = {}
    for group, number in enumerate(stems):
        family = clean.choice(tuple(Family))
        maker = clean.choice(MAKERS)
        series = clean.choice(SERIES)
        sizes = clean.sample(SIZES, 2)
        materials = clean.sample(MATERIALS, 2)
        packs = clean.sample(PACKS, 2)
        # Siblings differ in one spec and the suffix of their catalog number.
        variant = clean.choice(("finish", "pack", "size"))
        stem = f"{maker[:2].upper()}-{number}"
        for side in range(2):
            product = 2 * group + side
            if product >= products:
                break
            material = materials[side if variant == "finish" else 0]
            size = sizes[side if variant == "size" else 0]
            pack = packs[side if variant == "pack" else 0]
            for source in Source:
                row_id = f"R{tags.pop()}"
                part_no: str | None = f"{stem}-{'AB'[side]}"
                if rng.random() < noise:
                    op = rng.random()
                    if op < 0.42:
                        part_no = None
                    elif op < 0.83:
                        part_no = stem
                    elif op < 0.95:
                        part_no = f"{stem}{'AB'[side]}".replace("-", "")
                    else:
                        part_no = f"{stem}-{'BA'[side]}"
                row = CatalogRow(
                    row_id=row_id,
                    source=source,
                    family=family,
                    maker=_dirty(maker, noise, rng),
                    series=_dirty(series, noise, rng),
                    part_no=part_no,
                    material=_dirty(material, noise, rng),
                    size_mm=None if rng.random() < noise * 0.65 else size,
                    pack_qty=None if rng.random() < noise * 0.65 else pack,
                )
                rows.append(row)
                truth[row_id] = product
    rng.shuffle(rows)
    return Sample(tuple(rows), truth)

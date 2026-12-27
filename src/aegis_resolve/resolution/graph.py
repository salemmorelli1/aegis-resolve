"""Constrained single-link clustering. No inference across incompatible components."""

import hashlib
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from itertools import chain

import networkx as nx

from aegis_resolve.ontology.models import CatalogRow, LinkState, Outcome, Pair, Part
from aegis_resolve.resolution.blocking import clean
from aegis_resolve.resolution.comparators import Batch
from aegis_resolve.resolution.fellegi_sunter import Vector

REVIEW = 0.45
AUTO = 0.85


def link_id(pair: Pair) -> str:
    return "-".join(pair)


def _part(ids: set[str], rows: dict[str, CatalogRow]) -> Part:
    members = tuple(sorted(ids))
    pid = "P-" + hashlib.sha256("/".join(members).encode()).hexdigest()[:14]
    codes = Counter(clean(rows[i].part_no) for i in members if rows[i].part_no)
    canonical = max(codes, key=lambda c: (len(c), codes[c], c), default="Unnumbered")
    family = rows[members[0]].family
    return Part(part_id=pid, family=family, display_name=f"{family} · {canonical}", row_ids=members)


@dataclass(frozen=True)
class Resolution:
    parts: dict[str, Part]
    membership: dict[str, str]
    states: dict[Pair, LinkState]
    queue: tuple[Pair, ...]
    edges: tuple[Pair, ...]


def resolve(batch: Batch, probabilities: Vector, labels: Mapping[Pair, Outcome]) -> Resolution:
    scores = dict(zip(batch.pairs, probabilities, strict=True))
    if labels.keys() - scores.keys():
        raise ValueError("Decision outside current candidate set")
    graph: nx.Graph[str] = nx.Graph()
    graph.add_nodes_from(batch.rows)
    members = {i: {i} for i in batch.rows}
    refused = {pair for pair, v in labels.items() if v == Outcome.REJECT}

    def compatible(pair: Pair) -> bool:
        a, b = pair
        left, right = members[a], members[b]
        if any((x, y) in refused or (y, x) in refused for x in left for y in right):
            return False
        group = [batch.rows[i] for i in left | right]
        return (
            len({r.source for r in group}) == len(group)
            and len({r.family for r in group}) == 1
            and len({r.size_mm for r in group if r.size_mm}) <= 1
            and len({r.pack_qty for r in group if r.pack_qty}) <= 1
        )

    fixed = sorted(pair for pair, v in labels.items() if v == Outcome.CONFIRM)
    eligible = sorted(
        (p for p, s in scores.items() if s >= AUTO and p not in labels),
        key=lambda p: (-scores[p], p),
    )
    edges: list[Pair] = []
    for pair in chain(fixed, eligible):
        a, b = pair
        if members[a] is members[b]:
            continue
        if not compatible(pair):
            if pair in labels:
                raise ValueError("Inconsistent confirmed links")
            continue
        combined = members[a] | members[b]
        for row_id in combined:
            members[row_id] = combined
        graph.add_edge(a, b)
        edges.append(pair)

    parts = {}
    membership = {}
    for ids in nx.connected_components(graph):
        part = _part(ids, batch.rows)
        parts[part.part_id] = part
        membership.update(dict.fromkeys(ids, part.part_id))

    states = {}
    pending = []
    for pair, score in scores.items():
        a, b = pair
        if pair in labels:
            state = LinkState.REJECTED if pair in refused else LinkState.CONFIRMED
        elif members[a] is members[b]:
            state = LinkState.AUTO if score >= AUTO else LinkState.RELATED
        elif score < REVIEW:
            state = LinkState.LOW
        elif not compatible(pair):
            state = LinkState.CONFLICT
        else:
            state = LinkState.REVIEW
            pending.append(pair)
        states[pair] = state
    pending.sort(key=lambda p: (abs(scores[p] - 0.5), p))
    return Resolution(parts, membership, states, tuple(pending), tuple(edges))

from itertools import combinations
from math import exp

import numpy as np
import pytest
from pydantic import ValidationError

from aegis_resolve.evaluation.benchmark import benchmark, metrics
from aegis_resolve.ontology.models import CatalogRow, Family, LinkState, Outcome, Source
from aegis_resolve.resolution.blocking import candidates
from aegis_resolve.resolution.comparators import part_number, prepare, text_grade
from aegis_resolve.resolution.fellegi_sunter import fit
from aegis_resolve.resolution.graph import resolve
from aegis_resolve.simulation.catalog import generate


def make(i):
    return CatalogRow(
        row_id=f"R{i}",
        source=list(Source)[i % 5],
        family=Family.GASKET,
        maker="Jane Works",
        series="Cove",
        part_no="JA-55437-A",
        material="Brass",
        size_mm=25,
        pack_qty=4,
    )


def test_synthetic_contract():
    s = generate(60, 0.3, 42)
    assert s == generate(60, 0.3, 42)
    assert len(s.rows) == len(s.truth) == 300
    assert all("truth" not in r.model_dump_json() for r in s.rows)
    assert any(r.part_no is None for r in s.rows)
    assert any(r.part_no and len(r.part_no) == 8 for r in s.rows)
    assert set(s.truth) == {r.row_id for r in s.rows}
    assert s.truth == generate(60, 0, 42).truth


def test_source_is_frozen_and_strict():
    row = make(0)
    with pytest.raises(ValidationError):
        row.size_mm = 1
    for patch in ({"truth": 0}, {"size_mm": -4}, {"pack_qty": True}, {"maker": "  "}):
        with pytest.raises(ValidationError):
            CatalogRow.model_validate(row.model_dump() | patch)


def test_no_silent_buckets_or_duplicate_ids():
    rows = [make(i) for i in range(251)]
    assert len(candidates(rows)) == sum(a.source != b.source for a, b in combinations(rows, 2))
    with pytest.raises(ValueError, match="Duplicate"):
        candidates([rows[0], rows[0]])


def test_blocks_are_stable_and_unique():
    a, b = make(0), make(1)
    assert candidates([a, b]) == candidates([b, a]) == (("R0", "R1"),)
    for patch in ({"source": a.source}, {"family": Family.PLUG}, {"size_mm": 50}, {"pack_qty": 2}):
        assert not candidates([a, b.model_copy(update=patch)])


def test_comparators_distinguish_partial_and_conflicting_suffix():
    assert part_number("", "JA55437A") == -1
    assert part_number("JA55437B", "JA55437A") == 0
    assert part_number("JA55437", "JA55437A") == 1
    assert part_number("JA55437", "JA55437") == 1
    assert part_number("JA55437A", "JA55437A") == 2
    assert text_grade("RIDGE", "RIGE") == 1
    assert text_grade("RIDGE", "RIDGE") == 2


def test_em_is_stable_and_explanation_reconstructs_probability():
    batch = prepare(generate(60, 0.3, 42).rows)
    m = fit(batch)
    assert m.converged and m.iterations > 1
    assert not fit(batch, max_steps=1).converged
    assert np.allclose(m.m.sum(axis=1), 1) and np.allclose(m.u.sum(axis=1), 1)
    assert (m.m > 0).all() and (m.u > 0).all()
    assert m.version == fit(prepare(tuple(reversed(list(batch.rows.values()))))).version
    for row in batch.values[::17]:
        s = m.explain(row)
        assert s.total_log_odds == pytest.approx(
            s.prior_log_odds + sum(t.log_odds for t in s.evidence)
        )
        assert s.probability == pytest.approx(1 / (1 + exp(-s.total_log_odds)))
        assert all(t.log_odds == 0 for t in s.evidence if t.comparison == "Missing")
    missing = np.full((1, 4), -1, dtype=np.int8)
    assert m.predict(missing)[0] == pytest.approx(m.prior)


def test_empty_and_singleton():
    for rows in ([], [make(1)]):
        batch = prepare(rows)
        m = fit(batch)
        assert m.converged
        assert len(resolve(batch, m.predict(batch.values), {}).parts) == len(rows)


def test_rejection_survives_indirect_path_and_confirmation_wins():
    batch = prepare([make(0), make(1), make(2)])
    p = np.array([0.99, 0.94, 0.01])
    labels = {("R0", "R2"): Outcome.REJECT, ("R1", "R2"): Outcome.CONFIRM}
    result = resolve(batch, p, labels)
    assert result.membership["R1"] == result.membership["R2"] != result.membership["R0"]
    assert result.states[("R0", "R1")] == LinkState.CONFLICT
    with pytest.raises(ValueError, match="Inconsistent"):
        resolve(batch, p, labels | {("R0", "R1"): Outcome.CONFIRM})


@pytest.mark.parametrize("field", ["pack_qty", "size_mm"])
def test_missing_bridge_cannot_merge_conflicting_variants(field):
    batch = prepare(
        [make(0), make(1).model_copy(update={field: None}), make(2).model_copy(update={field: 50})]
    )
    assert len(batch.pairs) == 2
    result = resolve(batch, np.array([0.96, 0.98]), {})
    assert result.membership["R0"] != result.membership["R2"]
    assert len(result.parts) == 2


def test_queue_boundaries():
    b = prepare([make(0), make(1)])
    for p, state in (
        (0.449, LinkState.LOW),
        (0.45, LinkState.REVIEW),
        (0.849, LinkState.REVIEW),
        (0.85, LinkState.AUTO),
    ):
        result = resolve(b, np.array([p]), {})
        assert result.states[b.pairs[0]] == state


def test_benchmark_counts_missed_pairs_across_all_rows():
    result = benchmark(80, 0.3, 33, 34, 10)
    assert result["reviewed"] == 10
    for stage in ("before", "after"):
        r = result[stage]
        assert r["true_pairs"] == 800
        assert r["total_pairs"] == 79800
        assert r["threshold_pairs"]["fn"] >= 800 - r["true_candidates"]
        assert r["group_pairs"]["tp"] + r["group_pairs"]["fn"] == 800
        assert 0 <= r["candidate_brier"] <= 1
    assert metrics(5, 6, 10)["recall"] == 0.5
    with pytest.raises(ValueError):
        benchmark(train_seed=123, test_seed=123)

"""Regularized two-class categorical mixture on blocked catalog pairs."""

import hashlib
import math
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

from aegis_resolve.ontology.models import Evidence, Outcome, Pair, Score
from aegis_resolve.resolution.comparators import FIELDS, LEVELS, Batch, Matrix

Vector = npt.NDArray[np.float64]
# Pseudocount proportions ordered by different, compatible, exact.
# Asymmetry anchors the class interpretation in small catalog batches.
MATCH = np.array([[0.025, 0.25, 0.725], [0.01, 0.15, 0.84], [0.01, 0.15, 0.84], [0.01, 0.15, 0.84]])
OTHER = np.array([[0.79, 0.20, 0.01], [0.55, 0.08, 0.37], [0.65, 0.06, 0.29], [0.70, 0.05, 0.25]])
STRENGTH = 24.0
START = 0.25


@dataclass(frozen=True)
class Model:
    prior: float
    m: Vector
    u: Vector
    iterations: int
    converged: bool

    def __post_init__(self) -> None:
        self.m.setflags(write=False)
        self.u.setflags(write=False)

    @property
    def version(self) -> str:
        packed = np.concatenate(([self.prior], self.m.ravel(), self.u.ravel()))
        return "fs1-" + hashlib.sha256(packed.round(12).astype("<f8").tobytes()).hexdigest()[:12]

    @property
    def intercept(self) -> float:
        return math.log(self.prior / (1 - self.prior))

    def contributions(self, values: Matrix) -> Vector:
        weights = np.log(self.m / self.u)
        return np.asarray(
            np.where(values < 0, 0.0, weights[np.arange(len(FIELDS)), values]), dtype=np.float64
        )

    def predict(self, values: Matrix) -> Vector:
        logits = self.intercept + self.contributions(values).sum(axis=1)
        return np.asarray(np.exp(-np.logaddexp(0.0, -logits)), dtype=np.float64)

    def explain(self, row: Matrix) -> Score:
        x = row.reshape(1, -1)
        terms = self.contributions(x)[0]
        evidence = tuple(
            Evidence(
                field=name,
                comparison="Missing" if grade < 0 else LEVELS[grade],
                log_odds=float(delta),
            )
            for name, grade, delta in zip(FIELDS, row, terms, strict=True)
        )
        return Score(
            probability=float(self.predict(x)[0]),
            prior_log_odds=self.intercept,
            evidence=evidence,
            total_log_odds=self.intercept + float(terms.sum()),
            model_version=self.version,
        )


def _estimate(values: Matrix, weights: Vector, anchor: Vector) -> Vector:
    counts = anchor * STRENGTH
    for j, column in enumerate(values.T):
        # Missing observations map to slot zero, excluded from counts.
        counts[j] += np.bincount(column + 1, weights=weights, minlength=4)[1:]
    return np.asarray(counts / counts.sum(axis=1, keepdims=True), dtype=np.float64)


def fit(
    batch: Batch,
    labels: Mapping[Pair, Outcome] | None = None,
    *,
    max_steps: int = 500,
    tolerance: float = 1e-7,
) -> Model:
    """Refit from a fixed start. Every reviewed pair replaces one soft label."""
    if max_steps < 1 or tolerance <= 0:
        raise ValueError("Step limit and tolerance must be positive")
    labels = labels or {}
    fixed = {
        i: float(labels[pair] == Outcome.CONFIRM)
        for i, pair in enumerate(batch.pairs)
        if pair in labels
    }
    if len(fixed) != len(labels):
        raise ValueError("Review outside candidate set")
    # Identical vectors share posterior probabilities. Compress to 4**4 possible outcomes.
    codes = (batch.values.astype(np.int32) + 1) @ (4 ** np.arange(len(FIELDS)))
    unique, first, inverse, counts = np.unique(
        codes, return_index=True, return_inverse=True, return_counts=True
    )
    inverse = inverse.ravel()
    soft = counts.astype(np.float64)
    positives = np.zeros(len(unique))
    for i, label in fixed.items():
        soft[inverse[i]] -= 1
        positives[inverse[i]] += label
    values = batch.values[first]
    model = Model(START, MATCH.copy(), OTHER.copy(), 0, False)
    for step in range(1, max_steps + 1):
        matched = model.predict(values) * soft + positives
        prior = float((matched.sum() + START * STRENGTH) / (len(batch.pairs) + STRENGTH))
        m = _estimate(values, matched, MATCH)
        u = _estimate(values, counts - matched, OTHER)
        delta = max(abs(model.prior - prior), np.max(abs(m - model.m)), np.max(abs(u - model.u)))
        model = Model(prior, m, u, step, bool(delta < tolerance))
        if model.converged:
            break
    return model

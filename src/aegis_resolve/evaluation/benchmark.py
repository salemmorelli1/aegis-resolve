"""Measure pair recovery on a fresh catalog with fixed parameters. No test-set refitting."""

import argparse
import json
from collections import Counter
from itertools import combinations
from math import comb

import numpy as np

from aegis_resolve.ontology.models import Outcome, Pair
from aegis_resolve.resolution.comparators import Batch, prepare
from aegis_resolve.resolution.fellegi_sunter import Model, fit
from aegis_resolve.resolution.graph import AUTO, resolve
from aegis_resolve.simulation.catalog import generate


def metrics(tp: int, proposed: int, truth: int) -> dict[str, float]:
    return {
        "tp": tp,
        "fp": proposed - tp,
        "fn": truth - tp,
        "precision": round(tp / max(1, proposed), 6),
        "recall": round(tp / max(1, truth), 6),
        "f1": round(2 * tp / max(1, proposed + truth), 6),
    }


def evaluate(batch: Batch, truth: dict[str, int], model: Model) -> dict[str, object]:
    total = comb(len(batch.rows), 2)
    positives = sum(comb(n, 2) for n in Counter(truth.values()).values())
    actual = np.array([truth[a] == truth[b] for a, b in batch.pairs], dtype=bool)
    probabilities = model.predict(batch.values)
    predicted = probabilities >= AUTO
    graph = resolve(batch, probabilities, {})
    grouped = [
        truth[a] == truth[b]
        for part in graph.parts.values()
        for a, b in combinations(part.row_ids, 2)
    ]
    return {
        "iterations": model.iterations,
        "converged": model.converged,
        "total_pairs": total,
        "candidates": len(actual),
        "true_pairs": positives,
        "true_candidates": int(actual.sum()),
        "reduction": round(1 - len(actual) / total, 6),
        "blocking_recall": round(float(actual.sum()) / positives, 6),
        "candidate_brier": round(float(np.mean((probabilities - actual) ** 2)), 6)
        if len(actual)
        else None,
        "threshold_pairs": metrics(
            int((predicted & actual).sum()), int(predicted.sum()), positives
        ),
        "group_pairs": metrics(sum(grouped), len(grouped), positives),
        "groups": len(graph.parts),
        "queue": len(graph.queue),
    }


def benchmark(
    products: int = 1000,
    noise: float = 0.30,
    train_seed: int = 2026,
    test_seed: int = 2027,
    reviews: int = 20,
) -> dict[str, object]:
    if train_seed == test_seed or reviews < 0:
        raise ValueError("Provide distinct seeds and a nonnegative review count")
    train = generate(products, noise, train_seed)
    batch = prepare(train.rows)
    before = fit(batch)
    queue = resolve(batch, before.predict(batch.values), {}).queue
    # Select without seeing labels. Apply one batch of simulated reviews on training only.
    labels: dict[Pair, Outcome] = {}
    for a, b in queue[:reviews]:
        labels[(a, b)] = Outcome.CONFIRM if train.truth[a] == train.truth[b] else Outcome.REJECT
    after = fit(batch, labels)
    test = generate(products, noise, test_seed)
    holdout = prepare(test.rows)
    return {
        "products_per_catalog": products,
        "noise": noise,
        "rows_per_catalog": len(test.rows),
        "train_seed": train_seed,
        "test_seed": test_seed,
        "reviews_requested": reviews,
        "reviewed": len(labels),
        "confirmed": sum(v == Outcome.CONFIRM for v in labels.values()),
        "before": evaluate(holdout, test.truth, before),
        "after": evaluate(holdout, test.truth, after),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--products", type=int, default=1000)
    parser.add_argument("--noise", type=float, default=0.30)
    parser.add_argument("--train-seed", type=int, default=2026)
    parser.add_argument("--test-seed", type=int, default=2027)
    parser.add_argument("--reviews", type=int, default=20)
    print(json.dumps(benchmark(**vars(parser.parse_args())), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

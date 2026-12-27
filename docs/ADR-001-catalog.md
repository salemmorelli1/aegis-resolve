# ADR 001 · Separate source records from the catalog

**Decision.** Keep one immutable set of source rows per demo, retain every decision as an event and derive the part groups from those two inputs.

## Why keep three representations?

Two entries can have conflicting part numbers even when the stockroom is describing the same item. Replacing the original numbers with the display value would erase the disagreement a reviewer needs to see.

| Object | Identity and lifetime |
| --- | --- |
| `CatalogRow` | A frozen record from a source. An opaque row ID is unique within a run. The offline truth key is separate. |
| `Link` | An ordered pair of row IDs, its blocking keys, raw model score, effective decision probability and state. |
| `Part` | A component in a constrained graph. Its ID derives from the sorted member IDs and changes with membership. Scope it to its run. |
| `AuditEvent` | The revision reviewed, original score and terms, decision, rationale, reviewer, UTC time, model versions and group counts. |

## Consistency

SQLite stores source snapshots and review events in separate tables. Update and delete triggers protect against accidental mutation. Each run has a fresh ID even when its seed repeats. The active revision equals the number of events committed for that run. A decision records the revision it consumed, so the first event stores zero and produces revision one.

A writer obtains a SQLite write reservation before checking the run ID and revision. Only a pair still in the queue can receive a decision. Two requests using the same revision cannot both commit. The loser gets HTTP 409 and should reload. The API discards cached views on a write and checks other writers' revisions on each read.

The service materializes a fresh model from the full label history and rebuilds the graph. The original evidence for each reviewed pair remains in the event even when later scores change. Replaying rows with a different implementation can change unreviewed scores. Preserve the source version and benchmark when comparing runs.

## Graph policy

1. Create a node for every row, including singletons. Register all rejected pairs as constraints.
2. Join confirmed pairs first. Then attempt automatic pairs in descending score order, breaking ties by row ID.
3. Before joining two components, check the entire proposed group. Require one family, at most one row per source, at most one known size and pack quantity, and no rejected pair. A missing size cannot bridge incompatible known sizes.
4. Use the connected components as catalog groups. Show the edges that joined each group. Keep an unreviewed pair in the queue only if the two groups are still separate and can be combined.

The display number favors the longest normalized code, then the most frequent and finally the lexicographically greatest. The original values remain visible. The greedy procedure is deterministic but can favor an early false match. A reviewer cannot undo an automatic merge from this queue. Start another synthetic run to explore a different outcome.

## Trade-offs

Batch recomputation and a local SQLite file keep startup simple. A write holds the reservation through model fitting, so the API limits demos to 150 products. The evaluation command runs separately. Highly common blocking keys can produce quadratic candidate sets. No large buckets are silently dropped. A larger deployment would require a different indexing and review strategy.

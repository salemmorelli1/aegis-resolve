"""Materialize a deterministic view from the immutable rows and reviewed labels."""

from datetime import UTC, datetime

from aegis_resolve.ontology.models import (
    AuditEvent,
    Decision,
    Edge,
    Link,
    ModelInfo,
    Outcome,
    Pair,
    Reset,
    Revision,
    Scenario,
    Workspace,
)
from aegis_resolve.ontology.repository import Store
from aegis_resolve.resolution.blocking import keys
from aegis_resolve.resolution.comparators import Batch, prepare
from aegis_resolve.resolution.fellegi_sunter import fit
from aegis_resolve.resolution.graph import link_id, resolve
from aegis_resolve.simulation.catalog import generate


class Conflict(Exception):
    """A requested action no longer applies to this revision."""


class View:
    def __init__(self, batch: Batch, labels: dict[Pair, Outcome]):
        self.batch = batch
        self.labels = labels
        self.index = {p: i for i, p in enumerate(batch.pairs)}
        self.ids = {link_id(p): p for p in batch.pairs}
        self.model = fit(batch, labels)
        self.probabilities = self.model.predict(batch.values)
        self.graph = resolve(batch, self.probabilities, labels)

    def effective(self, pair: Pair) -> float:
        if pair in self.labels:
            return float(self.labels[pair] == Outcome.CONFIRM)
        return float(self.probabilities[self.index[pair]])

    def link(self, pair: Pair) -> Link:
        left, right = (set(keys(self.batch.rows[i])) for i in pair)
        return Link(
            link_id=link_id(pair),
            pair=pair,
            status=self.graph.states[pair],
            score=self.model.explain(self.batch.values[self.index[pair]]),
            effective_probability=self.effective(pair),
            blocking_keys=tuple(sorted(k[1] for k in left & right)),
        )

    def workspace(
        self, config: Scenario, rev: Revision, history: tuple[AuditEvent, ...]
    ) -> Workspace:
        model = ModelInfo(
            version=self.model.version,
            iterations=self.model.iterations,
            converged=self.model.converged,
            prior=self.model.prior,
            candidates=len(self.index),
        )
        return Workspace(
            run_id=rev.run_id,
            revision=rev.revision,
            scenario=config,
            model=model,
            queue=tuple(self.link(p) for p in self.graph.queue),
            rows=self.batch.rows,
            parts=tuple(
                sorted(
                    self.graph.parts.values(), key=lambda part: (part.display_name, part.part_id)
                )
            ),
            edges=tuple(
                Edge(pair=p, status=self.graph.states[p], probability=self.effective(p))
                for p in self.graph.edges
            ),
            history=history,
        )


class Workshop:
    def __init__(self, path: str):
        self.store = Store(path)
        self._cached: tuple[View, Workspace] | None = None
        with self.store.transaction(write=True):
            if self.store.current() is None:
                self._seed(Scenario())

    def _seed(self, config: Scenario) -> None:
        rows = generate(config.products, config.noise, config.seed).rows
        self.store.start(config, rows)

    def _read(self) -> tuple[View, Workspace]:
        rev = self.store.current()
        if rev is None:
            raise RuntimeError("No active catalog")
        if self._cached:
            _, ws = self._cached
            if ws.run_id == rev.run_id and ws.revision == rev.revision:
                return self._cached
        config, rows = self.store.load(rev.run_id)
        history = self.store.history(rev.run_id)
        view = View(prepare(rows), {event.pair: event.decision for event in history})
        self._cached = (view, view.workspace(config, rev, history))
        return self._cached

    def read(self) -> tuple[View, Workspace]:
        with self.store.transaction():
            return self._read()

    def _check(self, request: Revision) -> None:
        if self.store.current() != Revision(run_id=request.run_id, revision=request.revision):
            raise Conflict("Catalog changed. Refresh and review the latest evidence.")

    def reset(self, request: Reset) -> Workspace:
        with self.store.transaction(write=True):
            self._check(request)
            self._seed(request.scenario)
            self._cached = None
            return self._read()[1]

    def review(self, key: str, request: Decision) -> AuditEvent:
        with self.store.transaction(write=True):
            self._check(request)
            view, ws = self._read()
            pair = view.ids[key]
            if pair not in view.graph.queue:
                raise Conflict("Only pending pairs can be reviewed.")
            updated = View(view.batch, {**view.labels, pair: request.decision})
            event = AuditEvent(
                **request.model_dump(),
                timestamp=datetime.now(UTC),
                link_id=key,
                pair=pair,
                before=view.link(pair).score,
                next_model=updated.model.version,
                parts_before=len(ws.parts),
                parts_after=len(updated.graph.parts),
            )
            self.store.append(event)
            # Invalidate before COMMIT. A failed transaction cannot leak an uncommitted view.
            self._cached = None
            return event

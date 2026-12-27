"""Immutable catalog records, derived views and write contracts."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
Probability = Annotated[float, Field(ge=0, le=1)]
Pair = tuple[str, str]


class Source(StrEnum):
    STORES = "Stores ledger"
    PURCHASES = "Purchase orders"
    SERVICE = "Service catalog"
    SUPPLIER = "Supplier list"
    STOCKTAKE = "Stock count"


class Family(StrEnum):
    COUPLING = "Hose coupling"
    GASKET = "Pump gasket"
    STRAINER = "Intake strainer"
    SLEEVE = "Nozzle sleeve"
    ELBOW = "Elbow fitting"
    CLAMP = "Hose clamp"
    CAP = "Valve cap"
    PLUG = "Drain plug"
    COLLAR = "Filter collar"
    RING = "Retaining ring"
    SEAL = "Seal kit"
    COVER = "Gauge cover"
    WASHER = "Hose washer"
    ADAPTER = "Thread adapter"
    BUSHING = "Valve bushing"
    BRACKET = "Mounting bracket"


class Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class Scenario(Frozen):
    products: int = Field(default=60, ge=10, le=150, strict=True)
    noise: float = Field(default=0.30, ge=0, le=0.75, strict=True)
    seed: int = Field(default=25, ge=0, lt=2**31, strict=True)


class CatalogRow(Frozen):
    row_id: Text
    source: Source
    family: Family
    maker: Text | None
    series: Text | None
    part_no: Text | None
    material: Text | None
    size_mm: int | None = Field(gt=0, le=1000, strict=True)
    pack_qty: int | None = Field(gt=0, le=1000, strict=True)


class Part(Frozen):
    part_id: str
    family: Family
    display_name: str
    row_ids: tuple[str, ...]


class Outcome(StrEnum):
    CONFIRM = "CONFIRM"
    REJECT = "REJECT"


class Revision(Frozen):
    run_id: Text
    revision: int = Field(ge=0, strict=True)


class Decision(Revision):
    decision: Outcome
    reviewer: Text = "Local reviewer"
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=4, max_length=320)]


class Reset(Revision):
    scenario: Scenario


class Evidence(Frozen):
    field: str
    comparison: str
    log_odds: float


class Score(Frozen):
    probability: Probability
    prior_log_odds: float
    evidence: tuple[Evidence, ...]
    total_log_odds: float
    model_version: str


class AuditEvent(Decision):
    timestamp: datetime
    link_id: str
    pair: Pair
    before: Score
    next_model: str
    parts_before: int
    parts_after: int


class LinkState(StrEnum):
    REVIEW = "Review"
    CONFIRMED = "Confirmed"
    REJECTED = "Rejected"
    AUTO = "Automatic"
    RELATED = "Already linked"
    CONFLICT = "Conflict"
    LOW = "Below threshold"


class Link(Frozen):
    link_id: str
    pair: Pair
    status: LinkState
    score: Score
    effective_probability: Probability
    blocking_keys: tuple[str, ...]


class Edge(Frozen):
    pair: Pair
    status: LinkState
    probability: Probability


class ModelInfo(Frozen):
    version: str
    iterations: int
    converged: bool
    prior: Probability
    candidates: int


class Workspace(Revision):
    scenario: Scenario
    model: ModelInfo
    queue: tuple[Link, ...]
    parts: tuple[Part, ...]
    rows: dict[str, CatalogRow]
    edges: tuple[Edge, ...]
    history: tuple[AuditEvent, ...]

"""Local API and bundled review application."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from aegis_resolve.ontology.models import AuditEvent, Decision, Link, Part, Reset, Workspace
from aegis_resolve.service import Conflict, Workshop

STATIC = Path(__file__).resolve().parents[1] / "static"


def create_app(path: str | None = None) -> FastAPI:
    service: Workshop

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        nonlocal service
        service = Workshop(path or os.getenv("AEGIS_DB", "aegis.sqlite3"))
        try:
            yield
        finally:
            service.store.close()

    api = FastAPI(
        title="Aegis Resolve",
        version="0.1.0",
        lifespan=lifespan,
        description="Synthetic catalog reconciliation. Decisions apply to the current revision only.",
    )

    @api.exception_handler(Conflict)
    async def stale(_: Request, exc: Conflict) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @api.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    api.mount("/assets", StaticFiles(directory=STATIC), name="assets")

    @api.get("/healthz")
    def health() -> dict[str, str]:
        service.read()
        return {"status": "ok"}

    @api.get("/workspace")
    def workspace() -> Workspace:
        """Get an internally consistent snapshot including source records and graph edges."""
        return service.read()[1]

    @api.post("/scenario/seed", status_code=201)
    def seed(payload: Reset) -> Workspace:
        """Start a new training session. Older decisions stay available by run ID."""
        return service.reset(payload)

    @api.get("/entities")
    def parts() -> tuple[Part, ...]:
        return workspace().parts

    @api.get("/entities/{part_id}")
    def part(part_id: str) -> Part:
        try:
            return service.read()[0].graph.parts[part_id]
        except KeyError as exc:
            raise HTTPException(404, "Unknown catalog group") from exc

    @api.get("/triage/queue")
    def queue() -> tuple[Link, ...]:
        return workspace().queue

    @api.get("/triage/{link_id}")
    def details(link_id: str) -> Link:
        view, _ = service.read()
        try:
            return view.link(view.ids[link_id])
        except KeyError as exc:
            raise HTTPException(404, "Unknown candidate") from exc

    @api.post("/triage/{link_id}", status_code=201)
    def review(link_id: str, decision: Decision) -> AuditEvent:
        try:
            return service.review(link_id, decision)
        except KeyError as exc:
            raise HTTPException(404, "Unknown candidate") from exc

    @api.get("/audit")
    def audit(run_id: str | None = None) -> tuple[AuditEvent, ...]:
        if run_id is None:
            return workspace().history
        try:
            with service.store.transaction():
                return service.store.history(run_id)
        except KeyError as exc:
            raise HTTPException(404, "Unknown catalog run") from exc

    return api


app = create_app()


def serve() -> None:
    uvicorn.run(app, host="127.0.0.1", port=8000)

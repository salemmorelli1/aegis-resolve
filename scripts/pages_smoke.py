"""Check Pages at its repository subpath and compare reviews with the Python model."""

import os
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from math import isclose

from browser_smoke import exercise
from build_pages import OUT, PRESETS
from playwright.sync_api import Page, expect, sync_playwright

from aegis_resolve.ontology.models import Outcome, Pair
from aegis_resolve.resolution.comparators import prepare
from aegis_resolve.service import View
from aegis_resolve.simulation.catalog import generate


@contextmanager
def preview() -> Iterator[str]:
    handler = partial(SimpleHTTPRequestHandler, directory=str(OUT.parent))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/{OUT.name}/"
        finally:
            server.shutdown()
            thread.join(timeout=10)


def check_state(page: Page, view: View) -> None:
    state = page.evaluate("window.aegisDemo.request('/workspace')")
    assert state["revision"] == len(view.labels)
    assert state["model"]["iterations"] == view.model.iterations
    assert isclose(state["model"]["prior"], view.model.prior, abs_tol=1e-10)
    assert {p["part_id"]: p for p in state["parts"]} == {
        k: p.model_dump(mode="json") for k, p in view.graph.parts.items()
    }
    assert [tuple(e["pair"]) for e in state["edges"]] == list(view.graph.edges)
    for edge in state["edges"]:
        pair = tuple(edge["pair"])
        assert edge["status"] == view.graph.states[pair]
        assert abs(edge["probability"] - view.effective(pair)) < 1e-10
    assert tuple(tuple(q["pair"]) for q in state["queue"]) == view.graph.queue
    for q, pair in zip(state["queue"], view.graph.queue, strict=True):
        link = view.link(pair)
        assert q["blocking_keys"] == list(link.blocking_keys)
        assert abs(q["score"]["probability"] - link.score.probability) < 1e-10
        for field, term in zip(q["score"]["evidence"], link.score.evidence, strict=True):
            assert (field["field"], field["comparison"]) == (term.field, term.comparison)
            assert abs(field["log_odds"] - term.log_odds) < 1e-10


def compare_presets(url: str) -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.getenv("AEGIS_CHROMIUM"))
        context = browser.new_context()
        page = context.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url)
        expect(page.locator("#count")).to_have_text("26")
        requests: list[str] = []
        page.on("request", lambda request: requests.append(request.url))
        for i, scenario in enumerate(PRESETS):
            page.locator("#new").click()
            page.locator("select[name=preset]").select_option(str(i))
            page.locator("#submit").click()
            expect(page.locator("#dialog")).to_be_hidden()
            rows = generate(scenario.products, scenario.noise, scenario.seed).rows
            batch = prepare(rows)
            labels: dict[Pair, Outcome] = {}
            view = View(batch, labels)
            check_state(page, view)
            for decision in (Outcome.CONFIRM, Outcome.REJECT):
                page.locator(f"[data-act={decision.value}]").click()
                page.locator("textarea").fill("Review test using synthetic data")
                page.locator("#submit").click()
                expect(page.locator("#dialog")).to_be_hidden()
                labels[view.graph.queue[0]] = decision
                view = View(batch, labels)
                check_state(page, view)
            print(
                f"Seed {scenario.seed}: groups, edges, queue and scores match Python after both reviews"
            )
        assert not requests, requests
        other = context.new_page()
        other.goto(url)
        expect(other.locator("#count")).to_have_text("26")
        other.locator("[data-tab=log]").click()
        expect(other.locator(".event")).to_have_count(0)
        page.reload()
        expect(page.locator(".item").first).to_be_visible()
        check_state(page, view)
        assert not errors, errors
        print("No requests during review. Tab isolation and refresh passed.")
        browser.close()


if __name__ == "__main__":
    if len(sys.argv) == 2:
        exercise(sys.argv[1], pages=True)
    else:
        with preview() as url:
            exercise(url, pages=True)
            compare_presets(url)

"""Exercise a disposable, in-memory demo through a real browser."""

import json
import os
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

import uvicorn
from playwright.sync_api import expect, sync_playwright

from aegis_resolve.api.main import create_app


@contextmanager
def server_url() -> Iterator[str]:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(create_app(":memory:"), log_level="warning"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started, "Application did not start"
            yield f"http://127.0.0.1:{sock.getsockname()[1]}/"
        finally:
            server.should_exit = True
            thread.join(timeout=10)


def exercise(url: str, *, pages: bool = False) -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.getenv("AEGIS_CHROMIUM"))
        errors: list[str] = []
        for width in (1440, 390):
            page = browser.new_page(viewport={"width": width, "height": 930})
            page.set_default_timeout(15000 if pages else 6000)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(url)
            expect(page.locator(".item").first).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth") <= width
            page.locator("#query").fill("unknown item")
            expect(page.locator("#detail")).to_contain_text("No matches")
            page.locator("#query").fill("hose clamp")
            expect(page.locator("#detail h2")).to_have_text("Hose clamp")
            page.locator("#query").fill("")
            page.locator("[data-mode=graph]").click()
            page.locator(".graphnode").last.click()
            expect(page.locator("#node-detail")).to_contain_text("Part no.")
            page.locator("[data-mode=compare]").click()
            page.locator("summary").first.click()
            page.locator("[data-act=CONFIRM]").click()
            page.locator("textarea").fill("Example <em>record</em> checked")
            page.locator("#submit").click()
            expect(page.locator("#notice")).to_contain_text("Match confirmed")
            page.locator("[data-next]").click()
            page.locator("[data-act=REJECT]").click()
            page.locator("textarea").fill("Separate variants in the demo")
            page.locator("#submit").click()
            expect(page.locator("#notice")).to_contain_text("Records kept separate")
            page.reload()
            page.wait_for_selector(".item")
            page.locator("[data-tab=catalog]").click()
            page.locator(".graphnode").first.click()
            page.locator("[data-tab=log]").click()
            expect(page.locator(".event")).to_have_count(2)
            expect(page.locator(".event em")).to_have_count(0)
            with page.expect_download() as download:
                page.locator("#export").click()
            entries = json.loads(download.value.path().read_text(encoding="utf-8"))["events"]
            assert [e["decision"] for e in entries] == ["CONFIRM", "REJECT"]
            if pages:
                page.locator("[data-tab=bench]").click()
                expect(page.locator(".results")).to_contain_text("94.57%")
                expect(page.locator(".results")).to_contain_text("0.079173")
                assert page.evaluate("document.documentElement.scrollWidth") <= width
            page.locator("#new").click()
            page.locator("#submit").click()
            expect(page.locator("#notice")).to_contain_text("New catalog ready")
            expect(page.locator("#count")).to_have_text("26")
            assert not errors, errors
            print(f"Browser workflow passed at {width}px")
            page.close()
        browser.close()


if __name__ == "__main__":
    with server_url() as url:
        exercise(url)

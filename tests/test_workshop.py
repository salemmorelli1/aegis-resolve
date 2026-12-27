import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from aegis_resolve.api.main import create_app
from aegis_resolve.service import Workshop


def request(ws, action="CONFIRM"):
    return {
        "run_id": ws["run_id"],
        "revision": ws["revision"],
        "decision": action,
        "reason": "Checked the source rows.",
    }


@pytest.mark.parametrize("action", ["CONFIRM", "REJECT"])
def test_end_to_end_and_replay(tmp_path, action):
    path = str(tmp_path / "test.db")
    with TestClient(create_app(path)) as client:
        assert client.get("/healthz").json() == {"status": "ok"}
        initial = client.get("/workspace").json()
        assert initial["queue"] == client.get("/triage/queue").json()
        item = initial["queue"][0]
        url = "/triage/" + item["link_id"]
        assert client.get(url).json() == item
        assert (
            client.get("/entities/" + initial["parts"][0]["part_id"]).json() == initial["parts"][0]
        )
        response = client.post(url, json=request(initial, action))
        assert response.status_code == 201
        event = response.json()
        assert event["before"] == item["score"]
        assert event["next_model"] != initial["model"]["version"]
        assert client.get(url).json()["effective_probability"] == float(action == "CONFIRM")
        ws = client.get("/workspace").json()
        assert ws["revision"] == 1 and ws["rows"] == initial["rows"]
        assert event["next_model"] == ws["model"]["version"]
        assert ws["history"] == [event]
        grouped = any(set(item["pair"]) <= set(part["row_ids"]) for part in ws["parts"])
        assert grouped == (action == "CONFIRM")
        assert client.post(url, json=request(initial)).status_code == 409
        assert client.post(url, json=request(ws)).status_code == 409
        assert len(client.get("/audit").json()) == 1
    with TestClient(create_app(path)) as client:
        assert client.get("/workspace").json() == ws
        reset = {"run_id": ws["run_id"], "revision": 1, "scenario": {"seed": 44, "products": 20}}
        response = client.post("/scenario/seed", json=reset)
        assert response.status_code == 201
        new = response.json()
        assert new["run_id"] != ws["run_id"] and new["revision"] == 0
        assert not new["history"] and len(new["rows"]) == 100
        assert client.post(url, json=request(initial)).status_code == 409
        assert client.get("/audit", params={"run_id": ws["run_id"]}).json() == [event]


def test_validation_and_missing_resources():
    with TestClient(create_app(":memory:")) as client:
        ws = client.get("/workspace").json()
        url = "/triage/" + ws["queue"][0]["link_id"]
        for change in (
            {"reason": "   "},
            {"reason": "x" * 321},
            {"decision": "SKIP"},
            {"truth": 1},
            {"revision": False},
        ):
            assert client.post(url, json=request(ws) | change).status_code == 422
        for path in ("/triage/unknown", "/entities/unknown", "/audit?run_id=wrong"):
            assert client.get(path).status_code == 404
        assert client.post("/triage/bad", json=request(ws)).status_code == 404
        assert client.get("/workspace").json()["revision"] == 0


def test_two_tabs_cannot_both_commit(tmp_path):
    path = str(tmp_path / "shared.db")
    with TestClient(create_app(path)) as a, TestClient(create_app(path)) as b:
        ws = a.get("/workspace").json()
        assert b.get("/workspace").json() == ws
        url = "/triage/" + ws["queue"][0]["link_id"]
        with ThreadPoolExecutor(2) as pool:
            one = pool.submit(a.post, url, json=request(ws))
            two = pool.submit(b.post, url, json=request(ws, "REJECT"))
            assert sorted((one.result().status_code, two.result().status_code)) == [201, 409]
        assert len(a.get("/audit").json()) == 1
        assert a.get("/workspace").json() == b.get("/workspace").json()


def test_append_only_triggers_and_rollback():
    workshop = Workshop(":memory:")
    try:
        store = workshop.store
        with (
            pytest.raises(sqlite3.IntegrityError, match="append only"),
            store.transaction(write=True),
        ):
            store.db.execute("DELETE FROM runs")
        assert workshop.read()[1].revision == 0
    finally:
        workshop.store.close()


def test_packaged_ui_and_schema():
    with TestClient(create_app(":memory:")) as client:
        assert "Aegis Resolve" in client.get("/").text
        for asset in ("app.js", "style.css", "mark.svg"):
            assert client.get("/assets/" + asset).status_code == 200
        paths = client.get("/openapi.json").json()["paths"]
        assert {"get", "post"} <= paths["/triage/{link_id}"].keys()
        assert "post" in paths["/scenario/seed"]


def test_no_truth_or_authoritative_label_in_api():
    with TestClient(create_app(":memory:")) as client:
        payload = client.get("/workspace").text
        assert "truth" not in payload.lower()
        assert "ground_truth_id" not in client.get("/openapi.json").text


def test_invariant_holds_after_repeated_feedback():
    with TestClient(create_app(":memory:")) as client:
        changes = []
        for step in range(8):
            current = client.get("/workspace").json()
            item = current["queue"][0]
            decision = "REJECT" if step % 2 else "CONFIRM"
            assert (
                client.post(
                    "/triage/" + item["link_id"], json=request(current, decision)
                ).status_code
                == 201
            )
            changes.append((item["pair"], decision))
        current = client.get("/workspace").json()
        group_of = {k: part["part_id"] for part in current["parts"] for k in part["row_ids"]}
        for (a, b), decision in changes:
            assert (group_of[a] == group_of[b]) == (decision == "CONFIRM")
        assert len(current["history"]) == len(changes)

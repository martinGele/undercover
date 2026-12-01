import pytest
from fastapi.testclient import TestClient

from backend.db import db_path, seed
from backend.main import app

client = TestClient(app)

TODOS = [
    {"text": "CLM-1001 Flight home canceled", "status": "done"},
    {"text": "CLM-1003 Laptop damaged", "status": "in_progress"},
    {"text": "CLM-1004 Bag stolen", "status": "to_do"},
    {"text": "CLM-1005 Passport lost", "status": "left_for_handler"},
]


def start(cap=5):
    return client.post("/api/runs", json={"cap": cap}).json()


def fail(claim_id, reason="The model provider timed out."):
    return client.post(f"/api/claims/{claim_id}/failure", json={"reason": reason})


def claim(claim_id):
    return client.get(f"/api/claims/{claim_id}").json()


def test_no_run_yet():
    response = client.get("/api/runs/current")
    assert response.status_code == 200
    assert response.json() is None


def test_start_a_run():
    run = start()
    assert run["cap"] == 5
    assert run["todos"] == []
    assert run["summary"] is None
    assert run["finished_at"] is None
    assert run["started_at"]


def test_current_run_is_the_latest():
    start(5)
    second = start(2)
    assert client.get("/api/runs/current").json()["run_id"] == second["run_id"]


@pytest.mark.parametrize("cap", [0, -1])
def test_cap_must_be_positive(cap):
    assert client.post("/api/runs", json={"cap": cap}).status_code == 422


def test_write_todos():
    run = start()
    response = client.put(f"/api/runs/{run['run_id']}/todos", json={"todos": TODOS})
    assert response.json()["todos"] == TODOS
    assert client.get("/api/runs/current").json()["todos"] == TODOS


def test_write_todos_replaces_the_list():
    run_id = start()["run_id"]
    client.put(f"/api/runs/{run_id}/todos", json={"todos": TODOS})
    client.put(f"/api/runs/{run_id}/todos", json={"todos": TODOS[:1]})
    assert client.get("/api/runs/current").json()["todos"] == TODOS[:1]


def test_unknown_todo_status():
    run_id = start()["run_id"]
    response = client.put(
        f"/api/runs/{run_id}/todos",
        json={"todos": [{"text": "CLM-1001", "status": "skipped"}]},
    )
    assert response.status_code == 422


def test_unknown_run():
    assert client.put("/api/runs/99/todos", json={"todos": []}).status_code == 404
    assert (
        client.post("/api/runs/99/finish", json={"summary": "Done."}).status_code == 404
    )


def test_finish_a_run():
    run_id = start()["run_id"]
    run = client.post(
        f"/api/runs/{run_id}/finish", json={"summary": "Worked five claims."}
    ).json()
    assert run["summary"] == "Worked five claims."
    assert run["finished_at"]


def test_first_failure_puts_the_claim_back_in_the_queue():
    client.post("/api/claims/CLM-1001/start")
    response = fail("CLM-1001")
    assert response.json()["status"] == "waiting"
    assert response.json()["failures"] == 1
    steps = [s["text"] for s in client.get("/api/claims/CLM-1001/steps").json()]
    assert steps == [
        "Failed: The model provider timed out."
        " It is back in the queue to be tried again."
    ]


def test_second_failure_leaves_the_claim_for_a_handler():
    client.post("/api/claims/CLM-1001/start")
    fail("CLM-1001")
    client.post("/api/claims/CLM-1001/start")
    response = fail("CLM-1001", "It finished without recording a decision.")
    assert response.json()["status"] == "needs_handler"
    assert response.json()["failures"] == 2
    assert client.get("/api/claims/CLM-1001/steps").json()[-1]["text"] == (
        "Failed: It finished without recording a decision."
        " It has failed twice and is left for a handler."
    )
    started = client.post("/api/claims/CLM-1001/start")
    assert started.status_code == 409
    assert "left for a handler" in started.json()["detail"]


def decide(claim_id, decision, payout):
    client.post(f"/api/claims/{claim_id}/start")
    client.post(
        f"/api/claims/{claim_id}/decision",
        json={
            "decision": decision,
            "payout": payout,
            "reason": "Covered.",
            "policy_section": "Section 3",
        },
    )


@pytest.mark.parametrize(
    ("setup", "status"),
    [
        (lambda: None, "waiting"),
        (lambda: decide("CLM-1001", "decline", 0), "decided"),
        (lambda: decide("CLM-1001", "approve", 1500), "awaiting_signoff"),
        (lambda: decide("CLM-1001", "approve", 420), "in_progress"),
    ],
)
def test_failure_never_undoes_a_decision(setup, status):
    setup()
    before = claim("CLM-1001")
    assert before["status"] == status
    assert fail("CLM-1001").status_code == 409
    assert claim("CLM-1001") == before


def test_failure_needs_a_reason():
    client.post("/api/claims/CLM-1001/start")
    assert fail("CLM-1001", "").status_code == 422


def test_a_claim_tried_again_is_decided_and_paid_once():
    client.post("/api/claims/CLM-1001/start")
    fail("CLM-1001")
    decide("CLM-1001", "approve", 420)
    assert (
        client.post("/api/claims/CLM-1001/payment", json={"amount": 420}).json()[
            "status"
        ]
        == "decided"
    )
    second_decision = client.post(
        "/api/claims/CLM-1001/decision",
        json={
            "decision": "approve",
            "payout": 420,
            "reason": "Covered.",
            "policy_section": "Section 3",
        },
    )
    assert second_decision.status_code == 409
    second_payment = client.post("/api/claims/CLM-1001/payment", json={"amount": 420})
    assert second_payment.status_code == 409
    assert claim("CLM-1001")["payment"]["amount"] == 420


def test_reset_clears_runs_and_failures():
    start()
    client.post("/api/claims/CLM-1001/start")
    fail("CLM-1001")
    seed(db_path())
    assert client.get("/api/runs/current").json() is None
    assert claim("CLM-1001")["failures"] == 0

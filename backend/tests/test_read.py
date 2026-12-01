from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.db import db_path, seed
from backend.main import app

client = TestClient(app)


def test_list_claims_in_queue_order():
    claims = client.get("/api/claims").json()
    assert len(claims) == 25
    assert claims[0]["claim_id"] == "CLM-1001"
    assert claims[0]["customer_name"] == "Maya Patel"
    assert {c["status"] for c in claims} == {"waiting"}


def test_get_claim():
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["amount_claimed"] == 420.0
    assert claim["customer_name"] == "Maya Patel"
    assert len(claim["items"]) == 3
    assert len(claim["documents"]) == 4
    assert claim["story"].startswith("My flight home from Rome")
    assert claim["decision"] is None
    assert claim["payment"] is None


def test_unknown_claim():
    assert client.get("/api/claims/CLM-9999").status_code == 404
    assert client.get("/api/claims/CLM-9999/policy").status_code == 404


def test_get_policy():
    policy = client.get("/api/claims/CLM-1001/policy").json()
    assert policy["policy_id"] == "POL-2001"
    assert policy["plan"]["name"] == "UnderCover Premium"
    assert policy["plan"]["deductible"] == 50.0
    assert policy["add_ons"] == []


def test_policy_add_ons():
    claims = client.get("/api/claims").json()
    add_ons = [
        client.get(f"/api/claims/{c['claim_id']}/policy").json()["add_ons"]
        for c in claims
    ]
    assert any(add_ons)
    assert all(a["effect"] for found in add_ons for a in found)


def test_history_has_no_personal_details():
    response = client.get("/api/claims/CLM-1001/history")
    history = response.json()
    assert history[0]["claim_id"] == "CLM-0412"
    for field in ["email", "phone", "address", "date_of_birth"]:
        assert field not in response.text


def test_list_sections():
    sections = client.get("/api/documents").json()
    numbers = {
        doc: [s["section"] for s in sections if s["document"] == doc]
        for doc in ["wording", "manual"]
    }
    assert numbers == {"wording": list(range(13)), "manual": list(range(15))}
    assert {
        "document": "manual",
        "section": 9,
        "title": "Repeat claims",
    } in sections


def test_read_section():
    repeat = client.get("/api/documents/manual/sections/9").json()
    assert repeat["title"] == "Repeat claims"
    assert "third claim within any 12 month period" in repeat["text"]
    assert not repeat["text"].startswith("##")
    delay = client.get("/api/documents/wording/sections/3").json()
    assert delay["title"] == "Trip Delay"
    assert "## 4." not in delay["text"]
    intro = client.get("/api/documents/wording/sections/0").json()
    assert intro["title"] == "UnderCover Travel Insurance: Policy Wording"
    assert intro["text"].startswith("Version 2026.1")


@pytest.mark.parametrize(
    "path", ["/api/documents/manual/sections/15", "/api/documents/memo/sections/1"]
)
def test_unknown_section(path):
    assert client.get(path).status_code == 404


def test_whole_wording_is_gone():
    assert client.get("/api/policy-wording").status_code == 404


def test_instructions():
    instructions = client.get("/api/instructions").json()
    assert instructions["queue"].startswith("# Running the queue")
    assert instructions["claim"].startswith("# Working a claim")


def test_handlers():
    handlers = client.get("/api/handlers").json()
    assert [h["handler_id"] for h in handlers] == ["HND-01", "HND-02", "HND-03"]
    assert "email" not in handlers[0]


def test_health():
    assert client.get("/api/health").json() == {"status": "ok"}


def test_operation_ids():
    paths = client.get("/openapi.json").json()["paths"]
    ids = {op["operationId"] for path in paths.values() for op in path.values()}
    assert ids == {
        "health",
        "list_claims",
        "get_claim",
        "get_policy",
        "get_claim_history",
        "list_sections",
        "read_section",
        "get_instructions",
        "list_handlers",
        "start_claim",
        "list_steps",
        "add_step",
        "record_decision",
        "pay_claim",
        "sign_off_claim",
        "record_failure",
        "start_run",
        "get_current_run",
        "write_todos",
        "finish_run",
    }


def test_reset_restores_the_seed():
    path = db_path()
    path.write_text("not a database")
    seed(path)
    assert len(client.get("/api/claims").json()) == 25


@pytest.mark.parametrize("source", sorted(Path("backend").rglob("*.py")))
def test_backend_never_reads_evals(source):
    if "tests" not in source.parts:
        assert "evals" not in source.read_text()


def test_concurrent_requests():
    with ThreadPoolExecutor(8) as pool:
        codes = list(
            pool.map(
                lambda _: client.get("/api/claims/CLM-1001").status_code, range(32)
            )
        )
    assert set(codes) == {200}

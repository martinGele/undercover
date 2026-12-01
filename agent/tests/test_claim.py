import re

import httpx
from fastapi.testclient import TestClient

from agent import api
from agent import claim as claim_agent
from agent.api import instructions
from agent.claim import pay_claim, work_claim
from agent.model import RETRIES
from agent.tests.stubs import (
    StubModel,
    claim,
    client,
    decision,
    script,
    steps,
    tool_call,
)
from backend.main import app

FAILING = [RuntimeError("The provider returned 502.")] * (RETRIES + 1)


def test_work_a_claim_end_to_end():
    replies = script("CLM-1001")
    replies[-1] = "All done."
    line = work_claim("CLM-1001", StubModel(replies=replies))
    assert line == "CLM-1001: decided, approve, $420.00, paid"
    record = claim("CLM-1001")
    assert record["status"] == "decided"
    assert record["payment"]["amount"] == 420.0
    assert steps("CLM-1001") == [
        "Taking the claim from the queue",
        "Reading the claim",
        "Reading the policy and its plan",
        "Reading the customer's earlier claims",
        "Reading the contents of the policy wording and the claims manual",
        "Reading the policy wording, section 3, Trip Delay",
        "Reading the claims manual, section 9, Repeat claims",
        "Recording the decision: approve, payout $420.00, Section 3, Trip Delay."
        " The delay is covered.",
        "Paying $420.00",
        "Finished: All done.",
    ]


def test_every_claim_agent_starts_clean():
    stub = StubModel(
        replies=[
            *script("CLM-1001"),
            *script("CLM-1004", "decline", 0),
            *script("CLM-1005", "refer", 0),
        ]
    )
    for claim_id in ["CLM-1001", "CLM-1004", "CLM-1005"]:
        work_claim(claim_id, stub)
    firsts = [m for m in stub.seen if m[-1].text.startswith("Work claim")]
    assert [m[-1].text for m in firsts] == [
        "Work claim CLM-1001.",
        "Work claim CLM-1004.",
        "Work claim CLM-1005.",
    ]
    assert [len(m) for m in firsts] == [2, 2, 2]
    assert max(len(m) for m in stub.seen) > 2


def test_payment_over_the_limit_is_held():
    line = work_claim("CLM-1003", StubModel(replies=script("CLM-1003", payout=1500)))
    assert line == "CLM-1003: decided, approve, $1,500.00, waiting for sign-off"
    assert claim("CLM-1003")["payment"] is None
    assert any(
        s.startswith("pay_claim was refused: Refused (409)") and "sign-off" in s
        for s in steps("CLM-1003")
    )


def test_a_model_error_is_retried():
    replies = [RuntimeError("The provider returned 502."), *script("CLM-1001")]
    assert work_claim("CLM-1001", StubModel(replies=replies)).endswith("paid")
    assert claim("CLM-1001")["failures"] == 0


def test_a_backend_timeout_in_a_tool_is_retried(monkeypatch):
    timeouts = []

    class Flaky(TestClient):
        def request(self, method, url, *args, **kwargs):
            if str(url).endswith("/policy") and not timeouts:
                timeouts.append(url)
                raise httpx.ReadTimeout("timed out")
            return super().request(method, url, *args, **kwargs)

    monkeypatch.setattr(api, "backend", lambda: Flaky(app))
    line = work_claim("CLM-1001", StubModel(replies=script("CLM-1001")))
    assert line == "CLM-1001: decided, approve, $420.00, paid"
    assert timeouts


def test_a_failed_claim_goes_back_then_is_left_for_a_handler():
    replies = [tool_call("get_claim", claim_id="CLM-1001"), *FAILING]
    line = work_claim("CLM-1001", StubModel(replies=list(replies)))
    assert line == (
        "CLM-1001: back in the queue to be tried again, after a failure:"
        " RuntimeError: The provider returned 502."
    )
    assert claim("CLM-1001")["status"] == "waiting"
    assert claim("CLM-1001")["failures"] == 1

    line = work_claim("CLM-1001", StubModel(replies=list(replies)))
    assert line.startswith("CLM-1001: left for a handler, after a failure:")
    assert claim("CLM-1001")["status"] == "needs_handler"

    untouched = StubModel(replies=[])
    assert work_claim("CLM-1001", untouched) == "CLM-1001: left for a handler"
    assert untouched.seen == []


def test_finishing_without_a_decision_is_a_failure():
    replies = [tool_call("get_claim", claim_id="CLM-1001"), "I approve this claim."]
    line = work_claim("CLM-1001", StubModel(replies=replies))
    assert line.endswith("after a failure: It finished without recording a decision.")
    assert claim("CLM-1001")["failures"] == 1


def test_a_claim_agent_going_in_circles_is_stopped(monkeypatch):
    monkeypatch.setattr(claim_agent, "MODEL_CALL_LIMIT", 3)
    replies = [tool_call("get_claim", claim_id="CLM-1001") for _ in range(10)]
    line = work_claim("CLM-1001", StubModel(replies=replies))
    assert "after a failure: ModelCallLimitExceededError" in line
    assert claim("CLM-1001")["status"] == "waiting"


def test_an_unpaid_approval_is_paid_once_and_not_retried():
    replies = [decision("CLM-1001", "approve", 420.0), *FAILING]
    line = work_claim("CLM-1001", StubModel(replies=replies))
    assert line == "CLM-1001: decided, approve, $420.00, paid"
    record = claim("CLM-1001")
    assert record["payment"]["amount"] == 420.0
    assert record["failures"] == 0
    assert "Paying the approved $420.00, which the agent had not paid" in steps(
        "CLM-1001"
    )


def test_an_approval_over_the_limit_then_a_failure_waits_for_sign_off():
    replies = [decision("CLM-1003", "approve", 1500.0), *FAILING]
    line = work_claim("CLM-1003", StubModel(replies=replies))
    assert line == "CLM-1003: decided, approve, $1,500.00, waiting for sign-off"
    record = claim("CLM-1003")
    assert record["status"] == "awaiting_signoff"
    assert record["payment"] is None
    assert record["failures"] == 0


def test_a_decided_claim_is_not_worked_again():
    client.post("/api/claims/CLM-1004/start")
    client.post(
        "/api/claims/CLM-1004/decision",
        json={
            "decision": "decline",
            "payout": 0,
            "reason": "Excluded.",
            "policy_section": "Section 9",
        },
    )
    stub = StubModel(replies=[])
    assert work_claim("CLM-1004", stub) == "CLM-1004: decided, decline"
    assert stub.seen == []


def test_a_claim_left_in_progress_is_resumed():
    client.post("/api/claims/CLM-1001/start")
    line = work_claim("CLM-1001", StubModel(replies=script("CLM-1001")))
    assert line == "CLM-1001: decided, approve, $420.00, paid"
    assert claim("CLM-1001")["failures"] == 0


def test_a_section_that_does_not_exist_is_refused():
    replies = [
        tool_call("read_section", document="manual", section=99),
        decision("CLM-1001", "refer", 0),
        "Referred.",
    ]
    work_claim("CLM-1001", StubModel(replies=replies))
    assert steps("CLM-1001")[1].startswith("read_section was refused: Refused (404)")


def test_instructions_name_exactly_the_agents_tools():
    named = set(re.findall(r"`([a-z_]+)`", instructions()["claim"]))
    assert named == {t.name for t in claim_agent.TOOLS}


def test_pay_claim_tool_returns_the_refusal():
    assert pay_claim.invoke({"claim_id": "CLM-1001", "amount": 10.0}).startswith(
        "Refused (409)"
    )


def test_a_referral_is_reported_as_decided():
    replies = [decision("CLM-1001", "refer", 0), "Referred."]
    assert (
        work_claim("CLM-1001", StubModel(replies=replies)) == "CLM-1001: decided, refer"
    )

import re
import time

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from agent import queue as queue_agent
from agent.api import instructions
from agent.model import RETRIES
from agent.queue import MAX_REMINDERS, Run, queue_tools, run_queue
from agent.tests.stubs import StubModel, claim, client, script, tool_call

FAILING = [RuntimeError("The provider returned 502.")] * (RETRIES + 1)


def claim_models(**attempts):
    """A claim model for each attempt at each claim: CLM_1001=[script, ...]."""
    stubs = {
        claim_id.replace("_", "-"): [StubModel(replies=list(r)) for r in replies]
        for claim_id, replies in attempts.items()
    }
    # A claim with no script gets a stub with no replies, which fails if used.
    return lambda claim_id: (stubs.get(claim_id) or [StubModel(replies=[])]).pop(0)


def todos(*items):
    return tool_call(
        "write_todos", todos=[{"text": text, "status": s} for text, s in items]
    )


def work(claim_id):
    return tool_call("work_claim", claim_id=claim_id)


def tool_results(stub):
    return [m.text for m in stub.seen[-1] if isinstance(m, ToolMessage)]


def current_run():
    return client.get("/api/runs/current").json()


def test_a_run_plans_works_and_ticks_off_its_claims():
    queue = StubModel(
        replies=[
            tool_call("list_waiting_claims"),
            todos(("CLM-1001", "in_progress"), ("CLM-1004", "to_do")),
            work("CLM-1001"),
            todos(("CLM-1001", "done"), ("CLM-1004", "in_progress")),
            work("CLM-1004"),
            todos(("CLM-1001", "done"), ("CLM-1004", "done")),
            "Worked two claims: CLM-1001 paid $420.00, CLM-1004 declined.",
        ]
    )
    summary = run_queue(
        2,
        queue,
        claim_models(
            CLM_1001=[script("CLM-1001")], CLM_1004=[script("CLM-1004", "decline", 0)]
        ),
    )
    assert summary == "Worked two claims: CLM-1001 paid $420.00, CLM-1004 declined."
    run = current_run()
    assert run["cap"] == 2
    assert run["todos"] == [
        {"text": "CLM-1001", "status": "done"},
        {"text": "CLM-1004", "status": "done"},
    ]
    assert run["summary"] == summary
    assert run["finished_at"]
    assert "CLM-1001: decided, approve, $420.00, paid" in tool_results(queue)
    assert "CLM-1004: decided, decline" in tool_results(queue)
    waiting = queue.seen[1][-1].text
    assert '"claim_id": "CLM-1001"' in waiting
    assert "story" not in waiting


def test_the_cap_leaves_the_rest_waiting():
    queue = StubModel(
        replies=[work("CLM-1001"), work("CLM-1004"), work("CLM-1005"), "Done."]
    )
    run_queue(
        2,
        queue,
        claim_models(
            CLM_1001=[script("CLM-1001")], CLM_1004=[script("CLM-1004", "decline", 0)]
        ),
    )
    assert tool_results(queue)[-1] == (
        "Refused: this run is capped at 2 claims and has taken on 2."
        " Leave CLM-1005 waiting."
    )
    statuses = [c["status"] for c in client.get("/api/claims").json()]
    assert statuses.count("decided") == 2
    assert statuses.count("waiting") == 23


def test_a_failed_claim_does_not_stop_the_run_and_is_tried_again():
    queue = StubModel(
        replies=[work("CLM-1001"), work("CLM-1004"), work("CLM-1001"), "Done."]
    )
    run_queue(
        2,
        queue,
        claim_models(
            CLM_1001=[FAILING, script("CLM-1001")],
            CLM_1004=[script("CLM-1004", "decline", 0)],
        ),
    )
    first, second, third = [
        m.text for m in queue.seen[-1] if isinstance(m, ToolMessage)
    ]
    assert first.startswith("CLM-1001: back in the queue to be tried again")
    assert second == "CLM-1004: decided, decline"
    assert third == "CLM-1001: decided, approve, $420.00, paid"
    assert claim("CLM-1001")["failures"] == 1
    assert claim("CLM-1001")["payment"]["amount"] == 420.0


def test_a_claim_that_fails_twice_is_left_for_a_handler_and_the_run_goes_on():
    queue = StubModel(
        replies=[
            work("CLM-1001"),
            work("CLM-1001"),
            todos(("CLM-1001", "left_for_handler"), ("CLM-1004", "in_progress")),
            work("CLM-1004"),
            "Done.",
        ]
    )
    run_queue(
        2,
        queue,
        claim_models(
            CLM_1001=[FAILING, FAILING], CLM_1004=[script("CLM-1004", "decline", 0)]
        ),
    )
    assert claim("CLM-1001")["status"] == "needs_handler"
    assert claim("CLM-1004")["status"] == "decided"
    assert current_run()["todos"][0] == {
        "text": "CLM-1001",
        "status": "left_for_handler",
    }


def test_missed_claims_send_the_agent_back():
    queue = StubModel(
        replies=[work("CLM-1001"), "Done.", work("CLM-1002"), "Done, really."]
    )
    run_queue(
        2,
        queue,
        claim_models(
            CLM_1001=[script("CLM-1001")], CLM_1002=[script("CLM-1002", "decline", 0)]
        ),
    )
    reminders = [
        m.text
        for m in queue.seen[-1]
        if isinstance(m, HumanMessage) and m.text.startswith("Before you finish")
    ]
    assert reminders == [
        "Before you finish: CLM-1002 still waiting and within this run's cap."
        " Work them with work_claim, then finish."
    ]
    assert claim("CLM-1002")["status"] == "decided"
    assert current_run()["summary"] == "Done, really."


def test_missed_claims_include_one_back_in_the_queue():
    run = Run(1, 2)
    run.worked = ["CLM-1003", "CLM-1001"]
    assert run.missed() == ["CLM-1001", "CLM-1003"]
    run.worked = ["CLM-1003"]
    assert run.missed() == ["CLM-1003", "CLM-1001"]
    client.post("/api/claims/CLM-1003/start")
    assert run.missed() == ["CLM-1001"]


def test_the_check_gives_up_after_three_reminders():
    queue = StubModel(replies=[work("CLM-1001"), *["Done."] * (MAX_REMINDERS + 1)])
    run_queue(2, queue, claim_models(CLM_1001=[script("CLM-1001")]))
    reminders = [
        m
        for m in queue.seen[-1]
        if isinstance(m, HumanMessage) and m.text.startswith("Before you finish")
    ]
    assert len(reminders) == MAX_REMINDERS
    assert current_run()["summary"] == "Done."
    assert claim("CLM-1002")["status"] == "waiting"


def test_the_run_counts_each_new_claim_once_against_its_cap():
    run = Run(1, 1)
    assert run.take_on(claim("CLM-1001")) is None
    assert run.take_on(claim("CLM-1001")) is None
    assert run.worked == ["CLM-1001"]
    assert run.take_on(claim("CLM-1004")) == (
        "Refused: this run is capped at 1 claims and has taken on 1."
        " Leave CLM-1004 waiting."
    )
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
    assert run.take_on(claim("CLM-1004")) is None
    assert run.worked == ["CLM-1001"]


def test_only_a_claim_still_to_work_counts_against_the_cap():
    client.post("/api/claims/CLM-1001/start")
    client.post("/api/claims/CLM-1003/start")
    client.post(
        "/api/claims/CLM-1003/decision",
        json={
            "decision": "approve",
            "payout": 1500,
            "reason": "Covered.",
            "policy_section": "Section 7",
        },
    )
    for _ in range(2):
        client.post("/api/claims/CLM-1004/start")
        client.post("/api/claims/CLM-1004/failure", json={"reason": "502."})
    assert [claim(c)["status"] for c in ["CLM-1001", "CLM-1003", "CLM-1004"]] == [
        "in_progress",
        "awaiting_signoff",
        "needs_handler",
    ]
    run = Run(1, 1)
    assert run.take_on(claim("CLM-1003")) is None
    assert run.take_on(claim("CLM-1004")) is None
    assert run.worked == []
    assert run.take_on(claim("CLM-1001")) is None
    assert run.worked == ["CLM-1001"]
    assert run.take_on(claim("CLM-1005")) == (
        "Refused: this run is capped at 1 claims and has taken on 1."
        " Leave CLM-1005 waiting."
    )


class SlowList(list[str]):
    def append(self, item):
        time.sleep(0.1)
        super().append(item)


class SlowRun(Run):
    """A run slow to take a claim on, so two calls at once would both pass the cap
    check but for the run's lock."""

    def __init__(self, run_id, cap):
        super().__init__(run_id, cap)
        self.worked = SlowList()


def test_two_claims_asked_for_at_once_keep_to_the_cap(monkeypatch):
    monkeypatch.setattr(queue_agent, "Run", SlowRun)
    both = AIMessage(
        content="",
        tool_calls=[*work("CLM-1001").tool_calls, *work("CLM-1004").tool_calls],
    )
    queue = StubModel(replies=[both, "Done."])
    run_queue(
        1,
        queue,
        claim_models(
            CLM_1001=[script("CLM-1001")], CLM_1004=[script("CLM-1004", "decline", 0)]
        ),
    )
    refused = [r for r in tool_results(queue) if r.startswith("Refused")]
    assert len(refused) == 1
    assert refused[0].startswith(
        "Refused: this run is capped at 1 claims and has taken on 1."
    )
    statuses = [c["status"] for c in client.get("/api/claims").json()]
    assert statuses.count("decided") == 1
    assert statuses.count("waiting") == 24


def test_a_queue_agent_that_keeps_failing_still_finishes_the_run():
    queue = StubModel(replies=[work("CLM-1001"), *FAILING])
    summary = run_queue(2, queue, claim_models(CLM_1001=[script("CLM-1001")]))
    assert summary.startswith("The run stopped early: RuntimeError")
    assert current_run()["summary"] == summary
    statuses = {c["status"] for c in client.get("/api/claims").json()}
    assert "in_progress" not in statuses


def test_an_unknown_claim_is_refused_and_the_run_goes_on():
    queue = StubModel(replies=[work("CLM-9999"), work("CLM-1001"), "Done."])
    run_queue(1, queue, claim_models(CLM_1001=[script("CLM-1001")]))
    assert tool_results(queue)[0].startswith("Refused (404)")
    assert claim("CLM-1001")["status"] == "decided"


def test_a_decided_claim_does_not_count_against_the_cap():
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
    queue = StubModel(replies=[work("CLM-1004"), work("CLM-1001"), "Done."])
    run_queue(1, queue, claim_models(CLM_1001=[script("CLM-1001")]))
    assert tool_results(queue) == [
        "CLM-1004: decided, decline",
        "CLM-1001: decided, approve, $420.00, paid",
    ]


def test_queue_instructions_name_exactly_the_agents_tools():
    named = set(re.findall(r"`([a-z_]+)`", instructions()["queue"]))
    tools = queue_tools(Run(1, 1), lambda _: StubModel(replies=[]))
    assert named == {t.name for t in tools}

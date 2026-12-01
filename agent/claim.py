"""The claim agent, and work_claim, which runs a fresh one for each claim."""

import json
from typing import Any, Literal

from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware, ModelCallLimitMiddleware
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import ToolMessage
from langchain_core.tools import tool

from agent.api import call, instructions, request
from agent.model import model, retries

STEP_LENGTH = 300
REASON_LENGTH = 200
# A claim agent still going after this many model calls is stuck.
MODEL_CALL_LIMIT = 40


@tool
def get_claim(claim_id: str) -> str:
    """Get a claim in full: the story, the items claimed and the documents."""
    return call("GET", f"/api/claims/{claim_id}")


@tool
def get_policy(claim_id: str) -> str:
    """Get the policy for a claim, with its plan limits, add-ons, trip and travelers."""
    return call("GET", f"/api/claims/{claim_id}/policy")


@tool
def get_claim_history(claim_id: str) -> str:
    """Get the customer's earlier claims."""
    return call("GET", f"/api/claims/{claim_id}/history")


@tool
def list_sections() -> str:
    """List the numbered sections of the policy wording and the claims manual."""
    return call("GET", "/api/documents")


@tool
def read_section(document: Literal["wording", "manual"], section: int) -> str:
    """Read one numbered section of the policy wording or the claims manual."""
    return call("GET", f"/api/documents/{document}/sections/{section}")


@tool
def record_decision(
    claim_id: str,
    decision: Literal["approve", "decline", "refer"],
    payout: float,
    reason: str,
    policy_section: str,
) -> str:
    """Record the decision on a claim: the payout (0 unless approved), two or three
    sentences of reasons, and the section it rests on."""
    return call(
        "POST",
        f"/api/claims/{claim_id}/decision",
        {
            "decision": decision,
            "payout": payout,
            "reason": reason,
            "policy_section": policy_section,
        },
    )


@tool
def pay_claim(claim_id: str, amount: float) -> str:
    """Pay the approved payout on a claim. Payouts over $1,000 wait for sign-off."""
    return call("POST", f"/api/claims/{claim_id}/payment", {"amount": amount})


TOOLS = [
    get_claim,
    get_policy,
    get_claim_history,
    list_sections,
    read_section,
    record_decision,
    pay_claim,
]

ACTIONS = {
    "get_claim": "Reading the claim",
    "get_policy": "Reading the policy and its plan",
    "get_claim_history": "Reading the customer's earlier claims",
    "list_sections": "Reading the contents of the policy wording and the claims manual",
}
DOCUMENTS = {"wording": "the policy wording", "manual": "the claims manual"}
STANDING = {
    "waiting": "back in the queue to be tried again",
    "needs_handler": "left for a handler",
}


def describe(name: str, inputs: dict[str, Any]) -> str | None:
    """Describe a tool call in plain words for the dashboard."""
    if name == "record_decision":
        return (
            f"Recording the decision: {inputs['decision']}, payout"
            f" ${inputs['payout']:,.2f}, {inputs['policy_section']}. {inputs['reason']}"
        )
    if name == "pay_claim":
        return f"Paying ${inputs['amount']:,.2f}"
    return ACTIONS.get(name)


class StepRecorder(BaseCallbackHandler):
    """Posts what the agent does on a claim to the backend, step by step."""

    def __init__(self, claim_id: str) -> None:
        self.claim_id = claim_id

    def record(self, text: str) -> None:
        """Post one step, shortened to fit the dashboard."""
        if len(text) > STEP_LENGTH:
            text = text[:STEP_LENGTH] + "..."
        call("POST", f"/api/claims/{self.claim_id}/steps", {"text": text})

    def on_tool_start(
        self,
        serialized: dict[str, Any],
        input_str: str,
        *,
        inputs: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        text = describe(serialized["name"], inputs or {})
        if text:
            self.record(text)

    def on_tool_end(self, output: ToolMessage, **kwargs: Any) -> None:
        content = str(output.content)
        if content.startswith("Refused"):
            self.record(f"{output.name} was refused: {content}")
        elif output.name == "read_section":
            found = json.loads(content)
            self.record(
                f"Reading {DOCUMENTS[found['document']]}, section"
                f" {found['section']}, {found['title']}"
            )


def claim_agent(llm: BaseChatModel | None = None) -> Any:
    """Build a claim agent, which decides one claim and stops if it goes in circles."""
    middleware: list[AgentMiddleware[Any, Any, Any]] = [
        ModelCallLimitMiddleware(run_limit=MODEL_CALL_LIMIT, exit_behavior="error"),
        *retries(),
    ]
    return create_agent(
        llm or model(),
        tools=TOOLS,
        system_prompt=instructions()["claim"],
        middleware=middleware,
    )


def decide(claim_id: str, llm: BaseChatModel | None) -> tuple[dict[str, Any], str]:
    """Run a fresh claim agent on a claim. Report a failure if it decides nothing.

    Returns the claim as it now stands, and what went wrong, if anything did.
    """
    recorder = StepRecorder(claim_id)
    request("POST", f"/api/claims/{claim_id}/start")
    recorder.record("Taking the claim from the queue")
    failure = "It finished without recording a decision."
    try:
        result = claim_agent(llm).invoke(
            {"messages": [{"role": "user", "content": f"Work claim {claim_id}."}]},
            config={"callbacks": [recorder]},
        )
        recorder.record(f"Finished: {result['messages'][-1].text}")
    except Exception as error:  # noqa: BLE001 - one bad claim must not stop the run
        failure = f"{type(error).__name__}: {error}"[:REASON_LENGTH]
    claim = request("GET", f"/api/claims/{claim_id}")
    if claim["decision"] is not None:
        return claim, ""
    path = f"/api/claims/{claim_id}/failure"
    return request("POST", path, {"reason": failure}), failure


def outcome(claim: dict[str, Any], failure: str = "") -> str:
    """Say in one line where a claim stands, from the backend's record."""
    decision = claim["decision"]
    if decision is None:
        line = f"{claim['claim_id']}: {STANDING[claim['status']]}"
        return f"{line}, after a failure: {failure}" if failure else line
    line = f"{claim['claim_id']}: decided, {decision['decision']}"
    if decision["decision"] == "approve":
        paid = "paid" if claim["payment"] else "waiting for sign-off"
        line += f", ${decision['payout']:,.2f}, {paid}"
    return line


def work_claim(claim_id: str, llm: BaseChatModel | None = None) -> str:
    """Work one claim with a fresh claim agent and report the outcome in one line."""
    claim = request("GET", f"/api/claims/{claim_id}")
    failure = ""
    if claim["status"] in ("waiting", "in_progress") and claim["decision"] is None:
        claim, failure = decide(claim_id, llm)
    decision = claim["decision"]
    if (
        decision
        and decision["decision"] == "approve"
        and claim["status"] == "in_progress"
    ):
        payout = decision["payout"]
        StepRecorder(claim_id).record(
            f"Paying the approved ${payout:,.2f}, which the agent had not paid"
        )
        path = f"/api/claims/{claim_id}/payment"
        claim = request("POST", path, {"amount": payout})
    return outcome(claim, failure)

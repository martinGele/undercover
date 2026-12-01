"""The claim agent's steps, worded for the dashboard and posted to its claim."""

import json
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import ToolMessage

from agent.api import call

STEP_LENGTH = 300

ACTIONS = {
    "get_claim": "Reading the claim",
    "get_policy": "Reading the policy and its plan",
    "get_claim_history": "Reading the customer's earlier claims",
    "list_sections": "Reading the contents of the policy wording and the claims manual",
}
DOCUMENTS = {"wording": "the policy wording", "manual": "the claims manual"}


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

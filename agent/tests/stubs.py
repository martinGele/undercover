"""A stub model and scripts, so agent tests never call a real model."""

from itertools import count
from typing import Any

from fastapi.testclient import TestClient
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from backend.main import app

client = TestClient(app)
ids = count()


class StubModel(BaseChatModel):
    """Gives scripted replies in place of a real model. An exception is raised."""

    replies: list[Any]
    seen: list[list[BaseMessage]] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "stub"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append(messages)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, str):
            reply = AIMessage(content=reply)
        return ChatResult(generations=[ChatGeneration(message=reply)])


def tool_call(name, **args):
    return AIMessage(
        content="", tool_calls=[{"name": name, "args": args, "id": f"call-{next(ids)}"}]
    )


def decision(claim_id, kind="approve", payout=420.0):
    return tool_call(
        "record_decision",
        claim_id=claim_id,
        decision=kind,
        payout=payout,
        reason="The delay is covered.",
        policy_section="Section 3, Trip Delay",
    )


def script(claim_id, kind="approve", payout=420.0):
    """The replies of a claim agent that works a claim through to the end."""
    replies = [
        tool_call("get_claim", claim_id=claim_id),
        tool_call("get_policy", claim_id=claim_id),
        tool_call("get_claim_history", claim_id=claim_id),
        tool_call("list_sections"),
        tool_call("read_section", document="wording", section=3),
        tool_call("read_section", document="manual", section=9),
        decision(claim_id, kind, payout),
    ]
    if kind == "approve":
        replies.append(tool_call("pay_claim", claim_id=claim_id, amount=payout))
    return [*replies, f"{claim_id}: {kind}, ${payout:,.2f}"]


def steps(claim_id):
    return [s["text"] for s in client.get(f"/api/claims/{claim_id}/steps").json()]


def claim(claim_id):
    return client.get(f"/api/claims/{claim_id}").json()

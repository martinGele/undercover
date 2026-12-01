"""The queue agent, which plans a run over the queue and hands each claim off."""

import json
import threading
from collections.abc import Callable
from typing import Any, Literal

from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware, AgentState, hook_config
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.tools import BaseTool, tool
from langgraph.runtime import Runtime
from pydantic import BaseModel

from agent.api import call, instructions, request
from agent.claim import work_claim, workable
from agent.model import model, retries

# How often the missed-claims check sends the agent back before letting it finish.
MAX_REMINDERS = 3
SUMMARY_LENGTH = 2000

ClaimModel = Callable[[str], BaseChatModel | None]


class Todo(BaseModel):
    text: str
    status: Literal["to_do", "in_progress", "done", "left_for_handler"]


def waiting_claims() -> list[dict[str, Any]]:
    """The claims waiting in the queue, in queue order."""
    return [c for c in request("GET", "/api/claims") if c["status"] == "waiting"]


class Run:
    """One run over the queue: its cap and the claims it has taken on."""

    def __init__(self, run_id: int, cap: int) -> None:
        self.run_id = run_id
        self.cap = cap
        self.worked: list[str] = []
        self.lock = threading.Lock()

    def missed(self) -> list[str]:
        """The waiting claims this run should still work: its own, then new ones."""
        waiting = [c["claim_id"] for c in waiting_claims()]
        again = [c for c in waiting if c in self.worked]
        new = [c for c in waiting if c not in self.worked]
        return again + new[: self.cap - len(self.worked)]

    def take_on(self, claim: dict[str, Any]) -> str | None:
        """Count a new claim against the cap.

        Returns the refusal once the cap is reached.
        """
        claim_id = claim["claim_id"]
        if not workable(claim) or claim_id in self.worked:
            return None
        if len(self.worked) >= self.cap:
            return (
                f"Refused: this run is capped at {self.cap} claims and has"
                f" taken on {len(self.worked)}. Leave {claim_id} waiting."
            )
        self.worked.append(claim_id)
        return None


def queue_tools(run: Run, claim_model: ClaimModel) -> list[BaseTool]:
    """The queue agent's tools, bound to its run."""

    @tool
    def list_waiting_claims() -> str:
        """List the claims waiting in the queue, in queue order."""
        fields = ["claim_id", "claim_type", "summary", "submitted_on", "amount_claimed"]
        return json.dumps([{f: c[f] for f in fields} for c in waiting_claims()])

    @tool
    def write_todos(todos: list[Todo]) -> str:
        """Replace the run's to-do list. Send every item each time, with its status."""
        body = {"todos": [t.model_dump() for t in todos]}
        reply = call("PUT", f"/api/runs/{run.run_id}/todos", body)
        return reply if reply.startswith("Refused") else f"Saved {len(todos)} items."

    @tool("work_claim")
    def work_claim_tool(claim_id: str) -> str:
        """Hand one claim to a fresh claim agent. Returns the outcome in one line."""
        with run.lock:
            found = call("GET", f"/api/claims/{claim_id}")
            if found.startswith("Refused"):
                return found
            refusal = run.take_on(json.loads(found))
            if refusal:
                return refusal
            return work_claim(claim_id, claim_model(claim_id))

    return [list_waiting_claims, write_todos, work_claim_tool]


class MissedClaimsCheck(AgentMiddleware):
    """Sends the queue agent back if it tries to finish with claims still to work."""

    def __init__(self, run: Run) -> None:
        super().__init__()
        self.run = run
        self.reminders = 0

    @hook_config(can_jump_to=["model"])
    def after_model(
        self, state: AgentState, runtime: Runtime[Any]
    ) -> dict[str, Any] | None:
        last = state["messages"][-1]
        if isinstance(last, AIMessage) and last.tool_calls:
            return None
        if self.reminders >= MAX_REMINDERS:
            return None
        missed = self.run.missed()
        if not missed:
            return None
        self.reminders += 1
        reminder = (
            f"Before you finish: {', '.join(missed)} still waiting and within this"
            " run's cap. Work them with work_claim, then finish."
        )
        return {"messages": [HumanMessage(reminder)], "jump_to": "model"}


def run_queue(
    cap: int,
    queue_model: BaseChatModel | None = None,
    claim_model: ClaimModel = lambda _: None,
) -> str:
    """Run the queue agent over the queue, capped at cap claims. Returns its summary."""
    created = request("POST", "/api/runs", {"cap": cap})
    run = Run(created["run_id"], cap)
    middleware: list[AgentMiddleware[Any, Any, Any]] = [
        MissedClaimsCheck(run),
        *retries(),
    ]
    agent = create_agent(
        queue_model or model(),
        tools=queue_tools(run, claim_model),
        system_prompt=instructions()["queue"],
        middleware=middleware,
    )
    task = f"Work the queue. This run is capped at {cap} claims."
    try:
        result = agent.invoke({"messages": [{"role": "user", "content": task}]})
        summary = result["messages"][-1].text or "The run finished with no summary."
    except Exception as error:  # noqa: BLE001 - the run must be finished either way
        summary = f"The run stopped early: {type(error).__name__}: {error}"
    summary = summary[:SUMMARY_LENGTH]
    request("POST", f"/api/runs/{run.run_id}/finish", {"summary": summary})
    return summary

"""Run the UnderCover Agent from the command line."""

from langchain_core.language_models import BaseChatModel

from agent.api import request
from agent.claim import work_claim


def waiting_claims() -> list[str]:
    """List the ids of the waiting claims, in queue order."""
    claims = request("GET", "/api/claims")
    return [c["claim_id"] for c in claims if c["status"] == "waiting"]


def main(args: list[str], llm: BaseChatModel | None = None) -> None:
    """Work the claims named in args, or every waiting claim in queue order."""
    for claim_id in args or waiting_claims():
        print(work_claim(claim_id, llm))

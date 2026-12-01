"""Run the UnderCover Agent from the command line."""

import argparse

from agent.api import request
from agent.claim import work_claim
from agent.queue import run_queue


def waiting_claims() -> list[str]:
    """List the ids of the waiting claims, in queue order."""
    claims = request("GET", "/api/claims")
    return [c["claim_id"] for c in claims if c["status"] == "waiting"]


def at_least_one(value: str) -> int:
    """Read a cap from the command line, refusing one below 1."""
    cap = int(value)
    if cap < 1:
        raise argparse.ArgumentTypeError("the cap must be at least 1")
    return cap


def main(args: list[str]) -> None:
    """Work one named claim, or run the queue agent over the queue."""
    parser = argparse.ArgumentParser(
        prog="uv run -m agent", description="Work the claims queue, or one claim."
    )
    parser.add_argument("claim_id", nargs="?", help="work only this claim")
    parser.add_argument(
        "--cap", type=at_least_one, help="work at most this many claims"
    )
    options = parser.parse_args(args)
    if options.claim_id:
        print(work_claim(options.claim_id))
        return
    cap = options.cap or len(waiting_claims())
    if cap < 1:
        print("No claims are waiting.")
        return
    print(run_queue(cap))

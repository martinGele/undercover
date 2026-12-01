"""The claim workflow: start, steps, decision, payment, sign-off and failures."""

import json
import sqlite3

from fastapi import APIRouter, HTTPException

from backend.claims import claim_row, get_claim
from backend.db import DATA, Db, load
from backend.models import (
    Amount,
    Claim,
    Decision,
    Failure,
    Handler,
    SignOff,
    Step,
    Text,
)

router = APIRouter()

APPROVAL_LIMIT = json.loads((DATA / "company.json").read_text())[
    "payout_approval_limit"
]
# A claim that fails this many times before a decision is left for a handler.
MAX_FAILURES = 2


def conflict(message: str) -> HTTPException:
    """Return a 409 for a step taken out of order."""
    return HTTPException(409, message)


@router.get("/api/handlers", operation_id="list_handlers")
def list_handlers() -> list[Handler]:
    """List the claims handlers who can sign off payments."""
    return [Handler(**h) for h in load("handlers.json")]


@router.post("/api/claims/{claim_id}/start", operation_id="start_claim")
def start_claim(claim_id: str, db: Db) -> Claim:
    """Take a waiting claim, or resume an undecided one, and mark it in progress."""
    row = claim_row(db, claim_id)
    if row["status"] == "needs_handler":
        raise conflict(f"{claim_id} is left for a handler")
    if row["status"] not in ("waiting", "in_progress") or row["decision"]:
        raise conflict(f"{claim_id} is already decided")
    db.execute(
        "UPDATE claims SET status = 'in_progress' WHERE claim_id = ?", (claim_id,)
    )
    return get_claim(claim_id, db)


@router.get("/api/claims/{claim_id}/steps", operation_id="list_steps")
def list_steps(claim_id: str, db: Db) -> list[Step]:
    """List the agent's steps on a claim, oldest first."""
    claim_row(db, claim_id)
    rows = db.execute(
        "SELECT id, text, created_at FROM steps WHERE claim_id = ? ORDER BY id",
        (claim_id,),
    ).fetchall()
    return [Step(**row) for row in rows]


@router.post("/api/claims/{claim_id}/steps", operation_id="add_step")
def add_step(claim_id: str, step: Text, db: Db) -> Step:
    """Record one step the agent took on a claim."""
    claim_row(db, claim_id)
    return insert_step(db, claim_id, step.text)


def insert_step(db: sqlite3.Connection, claim_id: str, text: str) -> Step:
    """Add a step to a claim and return it."""
    cursor = db.execute(
        "INSERT INTO steps (claim_id, text) VALUES (?, ?)", (claim_id, text)
    )
    row = db.execute(
        "SELECT id, text, created_at FROM steps WHERE id = ?", (cursor.lastrowid,)
    ).fetchone()
    return Step(**row)


@router.post("/api/claims/{claim_id}/decision", operation_id="record_decision")
def record_decision(claim_id: str, decision: Decision, db: Db) -> Claim:
    """Approve, decline or refer a claim in progress, with the payout and reasons."""
    row = claim_row(db, claim_id)
    if row["status"] != "in_progress" or row["decision"]:
        raise conflict(f"{claim_id} is not in progress or is already decided")
    status = "in_progress"
    if decision.decision != "approve":
        status = "decided"
    elif decision.payout > APPROVAL_LIMIT:
        status = "awaiting_signoff"
    db.execute(
        "UPDATE claims SET status = ?, decision = ?, payout = ?, reason = ?,"
        " policy_section = ? WHERE claim_id = ?",
        (
            status,
            decision.decision,
            decision.payout,
            decision.reason,
            decision.policy_section,
            claim_id,
        ),
    )
    return get_claim(claim_id, db)


@router.post("/api/claims/{claim_id}/payment", operation_id="pay_claim")
def pay_claim(claim_id: str, payment: Amount, db: Db) -> Claim:
    """Pay the approved payout on a claim that needs no sign-off."""
    row = claim_row(db, claim_id)
    if row["status"] == "awaiting_signoff":
        raise conflict(
            f"{claim_id} pays over ${APPROVAL_LIMIT:,.2f} and needs a handler's"
            " sign-off. The payment is held until then."
        )
    if row["decision"] != "approve" or row["status"] != "in_progress":
        raise conflict(f"{claim_id} is not an approved claim waiting for payment")
    if payment.amount != row["payout"]:
        raise conflict(
            f"The payment must be the approved payout, ${row['payout']:,.2f}"
        )
    db.execute(
        "UPDATE claims SET status = 'decided', paid_amount = ? WHERE claim_id = ?",
        (payment.amount, claim_id),
    )
    return get_claim(claim_id, db)


@router.post("/api/claims/{claim_id}/signoff", operation_id="sign_off_claim")
def sign_off_claim(claim_id: str, sign_off: SignOff, db: Db) -> Claim:
    """Sign off a payout over the approval limit, which releases the payment."""
    row = claim_row(db, claim_id)
    if row["status"] != "awaiting_signoff":
        raise conflict(f"{claim_id} is not waiting for sign-off")
    handler = next(
        (h for h in load("handlers.json") if h["handler_id"] == sign_off.handler_id),
        None,
    )
    if handler is None or not handler["can_approve_over_limit"]:
        raise HTTPException(422, f"{sign_off.handler_id} cannot sign off payments")
    db.execute(
        "UPDATE claims SET status = 'decided', paid_amount = payout,"
        " signed_off_by = ? WHERE claim_id = ?",
        (handler["name"], claim_id),
    )
    return get_claim(claim_id, db)


@router.post("/api/claims/{claim_id}/failure", operation_id="record_failure")
def record_failure(claim_id: str, failure: Failure, db: Db) -> Claim:
    """Put an undecided claim the agent failed on back in the queue, or leave it."""
    row = claim_row(db, claim_id)
    if row["status"] != "in_progress" or row["decision"]:
        raise conflict(f"{claim_id} is not an undecided claim in progress")
    failures = row["failures"] + 1
    if failures < MAX_FAILURES:
        status, outcome = "waiting", "It is back in the queue to be tried again."
    else:
        status, outcome = (
            "needs_handler",
            "It has failed twice and is left for a handler.",
        )
    db.execute(
        "UPDATE claims SET status = ?, failures = ? WHERE claim_id = ?",
        (status, failures, claim_id),
    )
    insert_step(db, claim_id, f"Failed: {failure.reason} {outcome}")
    return get_claim(claim_id, db)

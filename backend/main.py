"""The UnderCover backend."""

import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException

from backend.db import DATA, connect, load
from backend.documents import SECTIONS
from backend.models import (
    AddOn,
    Amount,
    Cap,
    Claim,
    ClaimSummary,
    Decision,
    Failure,
    Handler,
    Instructions,
    Payment,
    Plan,
    Policy,
    PreviousClaim,
    Run,
    Section,
    SectionTitle,
    SignOff,
    Step,
    Summary,
    Text,
    Todos,
)

app = FastAPI(title="UnderCover")

PLANS = json.loads((DATA / "plans.json").read_text())
INSTRUCTIONS = Path(__file__).parent / "instructions"
APPROVAL_LIMIT = json.loads((DATA / "company.json").read_text())[
    "payout_approval_limit"
]
# A claim that fails this many times before a decision is left for a handler.
MAX_FAILURES = 2


def database() -> Iterator[sqlite3.Connection]:
    """Yield a connection to the database for one request."""
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


Db = Annotated[sqlite3.Connection, Depends(database)]


def claim_row(db: sqlite3.Connection, claim_id: str) -> sqlite3.Row:
    """Fetch a claim's row, or raise 404."""
    row = db.execute("SELECT * FROM claims WHERE claim_id = ?", (claim_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"No claim {claim_id}")
    return row


def customer(db: sqlite3.Connection, customer_id: str) -> dict:
    """Fetch a customer's record."""
    row = db.execute(
        "SELECT data FROM customers WHERE customer_id = ?", (customer_id,)
    ).fetchone()
    return json.loads(row["data"])


def to_claim(db: sqlite3.Connection, row: sqlite3.Row) -> Claim:
    """Build the full claim from its row."""
    decision = None
    if row["decision"]:
        decision = Decision(
            decision=row["decision"],
            payout=row["payout"],
            reason=row["reason"],
            policy_section=row["policy_section"],
        )
    payment = None
    if row["paid_amount"] is not None:
        payment = Payment(amount=row["paid_amount"], signed_off_by=row["signed_off_by"])
    data = json.loads(row["data"])
    data.pop("status")
    return Claim(
        **data,
        customer_name=customer(db, row["customer_id"])["name"],
        status=row["status"],
        decision=decision,
        payment=payment,
        failures=row["failures"],
    )


@app.get("/api/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the backend is running."""
    return {"status": "ok"}


@app.get("/api/claims", operation_id="list_claims")
def list_claims(db: Db) -> list[ClaimSummary]:
    """List every claim in queue order."""
    rows = db.execute("SELECT * FROM claims ORDER BY position").fetchall()
    summaries = []
    for row in rows:
        data = json.loads(row["data"])
        summaries.append(
            ClaimSummary(
                claim_id=row["claim_id"],
                customer_name=customer(db, row["customer_id"])["name"],
                claim_type=data["claim_type"],
                summary=data["summary"],
                submitted_on=data["submitted_on"],
                amount_claimed=data["amount_claimed"],
                status=row["status"],
                decision=row["decision"],
                payout=row["payout"],
            )
        )
    return summaries


@app.get("/api/claims/{claim_id}", operation_id="get_claim")
def get_claim(claim_id: str, db: Db) -> Claim:
    """Get a claim in full, with its decision and payment."""
    return to_claim(db, claim_row(db, claim_id))


@app.get("/api/claims/{claim_id}/policy", operation_id="get_policy")
def get_policy(claim_id: str, db: Db) -> Policy:
    """Get the policy a claim is made under, with its plan and add-ons."""
    row = claim_row(db, claim_id)
    policy = json.loads(
        db.execute(
            "SELECT data FROM policies WHERE policy_id = ?", (row["policy_id"],)
        ).fetchone()["data"]
    )
    plan = next(p for p in PLANS["plans"] if p["plan"] == policy["plan"])
    add_ons = [a for a in PLANS["add_ons"] if a["add_on"] in policy["add_ons"]]
    return Policy(
        **{**policy, "plan": Plan(**plan), "add_ons": [AddOn(**a) for a in add_ons]}
    )


@app.get("/api/claims/{claim_id}/history", operation_id="get_claim_history")
def get_claim_history(claim_id: str, db: Db) -> list[PreviousClaim]:
    """Get the customer's earlier claims, without their contact details."""
    row = claim_row(db, claim_id)
    return [
        PreviousClaim(**c) for c in customer(db, row["customer_id"])["previous_claims"]
    ]


@app.get("/api/documents", operation_id="list_sections")
def list_sections() -> list[SectionTitle]:
    """List the numbered sections of the policy wording and the claims manual."""
    return [
        SectionTitle(document=s.document, section=s.section, title=s.title)
        for sections in SECTIONS.values()
        for s in sections
    ]


@app.get("/api/documents/{document}/sections/{section}", operation_id="read_section")
def read_section(document: str, section: int) -> Section:
    """Read one section of the policy wording or the claims manual."""
    found = [s for s in SECTIONS.get(document, []) if s.section == section]
    if not found:
        raise HTTPException(404, f"No section {section} in {document}")
    return found[0]


@app.get("/api/instructions", operation_id="get_instructions")
def get_instructions() -> Instructions:
    """Get the agent's instructions for running the queue and for working a claim."""
    return Instructions(
        queue=(INSTRUCTIONS / "queue.md").read_text(),
        claim=(INSTRUCTIONS / "claim.md").read_text(),
    )


@app.get("/api/handlers", operation_id="list_handlers")
def list_handlers() -> list[Handler]:
    """List the claims handlers who can sign off payments."""
    return [Handler(**h) for h in load("handlers.json")]


def conflict(message: str) -> HTTPException:
    """Return a 409 for a step taken out of order."""
    return HTTPException(409, message)


@app.post("/api/claims/{claim_id}/start", operation_id="start_claim")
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


@app.get("/api/claims/{claim_id}/steps", operation_id="list_steps")
def list_steps(claim_id: str, db: Db) -> list[Step]:
    """List the agent's steps on a claim, oldest first."""
    claim_row(db, claim_id)
    rows = db.execute(
        "SELECT id, text, created_at FROM steps WHERE claim_id = ? ORDER BY id",
        (claim_id,),
    ).fetchall()
    return [Step(**row) for row in rows]


@app.post("/api/claims/{claim_id}/steps", operation_id="add_step")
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


@app.post("/api/claims/{claim_id}/decision", operation_id="record_decision")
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


@app.post("/api/claims/{claim_id}/payment", operation_id="pay_claim")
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


@app.post("/api/claims/{claim_id}/signoff", operation_id="sign_off_claim")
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


@app.post("/api/claims/{claim_id}/failure", operation_id="record_failure")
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


def to_run(row: sqlite3.Row) -> Run:
    """Build a run from its row."""
    return Run(**{**dict(row), "todos": json.loads(row["todos"])})


def run_row(db: sqlite3.Connection, run_id: int) -> sqlite3.Row:
    """Fetch a run's row, or raise 404."""
    row = db.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"No run {run_id}")
    return row


@app.post("/api/runs", operation_id="start_run")
def start_run(cap: Cap, db: Db) -> Run:
    """Start a run of the agent over the queue, capped at a number of claims."""
    return to_run(
        db.execute(
            "INSERT INTO runs (cap) VALUES (?) RETURNING *", (cap.cap,)
        ).fetchone()
    )


@app.get("/api/runs/current", operation_id="get_current_run")
def get_current_run(db: Db) -> Run | None:
    """Get the latest run with its to-do list, or null before the first run."""
    row = db.execute("SELECT * FROM runs ORDER BY run_id DESC LIMIT 1").fetchone()
    return to_run(row) if row else None


@app.put("/api/runs/{run_id}/todos", operation_id="write_todos")
def write_todos(run_id: int, todos: Todos, db: Db) -> Run:
    """Replace a run's to-do list with the agent's latest one."""
    run_row(db, run_id)
    db.execute(
        "UPDATE runs SET todos = ? WHERE run_id = ?",
        (json.dumps([t.model_dump() for t in todos.todos]), run_id),
    )
    return to_run(run_row(db, run_id))


@app.post("/api/runs/{run_id}/finish", operation_id="finish_run")
def finish_run(run_id: int, summary: Summary, db: Db) -> Run:
    """Finish a run with the agent's summary for the handlers."""
    run_row(db, run_id)
    db.execute(
        "UPDATE runs SET finished_at = CURRENT_TIMESTAMP, summary = ? WHERE run_id = ?",
        (summary.summary, run_id),
    )
    return to_run(run_row(db, run_id))

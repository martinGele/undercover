"""Runs of the agent over the queue, with their to-do lists and summaries."""

import json
import sqlite3

from fastapi import APIRouter, HTTPException

from backend.db import Db
from backend.models import Cap, Run, Summary, Todos

router = APIRouter()


def to_run(row: sqlite3.Row) -> Run:
    """Build a run from its row."""
    return Run(**{**dict(row), "todos": json.loads(row["todos"])})


def run_row(db: sqlite3.Connection, run_id: int) -> sqlite3.Row:
    """Fetch a run's row, or raise 404."""
    row = db.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"No run {run_id}")
    return row


@router.post("/api/runs", operation_id="start_run")
def start_run(cap: Cap, db: Db) -> Run:
    """Start a run of the agent over the queue, capped at a number of claims."""
    return to_run(
        db.execute(
            "INSERT INTO runs (cap) VALUES (?) RETURNING *", (cap.cap,)
        ).fetchone()
    )


@router.get("/api/runs/current", operation_id="get_current_run")
def get_current_run(db: Db) -> Run | None:
    """Get the latest run with its to-do list, or null before the first run."""
    row = db.execute("SELECT * FROM runs ORDER BY run_id DESC LIMIT 1").fetchone()
    return to_run(row) if row else None


@router.put("/api/runs/{run_id}/todos", operation_id="write_todos")
def write_todos(run_id: int, todos: Todos, db: Db) -> Run:
    """Replace a run's to-do list with the agent's latest one."""
    run_row(db, run_id)
    db.execute(
        "UPDATE runs SET todos = ? WHERE run_id = ?",
        (json.dumps([t.model_dump() for t in todos.todos]), run_id),
    )
    return to_run(run_row(db, run_id))


@router.post("/api/runs/{run_id}/finish", operation_id="finish_run")
def finish_run(run_id: int, summary: Summary, db: Db) -> Run:
    """Finish a run with the agent's summary for the handlers."""
    run_row(db, run_id)
    db.execute(
        "UPDATE runs SET finished_at = CURRENT_TIMESTAMP, summary = ? WHERE run_id = ?",
        (summary.summary, run_id),
    )
    return to_run(run_row(db, run_id))

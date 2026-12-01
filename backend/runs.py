"""Runs of the queue agent: the to-do list, and the check for missed claims."""

import sqlite3

from fastapi import APIRouter, HTTPException

from backend.claims import fail, now
from backend.dependencies import Database
from backend.models import FinishRequest, Run, RunRequest, TodoItem, TodosRequest

router = APIRouter()


def to_run(db: sqlite3.Connection, row: sqlite3.Row) -> Run:
    """Build a run, with its to-do list, from its row."""
    todos = db.execute(
        "SELECT claim_id, text, status FROM todos WHERE run_id = ? ORDER BY position",
        (row["run_id"],),
    ).fetchall()
    return Run(**dict(row), todos=[TodoItem(**dict(todo)) for todo in todos])


def find_run(db: sqlite3.Connection, run_id: int) -> sqlite3.Row:
    """Return one run's row, or raise a 404."""
    row = db.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"Run {run_id} not found")
    return row


@router.post("/api/runs", operation_id="start_run")
def start_run(request: RunRequest, db: Database) -> Run:
    """Start a run that works at most cap claims, first recovering stuck claims."""
    # A claim left in progress by a run that was killed counts as a failed try.
    stuck = db.execute("SELECT * FROM claim_view WHERE status = 'in_progress'")
    for claim in stuck.fetchall():
        fail(db, claim, "The run that was working this claim stopped")
    waiting = db.execute(
        "SELECT count(*) FROM claims WHERE status = 'waiting'"
    ).fetchone()[0]
    row = db.execute(
        "INSERT INTO runs (cap, waiting_at_start, started_at) VALUES (?, ?, ?)"
        " RETURNING *",
        (request.cap, waiting, now()),
    ).fetchone()
    return to_run(db, row)


@router.get("/api/runs/current", operation_id="get_current_run")
def get_current_run(db: Database) -> Run:
    """Get the latest run with its to-do list."""
    row = db.execute("SELECT * FROM runs ORDER BY run_id DESC LIMIT 1").fetchone()
    if row is None:
        raise HTTPException(404, "There has been no run")
    return to_run(db, row)


@router.put("/api/runs/{run_id}/todos", operation_id="write_todos")
def write_todos(run_id: int, request: TodosRequest, db: Database) -> Run:
    """Replace a run's to-do list."""
    row = find_run(db, run_id)
    db.execute("DELETE FROM todos WHERE run_id = ?", (run_id,))
    db.executemany(
        "INSERT INTO todos VALUES (?, ?, ?, ?, ?)",
        [
            (run_id, position, item.claim_id, item.text, item.status)
            for position, item in enumerate(request.items)
        ],
    )
    return to_run(db, row)


@router.post("/api/runs/{run_id}/finish", operation_id="finish_run")
def finish_run(run_id: int, request: FinishRequest, db: Database) -> Run:
    """Finish a run, once every claim within its cap has been worked."""
    row = find_run(db, run_id)
    if row["finished_at"] is not None:
        raise HTTPException(409, f"Run {run_id} has already finished")
    worked = db.execute(
        "SELECT status FROM claims WHERE run_id = ?", (run_id,)
    ).fetchall()
    if any(claim["status"] == "in_progress" for claim in worked):
        raise HTTPException(409, "A claim is still in progress")
    done = sum(claim["status"] not in ("waiting", "in_progress") for claim in worked)
    missed = min(row["cap"], row["waiting_at_start"]) - done
    if missed > 0:
        left = db.execute(
            "SELECT claim_id FROM claims WHERE status = 'waiting' ORDER BY claim_id"
        ).fetchall()
        names = ", ".join(claim["claim_id"] for claim in left[:missed])
        raise HTTPException(
            409,
            f"{missed} more claims must be worked before finishing, such as {names}",
        )
    db.execute(
        "UPDATE runs SET finished_at = ?, summary = ? WHERE run_id = ?",
        (now(), request.summary, run_id),
    )
    return to_run(db, find_run(db, run_id))

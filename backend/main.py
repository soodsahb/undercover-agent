"""The UnderCover backend.

This is the one place that holds the truth about every claim. The dashboard and
the agent never touch the database. They both talk to this file over HTTP.

How to read this file, top to bottom:
  1. Setup: the app, the database connection, and small helper functions.
  2. Read endpoints: they only look things up (claims, policies, documents).
  3. Workflow endpoints: they change a claim (start, decide, pay, sign off, fail).
  4. Run endpoints: they manage one run of the queue agent and its to-do list.

Each endpoint is a Python function with a decorator such as @app.get(...). The
decorator says which URL and HTTP method call the function. The function's
docstring is the one-line description that the agent sees as the tool's help.
"""

import json
import sqlite3
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException

from backend.database import connect, database_path, seed
from backend.models import (
    Claim,
    ClaimSummary,
    Decision,
    DecisionRequest,
    FailureRequest,
    FinishRequest,
    Handler,
    Instructions,
    Payment,
    PaymentRequest,
    Policy,
    PreviousClaim,
    Run,
    RunRequest,
    Section,
    SectionHeading,
    SectionRead,
    SignOffRequest,
    StartRequest,
    Step,
    StepRequest,
    TodoItem,
    TodosRequest,
)

# The folder this file lives in. The two instruction files sit next to it.
HERE = Path(__file__).parent

# A claim that fails this many times is left for a human handler.
MAX_ATTEMPTS = 2


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Seed the database on startup if it doesn't exist yet."""
    # This runs once, when the server starts. Everything after `yield` would run
    # when the server stops, and there is nothing to do then.
    if not database_path().exists():
        seed(database_path())
    yield


app = FastAPI(title="UnderCover", lifespan=lifespan)


def database() -> Iterator[sqlite3.Connection]:
    """Open the database for one request and commit if the request succeeds."""
    # `with connection` commits when the block ends normally and rolls back if an
    # exception (such as an HTTPException) escapes. So a refused request changes
    # nothing in the database.
    with closing(connect()) as connection, connection:
        yield connection


# Endpoints write `db: Database` to say "give me an open connection". FastAPI
# calls database() for each request and passes the result in.
Database = Annotated[sqlite3.Connection, Depends(database)]


# --- Small helpers -----------------------------------------------------------


def now() -> str:
    """Return the current time in UTC, to the second."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def dollars(amount: float) -> str:
    """Format an amount like $1,250.00."""
    return f"${amount:,.2f}"


def approval_limit(db: sqlite3.Connection) -> float:
    """Return the largest payout that can be paid without a handler's sign-off."""
    # The $1,000 limit lives in data/company.json and was copied into the
    # settings table when the database was seeded. It is never written in code.
    return db.execute("SELECT payout_approval_limit FROM settings").fetchone()[0]


def find_claim(db: sqlite3.Connection, claim_id: str) -> sqlite3.Row:
    """Return one claim's row, or raise a 404."""
    # claim_view is a database view that joins the claim with its customer name,
    # decision and payment, so one query gives everything about a claim.
    row = db.execute(
        "SELECT * FROM claim_view WHERE claim_id = ?", (claim_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"Claim {claim_id} not found")
    return row


def to_summary(row: sqlite3.Row) -> ClaimSummary:
    """Build a claim's line in the queue from its row."""
    # The claim's own fields (story, items, ...) are stored as one JSON text in
    # the "record" column. The `|` merges the live fields (status, decision, ...)
    # on top, because those change while the original record never does.
    return ClaimSummary(
        **json.loads(row["record"])
        | {
            "status": row["status"],
            "customer_name": row["customer_name"],
            "decision": row["decision"],
            "payout": row["payout"],
        }
    )


def sections_read(db: sqlite3.Connection, claim_id: str) -> list[SectionRead]:
    """List the sections of the wording and the manual that a claim's agent read."""
    rows = db.execute(
        "SELECT reads.document, reads.number, sections.title FROM reads"
        " JOIN sections USING (document, number)"
        " WHERE claim_id = ? ORDER BY reads.rowid",
        (claim_id,),
    )
    return [SectionRead(**dict(row)) for row in rows]


def to_claim(db: sqlite3.Connection, row: sqlite3.Row) -> Claim:
    """Build a claim in full, with its decision, payment and reads, from its row."""
    decision = None
    if row["decision"] is not None:
        decision = Decision(**{field: row[field] for field in Decision.model_fields})
    payment = None
    if row["paid_at"] is not None:
        payment = Payment(**{field: row[field] for field in Payment.model_fields})
    return Claim(
        **json.loads(row["record"])
        | {
            "status": row["status"],
            "customer_name": row["customer_name"],
            "thread_id": row["thread_id"],
            "attempts": row["attempts"],
            "decision": decision,
            "payment": payment,
            "sections_read": sections_read(db, row["claim_id"]),
        }
    )


def add_step(
    db: sqlite3.Connection, claim: sqlite3.Row, kind: str, content: str
) -> None:
    """Add a step to a claim that has been started."""
    # A "step" is one line in the "Agent at work" list on the claim page.
    db.execute(
        "INSERT INTO steps (claim_id, thread_id, kind, content, created_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (claim["claim_id"], claim["thread_id"], kind, content, now()),
    )


def fail(db: sqlite3.Connection, claim: sqlite3.Row, reason: str) -> None:
    """Take a failed claim out of progress without deciding or paying it twice.

    Before a decision it goes back in the queue, and after a second failure it is
    left for a handler. An approval within the limit that was never paid is left
    for a handler to pay. Any other decision stands as it is.
    """
    claim_id = claim["claim_id"]
    unpaid = claim["decision"] == "approve" and claim["paid_at"] is None
    if claim["status"] == "in_progress":
        # No decision yet: count the failed try. First failure: back to waiting
        # so the queue agent can try again. Second failure: give up and leave it
        # for a person.
        attempts = claim["attempts"] + 1
        status = "waiting" if attempts < MAX_ATTEMPTS else "left_for_handler"
        db.execute(
            "UPDATE claims SET status = ?, attempts = ? WHERE claim_id = ?",
            (status, attempts, claim_id),
        )
    elif claim["status"] == "decided" and unpaid:
        # The agent approved the claim but failed before paying it. The decision
        # must stand (a claim is never decided twice), so a person pays it.
        db.execute(
            "UPDATE claims SET status = 'left_for_handler' WHERE claim_id = ?",
            (claim_id,),
        )
    # Every failure leaves a visible step so the handlers can see what happened.
    add_step(db, claim, "failure", reason)


def pay(
    db: sqlite3.Connection, claim_id: str, amount: float, signed_off_by: str | None
) -> Payment:
    """Record a payment on a claim."""
    # The payments table has the claim id as its primary key, so a second payment
    # for the same claim would be rejected by the database itself.
    payment = Payment(amount=amount, paid_at=now(), signed_off_by=signed_off_by)
    db.execute(
        "INSERT INTO payments VALUES (?, ?, ?, ?)",
        (claim_id, payment.amount, payment.paid_at, payment.signed_off_by),
    )
    return payment


# --- 2. Read endpoints: they only look things up -----------------------------


@app.get("/api/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the backend is running."""
    return {"status": "ok"}


@app.get("/api/claims", operation_id="list_claims")
def list_claims(db: Database) -> list[ClaimSummary]:
    """List every claim in the queue, in id order."""
    rows = db.execute("SELECT * FROM claim_view ORDER BY claim_id").fetchall()
    return [to_summary(row) for row in rows]


@app.get("/api/claims/{claim_id}", operation_id="get_claim")
def get_claim(claim_id: str, db: Database) -> Claim:
    """Get one claim in full: the story, the items claimed and the documents."""
    return to_claim(db, find_claim(db, claim_id))


@app.get("/api/policies/{policy_id}", operation_id="get_policy")
def get_policy(policy_id: str, db: Database) -> Policy:
    """Get a policy: the plan, add-ons, purchase date, trip and travelers."""
    row = db.execute(
        "SELECT record FROM policies WHERE policy_id = ?", (policy_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"Policy {policy_id} not found")
    return Policy(**json.loads(row["record"]))


@app.get("/api/customers/{customer_id}/claims", operation_id="get_claim_history")
def get_claim_history(customer_id: str, db: Database) -> list[PreviousClaim]:
    """Get a customer's earlier claims, with the outcome and the amount paid."""
    # Only the claim history is returned, never the email, phone, address or date
    # of birth. The agent does not need them and the manual says to keep them out.
    row = db.execute(
        "SELECT record FROM customers WHERE customer_id = ?", (customer_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"Customer {customer_id} not found")
    return [
        PreviousClaim(**claim) for claim in json.loads(row["record"])["previous_claims"]
    ]


@app.get("/api/documents/{document}/sections", operation_id="list_sections")
def list_sections(document: str, db: Database) -> list[SectionHeading]:
    """List the numbered sections of the policy wording or the claims manual."""
    # This is the "table of contents" the agent looks at first. It then reads
    # only the sections it needs, instead of being handed the whole document.
    rows = db.execute(
        "SELECT number, title FROM sections WHERE document = ? ORDER BY number",
        (document,),
    ).fetchall()
    if not rows:
        raise HTTPException(404, f"Document {document} not found")
    return [SectionHeading(**dict(row)) for row in rows]


@app.get(
    "/api/claims/{claim_id}/documents/{document}/sections/{number}",
    operation_id="read_section",
)
def read_section(claim_id: str, document: str, number: int, db: Database) -> Section:
    """Read one section of the wording or the manual, and record it as read."""
    find_claim(db, claim_id)
    row = db.execute(
        "SELECT * FROM sections WHERE document = ? AND number = ?", (document, number)
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"Section {number} of {document} not found")
    # The backend, not the agent, keeps the list of what was read. This is what
    # feeds the "What the agent read" panel. OR IGNORE means reading the same
    # section twice is listed once.
    db.execute(
        "INSERT OR IGNORE INTO reads VALUES (?, ?, ?)", (claim_id, document, number)
    )
    return Section(**dict(row))


@app.get("/api/instructions", operation_id="get_instructions")
def get_instructions() -> Instructions:
    """Get the agent's instructions for running the queue and for working a claim."""
    # The instructions are plain markdown files next to this one. The agent
    # fetches them from here, and the dashboard shows the same text read-only.
    return Instructions(
        queue=(HERE / "instructions_queue.md").read_text(encoding="utf-8"),
        claim=(HERE / "instructions_claim.md").read_text(encoding="utf-8"),
    )


@app.get("/api/handlers", operation_id="list_handlers")
def list_handlers(db: Database) -> list[Handler]:
    """List the claims handlers."""
    rows = db.execute("SELECT * FROM handlers ORDER BY handler_id").fetchall()
    return [Handler(**dict(row)) for row in rows]


# --- 3. Workflow endpoints: they change a claim ------------------------------
#
# A claim's life, in order:
#   waiting -> in_progress -> decided
#                          -> waiting_for_sign_off -> decided   (payout > limit)
#   a failure sends it back to waiting, or to left_for_handler after two tries.


@app.post("/api/claims/{claim_id}/start", operation_id="start_claim")
def start_claim(claim_id: str, request: StartRequest, db: Database) -> Claim:
    """Start work on a waiting claim, which moves it to in progress."""
    if find_claim(db, claim_id)["status"] != "waiting":
        raise HTTPException(409, f"Claim {claim_id} is not waiting")
    # run_id links the claim to the run that is open right now. finish_run uses
    # it to count how many claims this run has worked.
    db.execute(
        "UPDATE claims SET status = 'in_progress', thread_id = ?,"
        " run_id = (SELECT max(run_id) FROM runs WHERE finished_at IS NULL)"
        " WHERE claim_id = ?",
        (request.thread_id, claim_id),
    )
    return to_claim(db, find_claim(db, claim_id))


@app.post("/api/claims/{claim_id}/steps", operation_id="record_step")
def record_step(claim_id: str, request: StepRequest, db: Database) -> Step:
    """Record one step of the agent's work on a claim."""
    thread_id = find_claim(db, claim_id)["thread_id"]
    if thread_id is None:
        raise HTTPException(409, f"Claim {claim_id} has not been started")
    row = db.execute(
        "INSERT INTO steps (claim_id, thread_id, kind, content, created_at)"
        " VALUES (?, ?, ?, ?, ?) RETURNING *",
        (claim_id, thread_id, request.kind, request.content, now()),
    ).fetchone()
    return Step(**dict(row))


@app.get("/api/claims/{claim_id}/steps", operation_id="list_steps")
def list_steps(claim_id: str, db: Database) -> list[Step]:
    """List the steps of the agent's work on a claim, in order."""
    find_claim(db, claim_id)
    rows = db.execute(
        "SELECT * FROM steps WHERE claim_id = ? ORDER BY step_id", (claim_id,)
    ).fetchall()
    return [Step(**dict(row)) for row in rows]


@app.post("/api/claims/{claim_id}/decision", operation_id="record_decision")
def record_decision(claim_id: str, request: DecisionRequest, db: Database) -> Claim:
    """Record the decision on a claim; an approval over the limit waits for sign-off."""
    # Only a claim that is in progress can be decided. That is what stops a claim
    # being decided twice: after the first decision it is no longer in progress.
    if find_claim(db, claim_id)["status"] != "in_progress":
        raise HTTPException(409, f"Claim {claim_id} is not in progress")
    payout = round(request.payout, 2)
    # "held" means: approved, but the payout is over the limit, so a handler must
    # sign off before any money is paid. The agent still approves such claims.
    held = request.decision == "approve" and payout > approval_limit(db)
    db.execute(
        "INSERT INTO decisions VALUES (?, ?, ?, ?, ?, ?)",
        (claim_id, request.decision, payout, request.section, request.reason, now()),
    )
    db.execute(
        "UPDATE claims SET status = ? WHERE claim_id = ?",
        ("waiting_for_sign_off" if held else "decided", claim_id),
    )
    return to_claim(db, find_claim(db, claim_id))


@app.post("/api/claims/{claim_id}/payment", operation_id="pay_claim")
def pay_claim(claim_id: str, request: PaymentRequest, db: Database) -> Payment:
    """Pay an approved claim its payout, unless it needs a handler's sign-off."""
    # This is the safety rule from the spec. The backend refuses to pay a large
    # payout until a handler signs off, even if the agent tries to pay anyway.
    claim = find_claim(db, claim_id)
    if claim["decision"] != "approve":
        raise HTTPException(409, f"Claim {claim_id} has not been approved")
    if claim["paid_at"] is not None:
        raise HTTPException(409, f"Claim {claim_id} has already been paid")
    if claim["status"] == "waiting_for_sign_off":
        raise HTTPException(
            403,
            f"A payout over {dollars(approval_limit(db))} needs a handler's sign-off",
        )
    if round(request.amount, 2) != claim["payout"]:
        raise HTTPException(
            422, f"The amount must be the approved payout of {dollars(claim['payout'])}"
        )
    return pay(db, claim_id, claim["payout"], None)


@app.post("/api/claims/{claim_id}/sign-off", operation_id="sign_off_claim")
def sign_off_claim(claim_id: str, request: SignOffRequest, db: Database) -> Claim:
    """Sign off a held payout as a handler, which pays it and decides the claim."""
    # Only the dashboard calls this, when a handler presses "Sign off". The agent
    # has no tool for it, so the agent can never release its own large payment.
    claim = find_claim(db, claim_id)
    if claim["status"] != "waiting_for_sign_off":
        raise HTTPException(409, f"Claim {claim_id} is not waiting for sign-off")
    row = db.execute(
        "SELECT * FROM handlers WHERE handler_id = ?", (request.handler_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"Handler {request.handler_id} not found")
    handler = Handler(**dict(row))
    if not handler.can_approve_over_limit:
        raise HTTPException(
            403,
            f"{handler.name} can't sign off payouts over {dollars(approval_limit(db))}",
        )
    pay(db, claim_id, claim["payout"], handler.name)
    db.execute("UPDATE claims SET status = 'decided' WHERE claim_id = ?", (claim_id,))
    return to_claim(db, find_claim(db, claim_id))


@app.post("/api/claims/{claim_id}/failure", operation_id="fail_claim")
def fail_claim(claim_id: str, request: FailureRequest, db: Database) -> Claim:
    """Report that work on a claim failed, so it leaves progress safely."""
    claim = find_claim(db, claim_id)
    if claim["status"] == "waiting":
        raise HTTPException(409, f"Claim {claim_id} has not been started")
    fail(db, claim, request.reason)
    return to_claim(db, find_claim(db, claim_id))


# --- 4. Run endpoints: one run of the queue agent and its to-do list ---------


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


@app.post("/api/runs", operation_id="start_run")
def start_run(request: RunRequest, db: Database) -> Run:
    """Start a run that works at most cap claims, first recovering stuck claims."""
    # If an earlier run was killed halfway (for example the computer went to
    # sleep), a claim can be stuck "in progress" forever. Treat each one as a
    # failed try so it goes back to waiting before this run counts the queue.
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


@app.get("/api/runs/current", operation_id="get_current_run")
def get_current_run(db: Database) -> Run:
    """Get the latest run with its to-do list."""
    # The dashboard calls this every two seconds to draw the to-do list.
    row = db.execute("SELECT * FROM runs ORDER BY run_id DESC LIMIT 1").fetchone()
    if row is None:
        raise HTTPException(404, "There has been no run")
    return to_run(db, row)


@app.put("/api/runs/{run_id}/todos", operation_id="write_todos")
def write_todos(run_id: int, request: TodosRequest, db: Database) -> Run:
    """Replace a run's to-do list."""
    # The agent sends the whole list each time. We delete the old rows and insert
    # the new ones, so the list in the database always matches what the agent
    # last wrote.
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


@app.post("/api/runs/{run_id}/finish", operation_id="finish_run")
def finish_run(run_id: int, request: FinishRequest, db: Database) -> Run:
    """Finish a run, once every claim within its cap has been worked."""
    # This is the "did you miss anything?" check. The model cannot skip it,
    # because the backend itself refuses to close the run early.
    row = find_run(db, run_id)
    if row["finished_at"] is not None:
        raise HTTPException(409, f"Run {run_id} has already finished")
    worked = db.execute(
        "SELECT status FROM claims WHERE run_id = ?", (run_id,)
    ).fetchall()
    if any(claim["status"] == "in_progress" for claim in worked):
        raise HTTPException(409, "A claim is still in progress")
    # A claim counts as worked once it is no longer waiting or in progress
    # (decided, waiting for sign-off or left for a handler).
    done = sum(claim["status"] not in ("waiting", "in_progress") for claim in worked)
    # The run must work the smaller of: the cap, or the claims that were waiting.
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

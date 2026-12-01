"""Claims: reading them, and every change to one (start, steps, decide, pay, fail).

A claim goes waiting, in progress, then decided. A decision over the approval
limit waits for sign-off. A failure sends it back to waiting, or leaves it for a
handler after MAX_ATTEMPTS.
"""

import json
import sqlite3
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException

from backend.dependencies import Database
from backend.models import (
    Claim,
    ClaimSummary,
    Decision,
    DecisionRequest,
    FailureRequest,
    Handler,
    Payment,
    PaymentRequest,
    SectionRead,
    SignOffRequest,
    StartRequest,
    Step,
    StepRequest,
)

MAX_ATTEMPTS = 2

router = APIRouter()


def now() -> str:
    """Return the current time in UTC, to the second."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def dollars(amount: float) -> str:
    """Format an amount like $1,250.00."""
    return f"${amount:,.2f}"


def approval_limit(db: sqlite3.Connection) -> float:
    """Return the largest payout that can be paid without a handler's sign-off."""
    return db.execute("SELECT payout_approval_limit FROM settings").fetchone()[0]


def find_claim(db: sqlite3.Connection, claim_id: str) -> sqlite3.Row:
    """Return one claim's row from claim_view, or raise a 404."""
    row = db.execute(
        "SELECT * FROM claim_view WHERE claim_id = ?", (claim_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"Claim {claim_id} not found")
    return row


def to_summary(row: sqlite3.Row) -> ClaimSummary:
    """Build a claim's line in the queue from its row."""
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


def add_step(db: sqlite3.Connection, claim: sqlite3.Row, kind: str, content: str):
    """Add a step to a claim that has been started."""
    row = db.execute(
        "INSERT INTO steps (claim_id, thread_id, kind, content, created_at)"
        " VALUES (?, ?, ?, ?, ?) RETURNING *",
        (claim["claim_id"], claim["thread_id"], kind, content, now()),
    ).fetchone()
    return Step(**dict(row))


def fail(db: sqlite3.Connection, claim: sqlite3.Row, reason: str) -> None:
    """Take a failed claim out of progress without deciding or paying it twice.

    Before a decision it goes back in the queue, and after a second failure it is
    left for a handler. An approval within the limit that was never paid is left
    for a handler to pay. Any other decision stands as it is.
    """
    claim_id = claim["claim_id"]
    unpaid = claim["decision"] == "approve" and claim["paid_at"] is None
    if claim["status"] == "in_progress":
        attempts = claim["attempts"] + 1
        status = "waiting" if attempts < MAX_ATTEMPTS else "left_for_handler"
        db.execute(
            "UPDATE claims SET status = ?, attempts = ? WHERE claim_id = ?",
            (status, attempts, claim_id),
        )
    elif claim["status"] == "decided" and unpaid:
        db.execute(
            "UPDATE claims SET status = 'left_for_handler' WHERE claim_id = ?",
            (claim_id,),
        )
    add_step(db, claim, "failure", reason)


def pay(
    db: sqlite3.Connection, claim_id: str, amount: float, signed_off_by: str | None
) -> Payment:
    """Record a payment on a claim. The database allows one payment per claim."""
    payment = Payment(amount=amount, paid_at=now(), signed_off_by=signed_off_by)
    db.execute(
        "INSERT INTO payments VALUES (?, ?, ?, ?)",
        (claim_id, payment.amount, payment.paid_at, payment.signed_off_by),
    )
    return payment


@router.get("/api/claims", operation_id="list_claims")
def list_claims(db: Database) -> list[ClaimSummary]:
    """List every claim in the queue, in id order."""
    rows = db.execute("SELECT * FROM claim_view ORDER BY claim_id").fetchall()
    return [to_summary(row) for row in rows]


@router.get("/api/claims/{claim_id}", operation_id="get_claim")
def get_claim(claim_id: str, db: Database) -> Claim:
    """Get one claim in full: the story, the items claimed and the documents."""
    return to_claim(db, find_claim(db, claim_id))


@router.post("/api/claims/{claim_id}/start", operation_id="start_claim")
def start_claim(claim_id: str, request: StartRequest, db: Database) -> Claim:
    """Start work on a waiting claim, which moves it to in progress."""
    if find_claim(db, claim_id)["status"] != "waiting":
        raise HTTPException(409, f"Claim {claim_id} is not waiting")
    # The open run counts the claims it has worked when it finishes.
    db.execute(
        "UPDATE claims SET status = 'in_progress', thread_id = ?,"
        " run_id = (SELECT max(run_id) FROM runs WHERE finished_at IS NULL)"
        " WHERE claim_id = ?",
        (request.thread_id, claim_id),
    )
    return to_claim(db, find_claim(db, claim_id))


@router.post("/api/claims/{claim_id}/steps", operation_id="record_step")
def record_step(claim_id: str, request: StepRequest, db: Database) -> Step:
    """Record one step of the agent's work on a claim."""
    claim = find_claim(db, claim_id)
    if claim["thread_id"] is None:
        raise HTTPException(409, f"Claim {claim_id} has not been started")
    return add_step(db, claim, request.kind, request.content)


@router.get("/api/claims/{claim_id}/steps", operation_id="list_steps")
def list_steps(claim_id: str, db: Database) -> list[Step]:
    """List the steps of the agent's work on a claim, in order."""
    find_claim(db, claim_id)
    rows = db.execute(
        "SELECT * FROM steps WHERE claim_id = ? ORDER BY step_id", (claim_id,)
    ).fetchall()
    return [Step(**dict(row)) for row in rows]


@router.post("/api/claims/{claim_id}/decision", operation_id="record_decision")
def record_decision(claim_id: str, request: DecisionRequest, db: Database) -> Claim:
    """Record the decision on a claim; an approval over the limit waits for sign-off."""
    # Only a claim in progress can be decided, so no claim is decided twice.
    if find_claim(db, claim_id)["status"] != "in_progress":
        raise HTTPException(409, f"Claim {claim_id} is not in progress")
    payout = round(request.payout, 2)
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


@router.post("/api/claims/{claim_id}/payment", operation_id="pay_claim")
def pay_claim(claim_id: str, request: PaymentRequest, db: Database) -> Payment:
    """Pay an approved claim its payout, unless it needs a handler's sign-off."""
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


@router.post("/api/claims/{claim_id}/sign-off", operation_id="sign_off_claim")
def sign_off_claim(claim_id: str, request: SignOffRequest, db: Database) -> Claim:
    """Sign off a held payout as a handler, which pays it and decides the claim."""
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


@router.post("/api/claims/{claim_id}/failure", operation_id="fail_claim")
def fail_claim(claim_id: str, request: FailureRequest, db: Database) -> Claim:
    """Report that work on a claim failed, so it leaves progress safely."""
    claim = find_claim(db, claim_id)
    if claim["status"] == "waiting":
        raise HTTPException(409, f"Claim {claim_id} has not been started")
    fail(db, claim, request.reason)
    return to_claim(db, find_claim(db, claim_id))

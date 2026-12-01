"""The policy wording and the claims manual by section, and the agent instructions."""

from pathlib import Path

from fastapi import APIRouter, HTTPException

from backend.claims import find_claim
from backend.dependencies import Database
from backend.models import DocumentName, Instructions, Section, SectionHeading

HERE = Path(__file__).parent

router = APIRouter()


@router.get("/api/documents/{document}/sections", operation_id="list_sections")
def list_sections(document: DocumentName, db: Database) -> list[SectionHeading]:
    """List the numbered sections of the policy wording or the claims manual."""
    rows = db.execute(
        "SELECT number, title FROM sections WHERE document = ? ORDER BY number",
        (document,),
    ).fetchall()
    return [SectionHeading(**dict(row)) for row in rows]


@router.get(
    "/api/claims/{claim_id}/documents/{document}/sections/{number}",
    operation_id="read_section",
)
def read_section(
    claim_id: str, document: DocumentName, number: int, db: Database
) -> Section:
    """Read one section of the wording or the manual, and record it as read."""
    find_claim(db, claim_id)
    row = db.execute(
        "SELECT * FROM sections WHERE document = ? AND number = ?", (document, number)
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"Section {number} of {document} not found")
    # The backend keeps the record of what was read, not the model.
    db.execute(
        "INSERT OR IGNORE INTO reads VALUES (?, ?, ?)", (claim_id, document, number)
    )
    return Section(**dict(row))


@router.get("/api/instructions", operation_id="get_instructions")
def get_instructions() -> Instructions:
    """Get the agent's instructions for running the queue and for working a claim."""
    return Instructions(
        queue=(HERE / "instructions_queue.md").read_text(encoding="utf-8"),
        claim=(HERE / "instructions_claim.md").read_text(encoding="utf-8"),
    )

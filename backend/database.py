"""The UnderCover database, seeded from the business data in data/.

The backend stores everything in SQLite, which is a database held in a single
file (undercover.db at the root of the repo). There is no separate database
server to install or run.

This file does two jobs:
  1. It describes the tables (SCHEMA).
  2. It builds a fresh database from the files in data/ (seed).
"""

import json
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

# ROOT is the repo folder. This file is at <ROOT>/backend/database.py, so we go
# up two levels. DATA is where UnderCover's business data lives.
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

# The tables. Read them as a list of "things we remember":
#   settings   the approval limit and the full policy wording
#   handlers   the three claims handlers
#   customers  customers and their claim history (stored as JSON in "record")
#   policies   one policy per trip (stored as JSON)
#   claims     the queue. "status" is where the claim stands. "attempts" counts
#              failed tries. "run_id" is the run that last worked it.
#   runs       one row per run of the queue agent
#   todos      the queue agent's to-do list for a run
#   sections   the wording and the manual, split into numbered sections
#   reads      which sections the agent read for which claim
#   decisions  the agent's decision on a claim (at most one per claim)
#   payments   the payment on a claim (at most one per claim)
#   steps      the "Agent at work" lines shown on the claim page
# PRIMARY KEY means the value must be unique. That is how the database itself
# stops a claim being decided or paid twice: claim_id is the key of both tables.
SCHEMA = """
CREATE TABLE settings (
    payout_approval_limit REAL NOT NULL,
    policy_wording TEXT NOT NULL
);
CREATE TABLE handlers (
    handler_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    role TEXT NOT NULL,
    can_approve_over_limit INTEGER NOT NULL
);
CREATE TABLE customers (
    customer_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    record TEXT NOT NULL
);
CREATE TABLE policies (
    policy_id TEXT PRIMARY KEY,
    record TEXT NOT NULL
);
CREATE TABLE claims (
    claim_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL REFERENCES customers,
    record TEXT NOT NULL,
    status TEXT NOT NULL,
    thread_id TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    run_id INTEGER
);
CREATE TABLE runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    cap INTEGER NOT NULL,
    waiting_at_start INTEGER NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    summary TEXT
);
CREATE TABLE todos (
    run_id INTEGER NOT NULL REFERENCES runs,
    position INTEGER NOT NULL,
    claim_id TEXT NOT NULL,
    text TEXT NOT NULL,
    status TEXT NOT NULL,
    PRIMARY KEY (run_id, position)
);
CREATE TABLE sections (
    document TEXT NOT NULL,
    number INTEGER NOT NULL,
    title TEXT NOT NULL,
    text TEXT NOT NULL,
    PRIMARY KEY (document, number)
);
CREATE TABLE reads (
    claim_id TEXT NOT NULL REFERENCES claims,
    document TEXT NOT NULL,
    number INTEGER NOT NULL,
    PRIMARY KEY (claim_id, document, number)
);
CREATE TABLE decisions (
    claim_id TEXT PRIMARY KEY REFERENCES claims,
    decision TEXT NOT NULL,
    payout REAL NOT NULL,
    section TEXT NOT NULL,
    reason TEXT NOT NULL,
    decided_at TEXT NOT NULL
);
CREATE TABLE payments (
    claim_id TEXT PRIMARY KEY REFERENCES claims,
    amount REAL NOT NULL,
    paid_at TEXT NOT NULL,
    signed_off_by TEXT
);
CREATE TABLE steps (
    step_id INTEGER PRIMARY KEY AUTOINCREMENT,
    claim_id TEXT NOT NULL REFERENCES claims,
    thread_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);
-- A view is a saved query that looks like a table. claim_view joins a claim with
-- its customer name, decision and payment, so the backend can read everything
-- about a claim with one simple query. LEFT JOIN means "keep the claim even if
-- it has no decision or payment yet".
CREATE VIEW claim_view AS
SELECT
    claims.claim_id, claims.record, claims.status, claims.thread_id,
    claims.attempts, claims.run_id,
    customers.name AS customer_name,
    decisions.decision, decisions.payout, decisions.section, decisions.reason,
    decisions.decided_at,
    payments.amount, payments.paid_at, payments.signed_off_by
FROM claims
JOIN customers USING (customer_id)
LEFT JOIN decisions USING (claim_id)
LEFT JOIN payments USING (claim_id);
"""


def database_path() -> Path:
    """Return the database file from UNDERCOVER_DB, or undercover.db at the root."""
    # The e2e tests set UNDERCOVER_DB so they use their own database and never
    # touch yours.
    return Path(os.getenv("UNDERCOVER_DB", str(ROOT / "undercover.db")))


def connect() -> sqlite3.Connection:
    """Open the database, with rows that can be read by column name."""
    # check_same_thread=False lets a connection opened in one thread be used in
    # another. The web server runs each request in a worker thread, so it needs this.
    connection = sqlite3.connect(database_path(), check_same_thread=False)
    # row_factory makes rows act like dictionaries: row["status"] not row[3].
    connection.row_factory = sqlite3.Row
    return connection


def load(name: str) -> Any:
    """Read one of the JSON files in data/."""
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def split_sections(markdown: str) -> list[tuple[int, str, str]]:
    """Split a document on its numbered "## 3. Title" headings."""
    # re.split with capture groups returns: [text before the first heading,
    # number, title, text, number, title, text, ...]. The slices [1::3], [2::3]
    # and [3::3] pick out every number, every title and every body.
    parts = re.split(r"^## (\d+)\. (.+)$", markdown, flags=re.MULTILINE)
    return [
        (int(number), title, text.strip())
        for number, title, text in zip(
            parts[1::3], parts[2::3], parts[3::3], strict=True
        )
    ]


def seed(path: Path) -> dict[str, int]:
    """Build a fresh database at path from data/ and count what it holds."""
    # Read every input first. Note what is NOT here: the handlers'
    # answer key folder is never read, so the agent can never see it.
    company = load("company.json")
    handlers = load("handlers.json")
    customers = load("customers.json")
    policies = load("policies.json")
    claims = load("claims.json")
    wording = (DATA / "policy_wording.md").read_text(encoding="utf-8")
    manual = (DATA / "claims_manual.md").read_text(encoding="utf-8")
    # Delete any old database so this always starts from a clean slate. This is
    # why re-seeding puts every claim back in the queue.
    path.unlink(missing_ok=True)
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.executescript(SCHEMA)
        connection.execute(
            "INSERT INTO settings VALUES (?, ?)",
            (company["payout_approval_limit"], wording),
        )
        connection.executemany(
            "INSERT INTO handlers VALUES (?, ?, ?, ?)",
            [
                (h["handler_id"], h["name"], h["role"], h["can_approve_over_limit"])
                for h in handlers
            ],
        )
        connection.executemany(
            "INSERT INTO customers VALUES (?, ?, ?)",
            [(c["customer_id"], c["name"], json.dumps(c)) for c in customers],
        )
        connection.executemany(
            "INSERT INTO policies VALUES (?, ?)",
            [(p["policy_id"], json.dumps(p)) for p in policies],
        )
        # Every claim starts as "waiting". The data files call this "open".
        connection.executemany(
            "INSERT INTO claims (claim_id, customer_id, record, status)"
            " VALUES (?, ?, ?, 'waiting')",
            [(c["claim_id"], c["customer_id"], json.dumps(c)) for c in claims],
        )
        # Split the wording and the manual into numbered sections so the agent
        # can look up one section at a time.
        connection.executemany(
            "INSERT INTO sections VALUES (?, ?, ?, ?)",
            [
                (document, number, title, text)
                for document, markdown in (("wording", wording), ("manual", manual))
                for number, title, text in split_sections(markdown)
            ],
        )
    return {
        "claims": len(claims),
        "policies": len(policies),
        "customers": len(customers),
        "handlers": len(handlers),
    }

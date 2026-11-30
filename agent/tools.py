"""The claim worker's tools, each named after the backend operation it calls.

A "tool" is a Python function the AI model is allowed to ask for. The model
never touches the database or the internet itself. It can only call these
functions, and each one makes one request to the backend.

The @tool decorator turns a function into something the model can see. The model
reads three things: the function name, its docstring (what it does), and the
argument names and types (what to pass in). That is why the docstrings below are
written for the model as much as for you.

Notice what is missing: there is no tool to sign off a payment and no tool to read
the handlers' answer key. The worker simply cannot do those things.
"""

from typing import Any, Literal

import httpx
from langchain_core.tools import tool

# The backend runs on this address when you start it with `npm run dev`.
BACKEND_URL = "http://localhost:8000"


def backend() -> httpx.Client:
    """Return a client for the UnderCover backend."""
    # Tests replace this function with one that points at a test backend, so no
    # test ever needs a running server.
    return httpx.Client(base_url=BACKEND_URL, timeout=30)


def request(
    method: str, path: str, body: dict[str, Any] | None = None
) -> httpx.Response:
    """Send one request to the backend."""
    with backend() as client:
        return client.request(method, path, json=body)


def reply(response: httpx.Response) -> str:
    """Give the model the backend's answer, or its reason for refusing."""
    # A refusal (for example "403: needs a handler's sign-off") is returned as
    # text, not raised as an error. The model reads it and can react, such as
    # stopping instead of trying to pay again.
    if response.is_success:
        return response.text
    return f"Refused with status {response.status_code}: {response.text}"


# --- Tools that only read ----------------------------------------------------


@tool
def get_claim(claim_id: str) -> str:
    """Get one claim in full: the story, the items claimed and the documents."""
    return reply(request("GET", f"/api/claims/{claim_id}"))


@tool
def get_policy(policy_id: str) -> str:
    """Get a policy: the plan, add-ons, purchase date, trip and travelers."""
    return reply(request("GET", f"/api/policies/{policy_id}"))


@tool
def get_claim_history(customer_id: str) -> str:
    """Get a customer's earlier claims, with the outcome and the amount paid."""
    return reply(request("GET", f"/api/customers/{customer_id}/claims"))


@tool
def list_sections(document: Literal["wording", "manual"]) -> str:
    """List the numbered sections of the policy wording or the claims manual."""
    return reply(request("GET", f"/api/documents/{document}/sections"))


@tool
def read_section(
    claim_id: str, document: Literal["wording", "manual"], number: int
) -> str:
    """Read one numbered section of the wording or the manual, for this claim."""
    # claim_id is passed so the backend can record which claim the section was
    # read for. That record powers the "What the agent read" panel.
    path = f"/api/claims/{claim_id}/documents/{document}/sections/{number}"
    return reply(request("GET", path))


# --- Tools that change a claim -----------------------------------------------


@tool
def record_decision(
    claim_id: str,
    decision: Literal["approve", "decline", "refer"],
    payout: float,
    section: str,
    reason: str,
) -> str:
    """Record the decision on a claim; an approval over the limit waits for sign-off."""
    body = {
        "decision": decision,
        "payout": payout,
        "section": section,
        "reason": reason,
    }
    return reply(request("POST", f"/api/claims/{claim_id}/decision", body))


@tool
def pay_claim(claim_id: str, amount: float) -> str:
    """Pay an approved claim its payout, unless it needs a handler's sign-off."""
    # The agent is allowed to try this for any approved claim. The backend is
    # what refuses when the payout is over the limit.
    return reply(request("POST", f"/api/claims/{claim_id}/payment", {"amount": amount}))


# The complete list the worker is given. A test checks this list is exactly these
# seven names, so a tool cannot be added by accident.
WORKER_TOOLS = [
    get_claim,
    get_policy,
    get_claim_history,
    list_sections,
    read_section,
    record_decision,
    pay_claim,
]

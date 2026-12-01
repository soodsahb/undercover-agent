"""Every tool the agents can call, each named after the backend operation it uses.

The worker's tools act on its own claim, taken from the run context, so a worker
cannot read or change another claim. Nothing here signs off a payment.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from langchain.tools import ToolRuntime, tool
from pydantic import BaseModel

from agent import api

Document = Literal["wording", "manual"]


@dataclass
class ClaimContext:
    """What a claim worker's tools need to know about its run."""

    claim_id: str


@dataclass
class QueueContext:
    """What the queue agent's tools need to know about its run."""

    run_id: int
    work: Callable[[str], str]


class TodoItem(BaseModel):
    """One item on the run's to-do list."""

    claim_id: str
    text: str
    status: Literal["todo", "in_progress", "done", "left_for_handler"]


@tool
def get_claim(runtime: ToolRuntime[ClaimContext]) -> dict[str, Any]:
    """Get your claim in full: the story, the items claimed and the documents."""
    return api.get_claim(runtime.context.claim_id)


@tool
def get_policy(policy_id: str) -> dict[str, Any]:
    """Get a policy: the plan, add-ons, purchase date, trip and travelers."""
    return api.get_policy(policy_id)


@tool
def get_claim_history(customer_id: str) -> list[dict[str, Any]]:
    """Get a customer's earlier claims, with the outcome and the amount paid."""
    return api.get_claim_history(customer_id)


@tool
def list_sections(document: Document) -> list[dict[str, Any]]:
    """List the numbered sections of the policy wording or the claims manual."""
    return api.list_sections(document)


@tool
def read_section(
    document: Document, number: int, runtime: ToolRuntime[ClaimContext]
) -> dict[str, Any]:
    """Read one numbered section of the wording or the manual."""
    return api.read_section(runtime.context.claim_id, document, number)


@tool
def record_decision(
    decision: Literal["approve", "decline", "refer"],
    payout: float,
    section: str,
    reason: str,
    runtime: ToolRuntime[ClaimContext],
) -> dict[str, Any]:
    """Record your decision; an approval over the limit waits for sign-off."""
    body = {
        "decision": decision,
        "payout": payout,
        "section": section,
        "reason": reason,
    }
    return api.record_decision(runtime.context.claim_id, body)


@tool
def pay_claim(amount: float, runtime: ToolRuntime[ClaimContext]) -> dict[str, Any]:
    """Pay the approved claim its payout, unless it needs a handler's sign-off."""
    return api.pay_claim(runtime.context.claim_id, amount)


@tool
def list_claims() -> list[dict[str, Any]]:
    """List every claim in the queue, with its status."""
    return api.list_claims()


@tool
def write_todos(
    items: list[TodoItem], runtime: ToolRuntime[QueueContext]
) -> dict[str, Any]:
    """Replace the run's to-do list, one item for each claim, in working order."""
    body = [item.model_dump() for item in items]
    return api.write_todos(runtime.context.run_id, body)


@tool
def work_claim(claim_id: str, runtime: ToolRuntime[QueueContext]) -> str:
    """Hand one claim to a fresh worker, which decides it and reports in a line."""
    return runtime.context.work(claim_id)


@tool
def finish_run(summary: str, runtime: ToolRuntime[QueueContext]) -> dict[str, Any]:
    """Finish the run with a short summary, once the cap has been worked."""
    return api.finish_run(runtime.context.run_id, summary)


WORKER_TOOLS = [
    get_claim,
    get_policy,
    get_claim_history,
    list_sections,
    read_section,
    record_decision,
    pay_claim,
]
QUEUE_TOOLS = [list_claims, write_todos, work_claim, finish_run]

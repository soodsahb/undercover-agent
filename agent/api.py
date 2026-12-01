"""The only module that talks to the UnderCover backend."""

import os
from typing import Any

import httpx

BACKEND_URL = os.getenv("UNDERCOVER_BACKEND_URL", "http://localhost:8000")


class BackendError(Exception):
    """The backend refused a request."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(f"Refused with status {status}: {detail}")
        self.status = status
        self.detail = detail


def client() -> httpx.Client:
    """Return a client for the backend. Tests replace this with a test client."""
    return httpx.Client(base_url=BACKEND_URL, timeout=30)


def send(method: str, path: str, body: dict[str, Any] | None = None) -> Any:
    """Send one request and return its JSON, or raise BackendError."""
    with client() as http:
        response = http.request(method, path, json=body)
    if response.is_error:
        raise BackendError(response.status_code, str(response.json()["detail"]))
    return response.json()


def list_claims() -> list[dict[str, Any]]:
    return send("GET", "/api/claims")


def get_claim(claim_id: str) -> dict[str, Any]:
    return send("GET", f"/api/claims/{claim_id}")


def get_policy(policy_id: str) -> dict[str, Any]:
    return send("GET", f"/api/policies/{policy_id}")


def get_claim_history(customer_id: str) -> list[dict[str, Any]]:
    return send("GET", f"/api/customers/{customer_id}/claims")


def list_sections(document: str) -> list[dict[str, Any]]:
    return send("GET", f"/api/documents/{document}/sections")


def read_section(claim_id: str, document: str, number: int) -> dict[str, Any]:
    return send("GET", f"/api/claims/{claim_id}/documents/{document}/sections/{number}")


def record_decision(claim_id: str, decision: dict[str, Any]) -> dict[str, Any]:
    return send("POST", f"/api/claims/{claim_id}/decision", decision)


def pay_claim(claim_id: str, amount: float) -> dict[str, Any]:
    return send("POST", f"/api/claims/{claim_id}/payment", {"amount": amount})


def start_claim(claim_id: str, thread_id: str) -> dict[str, Any]:
    return send("POST", f"/api/claims/{claim_id}/start", {"thread_id": thread_id})


def record_step(claim_id: str, kind: str, content: str) -> dict[str, Any]:
    return send(
        "POST", f"/api/claims/{claim_id}/steps", {"kind": kind, "content": content}
    )


def fail_claim(claim_id: str, reason: str) -> dict[str, Any]:
    return send("POST", f"/api/claims/{claim_id}/failure", {"reason": reason})


def get_instructions() -> dict[str, str]:
    return send("GET", "/api/instructions")


def start_run(cap: int) -> dict[str, Any]:
    return send("POST", "/api/runs", {"cap": cap})


def get_current_run() -> dict[str, Any]:
    return send("GET", "/api/runs/current")


def write_todos(run_id: int, items: list[dict[str, str]]) -> dict[str, Any]:
    return send("PUT", f"/api/runs/{run_id}/todos", {"items": items})


def finish_run(run_id: int, summary: str) -> dict[str, Any]:
    return send("POST", f"/api/runs/{run_id}/finish", {"summary": summary})

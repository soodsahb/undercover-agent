"""The queue agent: plans the run, hands each claim to a worker and finishes."""

import uuid
from collections.abc import Callable
from typing import Literal

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool, tool
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel

from agent.main import call_backend, model, run
from agent.tools import reply, request


class TodoItem(BaseModel):
    claim_id: str
    text: str
    status: Literal["todo", "in_progress", "done", "left_for_handler"]


def queue_tools(
    run_id: int, worker_model: Callable[[], BaseChatModel | None]
) -> list[BaseTool]:
    """Build the queue agent's tools for one run, each named after what it does."""

    @tool
    def list_claims() -> str:
        """List every claim in the queue, with its status."""
        return reply(request("GET", "/api/claims"))

    @tool
    def write_todos(items: list[TodoItem]) -> str:
        """Replace the run's to-do list, one item for each claim, in working order."""
        body = {"items": [item.model_dump() for item in items]}
        return reply(request("PUT", f"/api/runs/{run_id}/todos", body))

    @tool
    def work_claim(claim_id: str) -> str:
        """Hand one claim to a fresh worker, which decides it and reports in a line."""
        return run(claim_id, str(uuid.uuid4()), worker_model())

    @tool
    def finish_run(summary: str) -> str:
        """Finish the run with a short summary, once the cap has been worked."""
        body = {"summary": summary}
        return reply(request("POST", f"/api/runs/{run_id}/finish", body))

    return [list_claims, write_todos, work_claim, finish_run]


def work_queue(
    cap: int | None = None,
    llm: BaseChatModel | None = None,
    worker_model: Callable[[], BaseChatModel | None] = lambda: None,
) -> None:
    """Work the waiting claims, at most cap of them, in one run of the queue agent."""
    claims = call_backend("GET", "/api/claims")
    run_info = call_backend("POST", "/api/runs", {"cap": cap or len(claims)})
    run_id = run_info["run_id"]
    if run_info["waiting_at_start"] == 0:
        call_backend(
            "POST", f"/api/runs/{run_id}/finish", {"summary": "No claims were waiting."}
        )
        print("Worked 0 claims: none waiting")
        return
    instructions = call_backend("GET", "/api/instructions")["queue"]
    agent = create_agent(
        llm or model(),
        tools=queue_tools(run_id, worker_model),
        system_prompt=instructions,
        checkpointer=InMemorySaver(),
    )
    task = (
        f"Run {run_id}. Work at most {run_info['cap']} of the "
        f"{run_info['waiting_at_start']} waiting claims."
    )
    states = agent.stream(
        {"messages": [{"role": "user", "content": task}]},
        config={
            "configurable": {"thread_id": f"run-{run_id}"},
            "recursion_limit": 40 + 12 * run_info["cap"],
        },
        stream_mode="values",
    )
    seen = 0
    for state in states:
        for message in state["messages"][seen:]:
            if isinstance(message, ToolMessage) and message.name == "work_claim":
                print(message.text, flush=True)
        seen = len(state["messages"])
    summary = call_backend("GET", "/api/runs/current")["summary"]
    print(summary or "The run ended without finishing.")

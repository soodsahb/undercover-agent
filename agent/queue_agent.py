"""The queue agent: plans the run, hands each claim to a worker and finishes.

This is the "manager" agent. It never decides a claim. It:
  1. looks at the queue,
  2. writes a to-do list (which the dashboard shows),
  3. hands each claim to a fresh claim worker, one at a time,
  4. ticks items off the list as workers report back,
  5. checks it has not missed a claim, and finishes with a summary.

Read this file in this order:
  TodoItem      the shape of one to-do item
  queue_tools   the four tools the manager is allowed to use
  work_queue    starts a run and runs the manager (this is what the command calls)
"""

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
    """One to-do item. The model fills this in when it calls write_todos."""

    claim_id: str
    text: str
    status: Literal["todo", "in_progress", "done", "left_for_handler"]


def queue_tools(
    run_id: int, worker_model: Callable[[], BaseChatModel | None]
) -> list[BaseTool]:
    """Build the queue agent's tools for one run, each named after what it does."""
    # The tools are defined inside this function so that they can use run_id and
    # worker_model without the model having to pass them. The model never needs to
    # know its own run number.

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
        # run() builds a brand new worker agent with an empty history. All the
        # worker's detail goes onto the claim's own step list. The manager only
        # ever sees the one-line report that run() returns, so its own memory
        # stays small however long the run is.
        return run(claim_id, str(uuid.uuid4()), worker_model())

    @tool
    def finish_run(summary: str) -> str:
        """Finish the run with a short summary, once the cap has been worked."""
        # The backend refuses this (with a message) if claims were missed.
        body = {"summary": summary}
        return reply(request("POST", f"/api/runs/{run_id}/finish", body))

    return [list_claims, write_todos, work_claim, finish_run]


def work_queue(
    cap: int | None = None,
    llm: BaseChatModel | None = None,
    worker_model: Callable[[], BaseChatModel | None] = lambda: None,
) -> None:
    """Work the waiting claims, at most cap of them, in one run of the queue agent."""
    # llm and worker_model are for tests: they let a test supply scripted fake
    # models instead of the real one. When they are left out, the real DeepSeek
    # model is used.
    claims = call_backend("GET", "/api/claims")
    # Start a run. With no --cap we pass the size of the whole queue, which means
    # "no limit". The backend also rescues any claim stuck "in progress" from an
    # earlier run that was killed.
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
    # The first message the manager sees: which run it is and how many to work.
    task = (
        f"Run {run_id}. Work at most {run_info['cap']} of the "
        f"{run_info['waiting_at_start']} waiting claims."
    )
    states = agent.stream(
        {"messages": [{"role": "user", "content": task}]},
        config={
            "configurable": {"thread_id": f"run-{run_id}"},
            # The most steps allowed. Each claim needs about a dozen steps for
            # the manager (plan, hand over, tick off), so this grows with the cap.
            "recursion_limit": 40 + 12 * run_info["cap"],
        },
        stream_mode="values",
    )
    # Print a line each time a worker reports back, so you can follow the run in
    # the terminal. `seen` remembers how many messages we have already looked at.
    seen = 0
    for state in states:
        for message in state["messages"][seen:]:
            if isinstance(message, ToolMessage) and message.name == "work_claim":
                print(message.text, flush=True)
        seen = len(state["messages"])
    # The summary the manager wrote with finish_run is stored on the run. If it
    # is empty, the manager stopped without finishing and we say so.
    summary = call_backend("GET", "/api/runs/current")["summary"]
    print(summary or "The run ended without finishing.")

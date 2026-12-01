"""The harness: the model, the agent loop, step recording and failure recovery.

It knows nothing about claims beyond the order of the calls. What the agents may
do is in `tools.py` and what they are asked to achieve is in their instructions.
"""

import json
import os
import uuid
from collections.abc import Callable, Iterator
from typing import Any

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain.agents.middleware import wrap_tool_call
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AnyMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import SecretStr

from agent import api
from agent.tools import (
    QUEUE_TOOLS,
    WORKER_TOOLS,
    ClaimContext,
    QueueContext,
)

load_dotenv(override=True)

DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-flash"
WORKER_STEP_LIMIT = 100
QUEUE_STEPS_PER_CLAIM = 12

FAILED = {
    "waiting": "back in the queue to be tried again",
    "left_for_handler": "left for a handler",
}


def model() -> ChatOpenAI:
    """Return the model named in MODEL_NAME, or DeepSeek Flash by default."""
    name = os.getenv("MODEL_NAME")
    return ChatOpenAI(
        model=name or DEFAULT_MODEL,
        base_url=DEEPSEEK_BASE_URL,
        api_key=SecretStr(os.environ["DEEPSEEK_API_KEY"]),
        reasoning_effort=None if name else "low",
        timeout=120,
        max_retries=5,
    )


@wrap_tool_call
def refusals_as_results(request: Any, handler: Callable[[Any], Any]) -> Any:
    """Give the model a refusal from the backend as the tool's result.

    Any other error propagates, so the claim is failed and retried.
    """
    try:
        return handler(request)
    except api.BackendError as refusal:
        call = request.tool_call
        return ToolMessage(str(refusal), tool_call_id=call["id"], name=call["name"])


def messages(
    agent: Any,
    context: ClaimContext | QueueContext,
    task: str,
    thread_id: str,
    step_limit: int,
) -> Iterator[AnyMessage]:
    """Run an agent on a task and yield each message it produces."""
    updates = agent.stream(
        {"messages": [{"role": "user", "content": task}]},
        config={
            "configurable": {"thread_id": thread_id},
            "recursion_limit": step_limit,
        },
        context=context,
        stream_mode="updates",
    )
    for update in updates:
        for node in update.values():
            yield from node["messages"]


def build_agent(
    llm: BaseChatModel | None, tools: list[Any], context: type, instructions: str
) -> Any:
    """Build an agent with its tools, instructions and run context type."""
    return create_agent(
        llm or model(),
        tools=tools,
        system_prompt=instructions,
        middleware=[refusals_as_results],
        context_schema=context,
        checkpointer=InMemorySaver(),
    )


def steps(message: AnyMessage) -> list[tuple[str, str]]:
    """Describe a message as steps for the dashboard: its kind and its content."""
    if isinstance(message, ToolMessage):
        return [("tool_result", f"{message.name}: {message.text}")]
    found = []
    if message.text:
        found.append(("message", message.text))
    if isinstance(message, AIMessage):
        for call in message.tool_calls:
            args = ", ".join(f"{k}={json.dumps(v)}" for k, v in call["args"].items())
            found.append(("tool_call", f"{call['name']}({args})"))
    return found


def work(claim_id: str, thread_id: str, llm: BaseChatModel | None) -> str:
    """Work a started claim with a fresh agent, recording each step on the claim."""
    agent = build_agent(
        llm, WORKER_TOOLS, ClaimContext, api.get_instructions()["claim"]
    )
    report = ""
    for message in messages(
        agent, ClaimContext(claim_id), f"Claim {claim_id}", thread_id, WORKER_STEP_LIMIT
    ):
        for kind, content in steps(message):
            api.record_step(claim_id, kind, content)
        report = message.text
    return report


def run(claim_id: str, thread_id: str, llm: BaseChatModel | None = None) -> str:
    """Work one claim with a fresh worker and return its one-line report.

    A failure never escapes: the backend takes the claim out of progress and the
    report says where it went.
    """
    try:
        api.start_claim(claim_id, thread_id)
    except api.BackendError as refusal:
        return f"{claim_id} not started: {refusal.detail}"
    try:
        return work(claim_id, thread_id, llm)
    except Exception as error:  # one bad claim must not stop the run
        reason = f"{type(error).__name__}: {error}"
        claim = api.fail_claim(claim_id, reason)
        where = FAILED.get(claim["status"], "decided, so the decision stands")
        return f"{claim_id} failed ({reason}); {where}"


def work_queue(
    cap: int | None = None,
    llm: BaseChatModel | None = None,
    worker_llm: Callable[[], BaseChatModel | None] = lambda: None,
) -> None:
    """Run the queue agent over the waiting claims, at most cap of them.

    The two model arguments let tests supply scripted models.
    """
    started = api.start_run(cap or len(api.list_claims()))
    run_id = started["run_id"]
    if started["waiting_at_start"] == 0:
        api.finish_run(run_id, "No claims were waiting.")
        print("Worked 0 claims: none waiting")
        return
    context = QueueContext(
        run_id, lambda claim_id: run(claim_id, str(uuid.uuid4()), worker_llm())
    )
    task = (
        f"Run {run_id}. Work at most {started['cap']} of the "
        f"{started['waiting_at_start']} waiting claims."
    )
    agent = build_agent(llm, QUEUE_TOOLS, QueueContext, api.get_instructions()["queue"])
    step_limit = 40 + QUEUE_STEPS_PER_CLAIM * started["cap"]
    for message in messages(agent, context, task, f"run-{run_id}", step_limit):
        if isinstance(message, ToolMessage) and message.name == "work_claim":
            print(message.text, flush=True)
    print(api.get_current_run()["summary"] or "The run ended without finishing.")

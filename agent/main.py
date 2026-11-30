"""The UnderCover Agent."""

import json
import os
import uuid
from collections import Counter
from typing import Any

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AnyMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import SecretStr

from agent.tools import WORKER_TOOLS, request

load_dotenv(override=True)

DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-flash"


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


class BackendError(Exception):
    """The backend refused a request the agent's run depends on."""


def call_backend(method: str, path: str, body: dict[str, Any] | None = None) -> Any:
    """Call the backend and return its JSON, raising if it refuses."""
    response = request(method, path, body)
    if response.is_error:
        raise BackendError(f"{response.status_code}: {response.json()['detail']}")
    return response.json()


def steps(message: AnyMessage) -> list[tuple[str, str]]:
    """Turn one message from the agent's run into steps for the dashboard."""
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
    """Work one started claim with a fresh agent, recording each step."""
    instructions = call_backend("GET", "/api/instructions")["claim"]
    agent = create_agent(
        llm or model(),
        tools=WORKER_TOOLS,
        system_prompt=instructions,
        checkpointer=InMemorySaver(),
    )
    states = agent.stream(
        {"messages": [{"role": "user", "content": f"Claim {claim_id}"}]},
        config={"configurable": {"thread_id": thread_id}, "recursion_limit": 100},
        stream_mode="values",
    )
    messages = next(states)["messages"]
    for state in states:
        for message in state["messages"][len(messages) :]:
            for kind, content in steps(message):
                call_backend(
                    "POST",
                    f"/api/claims/{claim_id}/steps",
                    {"kind": kind, "content": content},
                )
        messages = state["messages"]
    return messages[-1].text


FAILED = {
    "waiting": "back in the queue to be tried again",
    "left_for_handler": "left for a handler",
}


def run(claim_id: str, thread_id: str, llm: BaseChatModel | None = None) -> str:
    """Work one claim with a fresh worker and return its one-line report.

    A failure never escapes: the backend takes the claim out of progress and the
    report says where it went.
    """
    started = request("POST", f"/api/claims/{claim_id}/start", {"thread_id": thread_id})
    if started.is_error:
        return f"{claim_id} not started: {started.json()['detail']}"
    try:
        return work(claim_id, thread_id, llm)
    except Exception as error:  # a bad claim must not stop the run
        reason = f"{type(error).__name__}: {error}"
        claim = call_backend(
            "POST", f"/api/claims/{claim_id}/failure", {"reason": reason}
        )
        where = FAILED.get(claim["status"], "decided, so the decision stands")
        return f"{claim_id} failed ({reason}); {where}"


def work_queue() -> None:
    """Work every waiting claim in queue order, printing each decision and a count."""
    outcomes: Counter[str] = Counter()
    for claim in call_backend("GET", "/api/claims"):
        if claim["status"] != "waiting":
            continue
        claim_id = claim["claim_id"]
        try:
            run(claim_id, str(uuid.uuid4()))
        except Exception as error:  # one failed claim shouldn't stop the queue
            print(f"{claim_id}  failed: {error}", flush=True)
            outcomes["failed"] += 1
            continue
        decision = call_backend("GET", f"/api/claims/{claim_id}")["decision"]
        if decision is None:
            print(f"{claim_id}  undecided", flush=True)
            outcomes["undecided"] += 1
        else:
            outcome = decision["decision"]
            print(f"{claim_id}  {outcome}  ${decision['payout']:,.2f}", flush=True)
            outcomes[outcome] += 1
    counts = ", ".join(f"{outcomes[name]} {name}" for name in sorted(outcomes))
    print(f"Worked {outcomes.total()} claims: {counts or 'none waiting'}")

"""The claim worker: one fresh agent that decides one claim.

The UnderCover Agent has two parts:
  - the queue agent (queue_agent.py) plans a whole run and hands out claims;
  - the claim worker (this file) works a single claim from a clean start.

An "agent" here is a language model that can call tools in a loop: it reads
something, decides what to do next, calls a tool, reads the result, and repeats
until it has an answer. LangChain's create_agent builds that loop for us.

Read this file in this order:
  model()          which AI model we talk to
  call_backend()   how we talk to the backend
  steps()          how a message becomes a line in the dashboard's step list
  work()           the actual agent loop for one claim
  run()            work() plus the safety net for failures
"""

import json
import os
from typing import Any

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AnyMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import SecretStr

from agent.tools import WORKER_TOOLS, request

# Reads the .env file in the repo root, so DEEPSEEK_API_KEY becomes available.
# override=True means a value in .env wins over one already in the environment.
load_dotenv(override=True)

# DeepSeek offers an OpenAI-compatible API, which is why we can use the
# ChatOpenAI class from langchain_openai and just point it at DeepSeek's URL.
DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-flash"


def model() -> ChatOpenAI:
    """Return the model named in MODEL_NAME, or DeepSeek Flash by default."""
    name = os.getenv("MODEL_NAME")
    return ChatOpenAI(
        model=name or DEFAULT_MODEL,
        base_url=DEEPSEEK_BASE_URL,
        # SecretStr stops the key being printed by accident in logs.
        api_key=SecretStr(os.environ["DEEPSEEK_API_KEY"]),
        # "Low" reasoning makes the model think less before answering: faster
        # and cheaper. We only set it for the default model.
        reasoning_effort=None if name else "low",
        # If the model provider does not answer in 2 minutes, give up on that
        # call. On a provider error the client retries up to 5 times by itself,
        # so a brief outage does not cost a claim one of its two attempts.
        timeout=120,
        max_retries=5,
    )


class BackendError(Exception):
    """The backend refused a request the agent's run depends on."""


def call_backend(method: str, path: str, body: dict[str, Any] | None = None) -> Any:
    """Call the backend and return its JSON, raising if it refuses."""
    # This is for the harness's own calls (starting a claim, recording steps).
    # The agent's tools use tools.reply() instead, which hands a refusal to the
    # model as text so it can react, rather than raising an error.
    response = request(method, path, body)
    if response.is_error:
        raise BackendError(f"{response.status_code}: {response.json()['detail']}")
    return response.json()


def steps(message: AnyMessage) -> list[tuple[str, str]]:
    """Turn one message from the agent's run into steps for the dashboard."""
    # A run is a list of messages. Three kinds matter here:
    #   ToolMessage: the result of a tool the agent called.
    #   AIMessage with text: something the model said.
    #   AIMessage with tool_calls: the tools the model asked to run.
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
    # The instructions come from the backend, so the text the agent follows is
    # exactly the text the dashboard shows on the Instructions page.
    instructions = call_backend("GET", "/api/instructions")["claim"]
    # A brand new agent for every claim. It starts with no memory of any earlier
    # claim, which keeps each claim focused and keeps the cost per step flat.
    agent = create_agent(
        llm or model(),
        tools=WORKER_TOOLS,
        system_prompt=instructions,
        checkpointer=InMemorySaver(),
    )
    # stream_mode="values" gives us the full message list after every step of
    # the loop. recursion_limit is the most steps allowed; 100 is plenty for the
    # dozen or so tool calls a claim needs.
    states = agent.stream(
        {"messages": [{"role": "user", "content": f"Claim {claim_id}"}]},
        config={"configurable": {"thread_id": thread_id}, "recursion_limit": 100},
        stream_mode="values",
    )
    # The first state is just our own message, so skip it. After that, each new
    # state has extra messages at the end. We post only those new ones to the
    # backend, which is how the dashboard shows the agent working live.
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


# Where a claim ended up after a failure, in words for the queue agent.
FAILED = {
    "waiting": "back in the queue to be tried again",
    "left_for_handler": "left for a handler",
}


def run(claim_id: str, thread_id: str, llm: BaseChatModel | None = None) -> str:
    """Work one claim with a fresh worker and return its one-line report.

    A failure never escapes: the backend takes the claim out of progress and the
    report says where it went.
    """
    # Step 1: mark the claim "in progress". If that is refused (for example the
    # claim was already worked), report it and stop. Nothing needs undoing.
    started = request("POST", f"/api/claims/{claim_id}/start", {"thread_id": thread_id})
    if started.is_error:
        return f"{claim_id} not started: {started.json()['detail']}"
    # Step 2: do the work. Any error at all (a timeout, a provider error, a bug)
    # is caught here and reported to the backend, which puts the claim back in
    # the queue or leaves it for a handler. So one bad claim never stops a run.
    try:
        return work(claim_id, thread_id, llm)
    except Exception as error:  # a bad claim must not stop the run
        reason = f"{type(error).__name__}: {error}"
        claim = call_backend(
            "POST", f"/api/claims/{claim_id}/failure", {"reason": reason}
        )
        where = FAILED.get(claim["status"], "decided, so the decision stands")
        return f"{claim_id} failed ({reason}); {where}"

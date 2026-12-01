"""Tests for the claim worker. A scripted fake model (StubModel) plays the part of
the AI: it makes the tool calls we tell it to, so we can check what the worker
does without ever calling a real model. Also tests failure handling.
"""

import uuid
from typing import cast

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, BaseMessage, SystemMessage, ToolMessage
from pydantic import SecretStr

from agent import __main__ as cli
from agent import harness
from agent.tools import QUEUE_TOOLS, WORKER_TOOLS


class StubModel(GenericFakeChatModel):
    """A chat model that gives scripted replies and keeps the prompts it was sent."""

    prompts: list[list[BaseMessage]] = []

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.prompts.append(messages)
        return super()._generate(messages, stop, run_manager, **kwargs)


def call(name, text="", **args):
    return AIMessage(
        content=text,
        tool_calls=[{"name": name, "args": args, "id": f"call-{uuid.uuid4().hex}"}],
    )


def script(claim_id, policy_id, customer_id, decision, payout, *extra):
    return StubModel(
        messages=iter(
            [
                call("get_claim"),
                call("get_policy", policy_id=policy_id),
                call("get_claim_history", customer_id=customer_id),
                call(
                    "record_decision",
                    decision=decision,
                    payout=payout,
                    section="Section 3, Trip Delay",
                    reason="The delay was covered.",
                ),
                *extra,
                AIMessage(content=f"Decision: {decision}."),
            ]
        )
    )


def test_tools_are_named_after_backend_operations(client):
    operations = {
        operation["operationId"]
        for path in client.get("/openapi.json").json()["paths"].values()
        for operation in path.values()
    }
    assert [t.name for t in WORKER_TOOLS] == [
        "get_claim",
        "get_policy",
        "get_claim_history",
        "list_sections",
        "read_section",
        "record_decision",
        "pay_claim",
    ]
    assert [t.name for t in QUEUE_TOOLS] == [
        "list_claims",
        "write_todos",
        "work_claim",
        "finish_run",
    ]
    assert {t.name for t in [*WORKER_TOOLS, *QUEUE_TOOLS]} - {
        "work_claim"
    } <= operations


def test_the_model_is_not_asked_for_what_the_run_already_knows():
    arguments = {t.name: set(t.args) for t in WORKER_TOOLS}
    assert arguments["get_claim"] == set()
    assert arguments["pay_claim"] == {"amount"}
    assert arguments["read_section"] == {"document", "number"}
    assert "runtime" not in arguments["record_decision"]
    assert "claim_id" not in arguments["record_decision"]


def test_get_instructions(client):
    instructions = client.get("/api/instructions").json()
    assert instructions["claim"].startswith("# UnderCover Agent: working one claim")
    assert instructions["queue"].startswith("# UnderCover Agent: running the queue")


def test_run_approves_and_pays_within_the_limit(client):
    stub = script(
        "CLM-1001",
        "POL-2001",
        "CUS-3001",
        "approve",
        420.0,
        call("pay_claim", text="Paying now.", amount=420.0),
    )
    assert harness.run("CLM-1001", "thread-1", stub) == "Decision: approve."

    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "decided"
    assert claim["thread_id"] == "thread-1"
    assert claim["decision"]["payout"] == 420.0
    assert claim["payment"]["amount"] == 420.0

    steps = client.get("/api/claims/CLM-1001/steps").json()
    assert [s["kind"] for s in steps] == [
        *(["tool_call", "tool_result"] * 4),
        "message",
        "tool_call",
        "tool_result",
        "message",
    ]
    assert steps[0]["content"] == "get_claim()"
    assert steps[1]["content"].startswith('get_claim: {"claim_id": "CLM-1001"')
    assert steps[8]["content"] == "Paying now."
    assert steps[9]["content"] == "pay_claim(amount=420.0)"
    assert steps[-1]["content"] == "Decision: approve."
    assert {s["thread_id"] for s in steps} == {"thread-1"}


def test_run_uses_the_instructions_from_the_backend(client):
    stub = script("CLM-1003", "POL-2003", "CUS-3003", "refer", 0)
    harness.run("CLM-1003", "thread-1", stub)
    system = stub.prompts[0][0]
    assert isinstance(system, SystemMessage)
    assert system.content == client.get("/api/instructions").json()["claim"]
    assert "How we work out your payment" not in system.content


def test_payment_over_the_limit_is_refused(client):
    stub = script(
        "CLM-1002",
        "POL-2002",
        "CUS-3002",
        "approve",
        1350.0,
        call("pay_claim", amount=1350.0),
    )
    harness.run("CLM-1002", "thread-2", stub)

    refusal = stub.prompts[-1][-1]
    assert isinstance(refusal, ToolMessage)
    assert "needs a handler's sign-off" in refusal.text
    assert refusal.text.startswith("Refused with status 403")

    claim = client.get("/api/claims/CLM-1002").json()
    assert claim["status"] == "waiting_for_sign_off"
    assert claim["payment"] is None


@pytest.mark.parametrize("decision", ["decline", "refer"])
def test_run_declines_and_refers(client, decision):
    harness.run(
        "CLM-1003", "thread-3", script("CLM-1003", "POL-2003", "CUS-3003", decision, 0)
    )
    claim = client.get("/api/claims/CLM-1003").json()
    assert claim["status"] == "decided"
    assert claim["decision"]["decision"] == decision
    assert claim["payment"] is None


def test_run_needs_a_waiting_claim():
    harness.run(
        "CLM-1003", "thread-3", script("CLM-1003", "POL-2003", "CUS-3003", "refer", 0)
    )
    report = harness.run("CLM-1003", "thread-4", StubModel(messages=iter([])))
    assert report == "CLM-1003 not started: Claim CLM-1003 is not waiting"


def test_the_worker_looks_up_sections_and_the_claim_records_them(client):
    stub = StubModel(
        messages=iter(
            [
                call("get_claim"),
                call("list_sections", document="manual"),
                call("read_section", document="manual", number=9),
                call("read_section", document="wording", number=3),
                call(
                    "record_decision",
                    decision="refer",
                    payout=0,
                    section="Manual section 9, Repeat claims",
                    reason="A third claim in 12 months.",
                ),
                AIMessage(content="CLM-1001 refer $0.00"),
            ]
        )
    )
    assert harness.run("CLM-1001", "t1", stub) == "CLM-1001 refer $0.00"
    claim = client.get("/api/claims/CLM-1001").json()
    assert [(r["document"], r["number"]) for r in claim["sections_read"]] == [
        ("manual", 9),
        ("wording", 3),
    ]
    steps = client.get("/api/claims/CLM-1001/steps").json()
    contents = [s["content"] for s in steps]
    assert 'list_sections(document="manual")' in contents
    assert all(len(c) < 5000 for c in contents)
    assert not any("Repeat claims" in c and "third claim" in c for c in contents[:2])


def test_two_workers_share_no_messages(client):
    first = script("CLM-1001", "POL-2001", "CUS-3001", "refer", 0)
    second = script("CLM-1002", "POL-2002", "CUS-3002", "refer", 0)
    harness.run("CLM-1001", "t1", first)
    harness.run("CLM-1002", "t2", second)
    assert len(second.prompts[0]) == 2
    assert all("CLM-1001" not in str(m.content) for m in second.prompts[0])


class Failing(StubModel):
    """A model that breaks after its scripted replies run out."""

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        raise TimeoutError("the provider timed out")


def test_a_failed_claim_goes_back_and_fails_twice_is_left_for_a_handler(client):
    report = harness.run("CLM-1001", "t1", Failing(messages=iter([])))
    assert report == (
        "CLM-1001 failed (TimeoutError: the provider timed out);"
        " back in the queue to be tried again"
    )
    claim = client.get("/api/claims/CLM-1001").json()
    assert (claim["status"], claim["attempts"]) == ("waiting", 1)
    assert harness.run("CLM-1001", "t2", Failing(messages=iter([]))).endswith(
        "left for a handler"
    )
    assert client.get("/api/claims/CLM-1001").json()["status"] == "left_for_handler"
    steps = client.get("/api/claims/CLM-1001/steps").json()
    assert [s["kind"] for s in steps] == ["failure", "failure"]


def test_a_failure_after_the_decision_keeps_it_and_never_decides_twice(client):
    class BreaksAfterDeciding(StubModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            if any(isinstance(m, ToolMessage) for m in messages):
                raise TimeoutError("too slow")
            return super()._generate(messages, stop, run_manager, **kwargs)

    decide_reply = call(
        "record_decision",
        decision="approve",
        payout=420.0,
        section="Wording section 3, Trip Delay",
        reason="Covered.",
    )
    report = harness.run(
        "CLM-1001", "t1", BreaksAfterDeciding(messages=iter([decide_reply]))
    )
    assert "left for a handler" in report
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "left_for_handler"
    assert claim["decision"]["payout"] == 420.0
    assert claim["payment"] is None
    assert harness.run("CLM-1001", "t2", Failing(messages=iter([]))).startswith(
        "CLM-1001 not started"
    )


def test_command_line(monkeypatch, capsys):
    runs = []
    monkeypatch.setattr(
        cli,
        "run",
        lambda claim_id, thread_id: runs.append((claim_id, thread_id)) or "Done.",
    )
    cli.main(["CLM-1001"])
    assert capsys.readouterr().out == "Done.\n"
    assert runs[0][0] == "CLM-1001"
    assert len(runs[0][1]) == 36


def test_model_name(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.delenv("MODEL_NAME", raising=False)
    default = harness.model()
    assert default.model_name == "deepseek-flash"
    assert default.openai_api_base == "https://api.deepseek.com"
    api_key = cast(SecretStr, default.openai_api_key)
    assert api_key.get_secret_value() == "test-key"
    assert default.reasoning_effort == "low"
    monkeypatch.setenv("MODEL_NAME", "deepseek-v4-pro")
    assert harness.model().model_name == "deepseek-v4-pro"

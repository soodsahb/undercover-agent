"""Tests for the queue agent. Fake models play both the manager and the workers,
so we can check the to-do list, the cap, retries, claims left for a handler, and
the check for missed claims.
"""

import sqlite3
from contextlib import closing

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from agent import __main__ as cli
from agent import queue_agent
from agent.tests.test_agent import Failing, StubModel, call, script

CLAIMS = {
    "CLM-1001": ("POL-2001", "CUS-3001"),
    "CLM-1002": ("POL-2002", "CUS-3002"),
    "CLM-1003": ("POL-2003", "CUS-3003"),
}


@pytest.fixture
def leave_waiting(database):
    """Leave only the named claims waiting and mark the rest decided."""

    def leave(*claim_ids):
        with closing(sqlite3.connect(database)) as db, db:
            db.execute("UPDATE claims SET status = 'decided'")
            db.executemany(
                "UPDATE claims SET status = 'waiting' WHERE claim_id = ?",
                [(claim_id,) for claim_id in claim_ids],
            )

    return leave


def worker(claim_id, decision="refer", payout: float = 0, *extra):
    policy, customer = CLAIMS[claim_id]
    return script(claim_id, policy, customer, decision, payout, *extra)


def item(claim_id, status="todo"):
    return {"claim_id": claim_id, "text": f"Decide {claim_id}", "status": status}


def todos(*items):
    return call("write_todos", items=list(items))


def queue_stub(*replies):
    return StubModel(messages=iter([*replies, AIMessage(content="Run finished.")]))


def workers(*stubs):
    queue = list(stubs)
    return lambda: queue.pop(0)


def statuses(client):
    return {c["claim_id"]: c["status"] for c in client.get("/api/claims").json()}


def tool_texts(stub, name=None):
    return [
        m.text
        for prompt in stub.prompts
        for m in prompt
        if isinstance(m, ToolMessage) and (name is None or m.name == name)
    ]


def test_the_queue_agent_has_only_its_four_tools():
    names = [t.name for t in queue_agent.queue_tools(1, lambda: None)]
    assert names == ["list_claims", "write_todos", "work_claim", "finish_run"]


def test_the_to_do_list_follows_the_order_the_agent_chooses(
    client, leave_waiting, capsys
):
    leave_waiting("CLM-1001", "CLM-1002", "CLM-1003")
    order = ["CLM-1003", "CLM-1001", "CLM-1002"]
    replies = [call("list_claims"), todos(*[item(c) for c in order])]
    for index, claim_id in enumerate(order):
        marks = ["done"] * index + ["in_progress"] + ["todo"] * (2 - index)
        replies += [
            todos(*[item(c, s) for c, s in zip(order, marks, strict=True)]),
            call("work_claim", claim_id=claim_id),
        ]
    replies += [
        todos(*[item(c, "done") for c in order]),
        call("finish_run", summary="Worked 3 claims, all referred."),
    ]
    seen = []
    stubs = [worker(c) for c in order]

    def next_worker():
        current = client.get("/api/runs/current").json()["todos"]
        seen.append([t["status"] for t in current])
        return stubs.pop(0)

    queue_agent.work_queue(None, queue_stub(*replies), next_worker)

    assert seen[0] == ["in_progress", "todo", "todo"]
    assert seen[2] == ["done", "done", "in_progress"]
    run = client.get("/api/runs/current").json()
    assert [t["claim_id"] for t in run["todos"]] == order
    assert {t["status"] for t in run["todos"]} == {"done"}
    assert run["summary"] == "Worked 3 claims, all referred."
    assert set(statuses(client).values()) == {"decided"}
    lines = capsys.readouterr().out.splitlines()
    assert lines[:3] == ["Decision: refer."] * 3
    assert lines[-1] == "Worked 3 claims, all referred."


def test_a_cap_leaves_the_rest_waiting(client, leave_waiting):
    leave_waiting("CLM-1001", "CLM-1002", "CLM-1003")
    replies = [
        call("work_claim", claim_id="CLM-1001"),
        call("work_claim", claim_id="CLM-1002"),
        call("finish_run", summary="Two done."),
    ]
    stubs = workers(worker("CLM-1001"), worker("CLM-1002"))
    queue_agent.work_queue(2, queue_stub(*replies), stubs)
    assert statuses(client)["CLM-1003"] == "waiting"
    assert client.get("/api/runs/current").json()["cap"] == 2


def test_a_failed_claim_does_not_stop_the_run_and_is_tried_again(
    client, leave_waiting, capsys
):
    leave_waiting("CLM-1001", "CLM-1002")
    replies = [
        call("work_claim", claim_id="CLM-1001"),
        call("work_claim", claim_id="CLM-1002"),
        call("work_claim", claim_id="CLM-1001"),
        call("finish_run", summary="One retry."),
    ]
    stubs = workers(
        Failing(messages=iter([])), worker("CLM-1002"), worker("CLM-1001", "decline")
    )
    queue_agent.work_queue(None, queue_stub(*replies), stubs)
    claims = {c["claim_id"]: c for c in client.get("/api/claims").json()}
    assert claims["CLM-1001"]["status"] == "decided"
    assert claims["CLM-1002"]["status"] == "decided"
    detail = client.get("/api/claims/CLM-1001").json()
    assert detail["decision"]["decision"] == "decline"
    assert detail["attempts"] == 1
    assert "back in the queue to be tried again" in capsys.readouterr().out


def test_a_claim_that_fails_twice_is_left_for_a_handler(client, leave_waiting):
    leave_waiting("CLM-1001")
    replies = [
        call("work_claim", claim_id="CLM-1001"),
        call("work_claim", claim_id="CLM-1001"),
        todos(item("CLM-1001", "left_for_handler")),
        call("finish_run", summary="One left for a handler."),
    ]
    stubs = workers(Failing(messages=iter([])), Failing(messages=iter([])))
    queue_agent.work_queue(None, queue_stub(*replies), stubs)
    assert statuses(client)["CLM-1001"] == "left_for_handler"
    run = client.get("/api/runs/current").json()
    assert run["todos"][0]["status"] == "left_for_handler"
    assert run["summary"] == "One left for a handler."


def test_finishing_early_is_refused_until_every_claim_is_worked(client, leave_waiting):
    leave_waiting("CLM-1001", "CLM-1002")
    replies = [
        call("work_claim", claim_id="CLM-1001"),
        call("finish_run", summary="Too early."),
        call("work_claim", claim_id="CLM-1002"),
        call("finish_run", summary="Now done."),
    ]
    queue = queue_stub(*replies)
    queue_agent.work_queue(None, queue, workers(worker("CLM-1001"), worker("CLM-1002")))
    refusals = [t for t in tool_texts(queue, "finish_run") if "must be worked" in t]
    assert refusals
    assert "CLM-1002" in refusals[0]
    assert client.get("/api/runs/current").json()["summary"] == "Now done."


def test_the_queue_agent_sees_only_each_workers_report(client, leave_waiting):
    leave_waiting("CLM-1001", "CLM-1002")
    replies = [
        call("work_claim", claim_id="CLM-1001"),
        call("work_claim", claim_id="CLM-1002"),
        call("finish_run", summary="Done."),
    ]
    queue = queue_stub(*replies)
    queue_agent.work_queue(None, queue, workers(worker("CLM-1001"), worker("CLM-1002")))
    assert queue.prompts[-1] != []
    assert tool_texts(queue, "work_claim")[-2:] == ["Decision: refer."] * 2
    for claim_id in ("CLM-1001", "CLM-1002"):
        steps = client.get(f"/api/claims/{claim_id}/steps").json()
        assert [s["kind"] for s in steps].count("tool_call") == 4


def test_no_claim_is_decided_or_paid_twice(client, leave_waiting):
    leave_waiting("CLM-1001")
    replies = [
        call("work_claim", claim_id="CLM-1001"),
        call("work_claim", claim_id="CLM-1001"),
        call("finish_run", summary="Done."),
    ]
    queue = queue_stub(*replies)
    pay = call("pay_claim", claim_id="CLM-1001", amount=420.0)
    stubs = workers(worker("CLM-1001", "approve", 420.0, pay), worker("CLM-1001"))
    queue_agent.work_queue(None, queue, stubs)
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["decision"]["decision"] == "approve"
    assert claim["payment"]["amount"] == 420.0
    assert any("not started" in text for text in tool_texts(queue, "work_claim"))


def test_nothing_waiting(client, leave_waiting, capsys):
    leave_waiting("CLM-0000")
    queue_agent.work_queue(5, queue_stub(), workers())
    assert capsys.readouterr().out == "Worked 0 claims: none waiting\n"
    assert client.get("/api/runs/current").json()["finished_at"]


def test_a_run_that_stops_without_finishing_says_so(client, leave_waiting, capsys):
    leave_waiting("CLM-1001")
    queue_agent.work_queue(None, queue_stub(), workers())
    assert "The run ended without finishing." in capsys.readouterr().out


def test_work_claim_runs_a_worker_with_the_model_it_is_given(client, leave_waiting):
    leave_waiting("CLM-1001")
    stub = worker("CLM-1001")
    tools = {t.name: t for t in queue_agent.queue_tools(1, lambda: stub)}
    assert tools["work_claim"].invoke({"claim_id": "CLM-1001"}) == "Decision: refer."


def test_the_command_line(monkeypatch, capsys):
    runs = []
    monkeypatch.setattr(cli, "work_queue", runs.append)
    cli.main([])
    cli.main(["--cap", "5"])
    assert runs == [None, 5]
    monkeypatch.setattr(cli, "run", lambda claim_id, thread_id: f"{claim_id} done")
    cli.main(["CLM-1001"])
    assert capsys.readouterr().out == "CLM-1001 done\n"

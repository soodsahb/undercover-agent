"""Tests for runs, the to-do list and failure recovery: a failed claim goes back to
waiting, a claim that fails twice is left for a handler, and nothing is decided
or paid twice.
"""

APPROVE = {
    "decision": "approve",
    "payout": 420.0,
    "section": "Section 3",
    "reason": "Covered.",
}
DECLINE = {
    "decision": "decline",
    "payout": 0,
    "section": "Section 3",
    "reason": "Excluded.",
}


def start_run(client, cap=5):
    return client.post("/api/runs", json={"cap": cap}).json()


def start(client, claim_id, thread="t1"):
    return client.post(f"/api/claims/{claim_id}/start", json={"thread_id": thread})


def decide(client, claim_id, body):
    return client.post(f"/api/claims/{claim_id}/decision", json=body)


def fail(client, claim_id, reason="timeout"):
    return client.post(f"/api/claims/{claim_id}/failure", json={"reason": reason})


def status(client, claim_id):
    return client.get(f"/api/claims/{claim_id}").json()["status"]


def test_start_run_counts_the_waiting_claims(client):
    run = start_run(client, 5)
    assert run["cap"] == 5
    assert run["waiting_at_start"] == 25
    assert run["todos"] == []
    assert run["finished_at"] is None
    assert client.post("/api/runs", json={"cap": 0}).status_code == 422


def test_there_is_no_current_run_before_one_starts(client):
    assert client.get("/api/runs/current").status_code == 404


def test_write_todos_replaces_the_list(client):
    run = start_run(client)
    url = f"/api/runs/{run['run_id']}/todos"
    first = [
        {"claim_id": "CLM-1002", "text": "Decide CLM-1002", "status": "todo"},
        {"claim_id": "CLM-1001", "text": "Decide CLM-1001", "status": "in_progress"},
    ]
    assert client.put(url, json={"items": first}).status_code == 200
    current = client.get("/api/runs/current").json()
    assert [t["claim_id"] for t in current["todos"]] == ["CLM-1002", "CLM-1001"]
    assert current["todos"][1]["status"] == "in_progress"
    client.put(url, json={"items": [{**first[0], "status": "done"}]})
    assert client.get("/api/runs/current").json()["todos"][0]["status"] == "done"
    assert len(client.get("/api/runs/current").json()["todos"]) == 1


def test_a_todo_status_must_be_one_of_the_four(client):
    run = start_run(client)
    bad = {"claim_id": "CLM-1001", "text": "x", "status": "maybe"}
    url = f"/api/runs/{run['run_id']}/todos"
    assert client.put(url, json={"items": [bad]}).status_code == 422
    assert client.put("/api/runs/99/todos", json={"items": []}).status_code == 404


def test_finish_names_the_missed_claims_until_the_cap_is_worked(client):
    run = start_run(client, 2)
    url = f"/api/runs/{run['run_id']}/finish"
    body = {"summary": "Done."}
    start(client, "CLM-1001")
    decide(client, "CLM-1001", DECLINE)
    early = client.post(url, json=body)
    assert early.status_code == 409
    assert "1 more claims" in early.json()["detail"]
    assert "CLM-1002" in early.json()["detail"]
    start(client, "CLM-1002")
    decide(client, "CLM-1002", APPROVE)
    finished = client.post(url, json=body)
    assert finished.status_code == 200
    assert finished.json()["summary"] == "Done."
    assert finished.json()["finished_at"]
    assert client.post(url, json=body).status_code == 409
    assert status(client, "CLM-1003") == "waiting"


def test_finish_waits_for_a_claim_in_progress(client):
    run = start_run(client, 1)
    start(client, "CLM-1001")
    response = client.post(f"/api/runs/{run['run_id']}/finish", json={"summary": "x"})
    assert response.status_code == 409
    assert "in progress" in response.json()["detail"]
    assert client.post("/api/runs/99/finish", json={"summary": "x"}).status_code == 404


def test_a_claim_that_fails_goes_back_and_fails_twice_is_left(client):
    start(client, "CLM-1001")
    first = fail(client, "CLM-1001").json()
    assert (first["status"], first["attempts"]) == ("waiting", 1)
    start(client, "CLM-1001", "t2")
    second = fail(client, "CLM-1001").json()
    assert (second["status"], second["attempts"]) == ("left_for_handler", 2)
    kinds = [s["kind"] for s in client.get("/api/claims/CLM-1001/steps").json()]
    assert kinds == ["failure", "failure"]
    assert start(client, "CLM-1001").status_code == 409


def test_failing_a_claim_that_was_not_started_is_refused(client):
    assert fail(client, "CLM-1001").status_code == 409
    assert fail(client, "CLM-9999").status_code == 404


def test_failure_after_a_decision_keeps_the_decision(client):
    start(client, "CLM-1001")
    decide(client, "CLM-1001", DECLINE)
    claim = fail(client, "CLM-1001").json()
    assert claim["status"] == "decided"
    assert claim["decision"]["decision"] == "decline"
    assert claim["attempts"] == 0


def test_an_unpaid_approval_within_the_limit_is_left_for_a_handler(client):
    start(client, "CLM-1001")
    decide(client, "CLM-1001", APPROVE)
    claim = fail(client, "CLM-1001").json()
    assert claim["status"] == "left_for_handler"
    assert claim["decision"]["payout"] == 420.0


def test_a_paid_approval_and_a_held_one_are_left_as_they_are(client):
    start(client, "CLM-1001")
    decide(client, "CLM-1001", APPROVE)
    client.post("/api/claims/CLM-1001/payment", json={"amount": 420})
    assert fail(client, "CLM-1001").json()["status"] == "decided"
    start(client, "CLM-1002")
    decide(client, "CLM-1002", {**APPROVE, "payout": 1350})
    assert fail(client, "CLM-1002").json()["status"] == "waiting_for_sign_off"


def test_a_retried_claim_cannot_be_decided_or_paid_twice(client):
    start(client, "CLM-1001")
    fail(client, "CLM-1001")
    start(client, "CLM-1001", "t2")
    assert decide(client, "CLM-1001", APPROVE).status_code == 200
    assert decide(client, "CLM-1001", APPROVE).status_code == 409
    pay = {"amount": 420}
    assert client.post("/api/claims/CLM-1001/payment", json=pay).status_code == 200
    assert client.post("/api/claims/CLM-1001/payment", json=pay).status_code == 409


def test_start_run_recovers_a_claim_left_in_progress(client):
    start(client, "CLM-1001")
    start(client, "CLM-1002")
    decide(client, "CLM-1002", DECLINE)
    run = start_run(client, 5)
    assert status(client, "CLM-1001") == "waiting"
    assert client.get("/api/claims/CLM-1001").json()["attempts"] == 1
    assert status(client, "CLM-1002") == "decided"
    assert run["waiting_at_start"] == 24

"""Tests for looking up sections of the policy wording and the claims manual, and
for recording which sections were read.
"""

from pathlib import Path

from backend import database


def test_the_manual_and_the_wording_are_split_into_sections(client):
    manual = client.get("/api/documents/manual/sections").json()
    assert len(manual) == 14
    assert manual[8] == {"number": 9, "title": "Repeat claims"}
    wording = client.get("/api/documents/wording/sections").json()
    assert [s["number"] for s in wording] == list(range(1, 13))
    assert wording[2]["title"] == "Trip Delay"


def test_an_unknown_document_is_not_found(client):
    assert client.get("/api/documents/menu/sections").status_code == 404


def test_reading_a_section_returns_its_text(client):
    url = "/api/claims/CLM-1001/documents/manual/sections/9"
    section = client.get(url).json()
    assert section["title"] == "Repeat claims"
    assert "third claim" in section["text"].lower()
    assert not section["text"].startswith("##")


def test_unknown_reads_are_not_found(client):
    assert (
        client.get("/api/claims/CLM-1001/documents/manual/sections/99").status_code
        == 404
    )
    assert (
        client.get("/api/claims/CLM-1001/documents/menu/sections/1").status_code == 404
    )
    assert (
        client.get("/api/claims/CLM-9999/documents/manual/sections/1").status_code
        == 404
    )


def test_reads_are_recorded_once_in_order(client):
    assert client.get("/api/claims/CLM-1001").json()["sections_read"] == []
    for document, number in [("manual", 9), ("wording", 3), ("manual", 9)]:
        client.get(f"/api/claims/CLM-1001/documents/{document}/sections/{number}")
    assert client.get("/api/claims/CLM-1001").json()["sections_read"] == [
        {"document": "manual", "number": 9, "title": "Repeat claims"},
        {"document": "wording", "number": 3, "title": "Trip Delay"},
    ]
    assert client.get("/api/claims/CLM-1002").json()["sections_read"] == []


def test_the_seed_reads_the_manual_and_never_the_answer_key():
    source = Path(database.__file__).read_text(encoding="utf-8")
    assert "claims_manual.md" in source
    assert "eval" not in source

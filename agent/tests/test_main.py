from agent import main
from agent.tests.stubs import StubModel, client, script


def test_main_works_only_waiting_claims_in_order(monkeypatch, capsys):
    client.post("/api/claims/CLM-1002/start")
    worked = []
    monkeypatch.setattr(
        main, "work_claim", lambda claim_id, llm: worked.append(claim_id) or "done"
    )
    main.main([])
    assert worked[:3] == ["CLM-1001", "CLM-1003", "CLM-1004"]
    assert len(worked) == 24
    assert "done" in capsys.readouterr().out


def test_main_works_one_claim(capsys):
    main.main(["CLM-1004"], StubModel(replies=script("CLM-1004", "decline", 0)))
    assert capsys.readouterr().out == "CLM-1004: decline\n"
    assert client.get("/api/claims/CLM-1004").json()["status"] == "decided"

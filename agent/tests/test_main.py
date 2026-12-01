import pytest

from agent import main
from agent.tests.stubs import StubModel, claim, client, steps

MODEL = StubModel(replies=[])


def record(monkeypatch):
    calls = []
    monkeypatch.setattr(main, "model", lambda: MODEL)
    monkeypatch.setattr(
        main,
        "work_claim",
        lambda claim_id, llm: calls.append(("claim", claim_id)) or "one",
    )
    monkeypatch.setattr(
        main,
        "run_queue",
        lambda cap, queue_model, claim_model: calls.append(("queue", cap)) or "summary",
    )
    return calls


def test_the_queue_is_capped_at_every_waiting_claim(monkeypatch, capsys):
    calls = record(monkeypatch)
    client.post("/api/claims/CLM-1002/start")
    main.main([])
    assert calls == [("queue", 24)]
    assert capsys.readouterr().out == "summary\n"


def test_a_capped_run(monkeypatch):
    calls = record(monkeypatch)
    main.main(["--cap", "5"])
    assert calls == [("queue", 5)]


def test_one_claim_starts_no_run(monkeypatch, capsys):
    calls = record(monkeypatch)
    main.main(["CLM-1001"])
    assert calls == [("claim", "CLM-1001")]
    assert capsys.readouterr().out == "one\n"
    assert client.get("/api/runs/current").json() is None


def test_the_agents_get_the_model_the_cli_builds(monkeypatch):
    record(monkeypatch)
    given = []
    monkeypatch.setattr(
        main, "work_claim", lambda claim_id, llm: given.append(llm) or "one"
    )
    monkeypatch.setattr(
        main,
        "run_queue",
        lambda cap, queue_model, claim_model: (
            given.extend([queue_model, claim_model("CLM-1001")]) or "summary"
        ),
    )
    main.main(["CLM-1001"])
    main.main(["--cap", "1"])
    assert given == [MODEL, MODEL, MODEL]


def test_a_missing_key_fails_before_a_claim_or_run_is_touched(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("MODEL_NAME", raising=False)
    for args in (["CLM-1001"], ["--cap", "1"]):
        with pytest.raises(KeyError, match="OPENROUTER_API_KEY"):
            main.main(args)
    record = claim("CLM-1001")
    assert record["status"] == "waiting"
    assert record["failures"] == 0
    assert steps("CLM-1001") == []
    assert client.get("/api/runs/current").json() is None


def test_nothing_waiting(monkeypatch, capsys):
    calls = record(monkeypatch)
    monkeypatch.setattr(main, "waiting_claims", list)
    main.main([])
    assert calls == []
    assert capsys.readouterr().out == "No claims are waiting.\n"


@pytest.mark.parametrize("cap", ["0", "-3"])
def test_a_cap_below_one_is_refused(monkeypatch, capsys, cap):
    calls = record(monkeypatch)
    with pytest.raises(SystemExit):
        main.main(["--cap", cap])
    assert calls == []
    assert "the cap must be at least 1" in capsys.readouterr().err

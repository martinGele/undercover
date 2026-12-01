import pytest
from fastapi.testclient import TestClient

from agent import api, model
from backend.main import app


@pytest.fixture(autouse=True)
def local_backend(monkeypatch):
    """Send the agent's requests to the backend in-process, and retry at once."""
    monkeypatch.setattr(api, "backend", lambda: TestClient(app))
    monkeypatch.setattr(model, "RETRY_DELAY", 0)

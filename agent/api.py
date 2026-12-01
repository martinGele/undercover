"""The agent's client for the UnderCover backend."""

from typing import Any

import httpx

BACKEND_URL = "http://localhost:8000"


def backend() -> httpx.Client:
    """Return a client for the UnderCover backend."""
    return httpx.Client(base_url=BACKEND_URL, timeout=30)


def call(method: str, path: str, body: dict[str, Any] | None = None) -> str:
    """Call the backend for a tool and return its reply, or the reason it refused."""
    with backend() as client:
        response = client.request(method, path, json=body)
    if response.is_error:
        return f"Refused ({response.status_code}): {response.text}"
    return response.text


def request(method: str, path: str, body: dict[str, Any] | None = None) -> Any:
    """Call the backend for the harness and return its JSON reply."""
    with backend() as client:
        return client.request(method, path, json=body).raise_for_status().json()


def instructions() -> dict[str, str]:
    """Fetch the agents' instructions from the backend."""
    return request("GET", "/api/instructions")

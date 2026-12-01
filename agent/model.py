"""The model the agents run on, and the middleware that retries it."""

import os
from typing import Any

import httpx
from dotenv import load_dotenv
from langchain.agents.middleware import (
    AgentMiddleware,
    ModelRetryMiddleware,
    ToolRetryMiddleware,
)
from langchain_core.language_models import BaseChatModel
from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

load_dotenv(override=True)

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "deepseek/deepseek-v4.1-flash"
# Backoff long enough to wait out a per-minute rate limit.
MODEL_RETRIES = 10
# Long enough for a slow reply, short enough that a hung call is retried.
MODEL_TIMEOUT = 120
OLLAMA_PREFIX = "ollama/"
# Ollama's default of 4,096 tokens cuts off the instructions and tools.
OLLAMA_CONTEXT = 16384
# Retries for errors that get past the client: bad replies and backend timeouts.
RETRIES = 3
RETRY_DELAY = 2.0


def model() -> BaseChatModel:
    """Return the model named in MODEL_NAME, or DeepSeek V4.1 Flash by default.

    A name starting with ollama/, such as ollama/qwen3.5:4b, runs on local Ollama.
    """
    name = os.getenv("MODEL_NAME")
    if name and name.startswith(OLLAMA_PREFIX):
        return ChatOllama(
            model=name.removeprefix(OLLAMA_PREFIX), num_ctx=OLLAMA_CONTEXT
        )
    return ChatOpenAI(
        model=name or DEFAULT_MODEL,
        base_url=OPENROUTER_BASE_URL,
        api_key=SecretStr(os.environ["OPENROUTER_API_KEY"]),
        reasoning_effort=None if name else "low",
        max_retries=MODEL_RETRIES,
        timeout=MODEL_TIMEOUT,
    )


def retries() -> list[AgentMiddleware[Any, Any, Any]]:
    """Retry failed model calls, and tool calls whose backend request failed."""
    return [
        ModelRetryMiddleware(
            max_retries=RETRIES, initial_delay=RETRY_DELAY, on_failure="error"
        ),
        ToolRetryMiddleware(
            max_retries=RETRIES,
            initial_delay=RETRY_DELAY,
            retry_on=(httpx.TransportError,),
            on_failure="error",
        ),
    ]

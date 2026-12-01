from langchain.agents.middleware import ModelRetryMiddleware, ToolRetryMiddleware
from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI

from agent import model


def test_default_model(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("MODEL_NAME", raising=False)
    llm = model.model()
    assert isinstance(llm, ChatOpenAI)
    assert llm.model_name == "deepseek/deepseek-v4.1-flash"
    assert llm.reasoning_effort == "low"
    assert llm.max_retries == model.MODEL_RETRIES
    assert llm.request_timeout == model.MODEL_TIMEOUT


def test_model_name_overrides_the_default(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    llm = model.model()
    assert isinstance(llm, ChatOpenAI)
    assert llm.model_name == "openrouter/free"
    assert llm.reasoning_effort is None


def test_ollama_model_name(monkeypatch):
    monkeypatch.setenv("MODEL_NAME", "ollama/qwen3.5:4b")
    llm = model.model()
    assert isinstance(llm, ChatOllama)
    assert llm.model == "qwen3.5:4b"
    assert llm.num_ctx == model.OLLAMA_CONTEXT


def test_retries_raise_once_they_run_out():
    model_retry, tool_retry = model.retries()
    assert isinstance(model_retry, ModelRetryMiddleware)
    assert isinstance(tool_retry, ToolRetryMiddleware)
    assert model_retry.on_failure == tool_retry.on_failure == "error"
    assert model_retry.max_retries == tool_retry.max_retries == model.RETRIES

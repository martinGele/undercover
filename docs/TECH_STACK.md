# Tech stack

- `backend/`: FastAPI and SQLite. Every API operation has an `operation_id`, a one-line docstring and no optional inputs. Paying a claim is a separate operation that takes the amount.
- `agent/`: two agents on LangChain's `create_agent` and OpenRouter, with no other agent framework. The queue agent (`run_queue(cap)`) plans a run as a to-do list, hands each claim to `work_claim` and writes a summary. `work_claim(claim_id)` runs a fresh claim agent on one claim and reports back in a line. The harness is LangChain middleware (model and tool retries, and a model call limit on the claim agent) and our own missed-claims check. The agents reach claims, the wording, the manual and their instructions only through the backend's API. They use `deepseek/deepseek-v4.1-flash` with low reasoning effort by default, or the model in the environment variable `MODEL_NAME` if set, such as `openrouter/free`. A `MODEL_NAME` starting with `ollama/`, such as `ollama/qwen3.5:4b`, runs on a local Ollama server through `langchain-ollama`.
- `dashboard/`: React, Vite and TypeScript.
- `e2e/`: Playwright tests.
- `data/`: the business data the backend starts from. The agent never sees `data/evals/`, which holds the answer key.

Python 3.12 with uv, all in the root `pyproject.toml`. Node 26. The OpenRouter key is `OPENROUTER_API_KEY` in `.env`.

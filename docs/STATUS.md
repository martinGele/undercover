# Status

The pilot is built: every phase of `docs/PLAN.md` is done. The harness is built: every phase of `docs/PLAN_HARNESS.md` is done, for the brief in `docs/HARNESS.md`.

## What's built

- `backend/`: FastAPI on SQLite. The database `backend/undercover.db` is created from `data/` on first use (`UNDERCOVER_DB` changes the path). It never reads `data/evals/`.
  - Layout: `main.py` creates the app and includes one router per area: `claims.py` (the queue, a claim, its policy and history), `workflow.py` (start, steps, decision, payment, sign-off, failures and the handlers), `documents.py` (sections of the wording and the manual, and the instructions) and `runs.py`. `db.py` holds the database and each request's connection, and `models.py` the shapes the API takes and returns.
  - Read routes: claims in queue order, a claim in full, its policy with plan and add-ons, the customer's earlier claims (no contact details), the contents of the policy wording and the claims manual, one numbered section of either, the agent's instructions for the queue and for a claim, and the handlers.
  - Workflow routes: start a claim, record steps, record a decision, pay, sign off, and record a failure.
  - Run routes: start a run with a cap, get the current run, replace its to-do list (each item `to_do`, `in_progress`, `done` or `left_for_handler`), and finish it with a summary.
  - Claim states: `waiting`, `in_progress`, `awaiting_signoff`, `decided` and `needs_handler`. An approved payout over $1,000 waits in `awaiting_signoff`, and the backend refuses to pay it until a handler signs off, which releases the payment. A failure on an undecided claim puts it back to `waiting`; a second failure leaves it `needs_handler`, which can't be started again. A failure is refused once a claim has a decision.
- `agent/`: the UnderCover Agent, on LangChain's `create_agent`. It reaches claims and its instructions only through the API.
  - `agent/main.py` reads the command line and builds the model, which it hands to the queue agent and each claim agent.
  - `agent/queue.py`: the queue agent, which runs once per run. It lists the waiting claims, chooses the order, writes a to-do list to the run, hands each claim to `work_claim`, ticks the list off as it goes, tries a claim back in the queue again, and finishes with a summary for the handlers, which is stored on the run. `work_claim` refuses a new claim once the run's cap is reached. When the agent tries to finish with claims still to work (its own back in the queue, or new ones under the cap), the missed-claims check sends it back, up to three times. If the queue agent fails, the run is still finished, with a note saying it stopped.
  - `agent/claim.py`: the claim agent, with one tool per backend operation it needs, and `work_claim`, which takes a claim from the queue, runs a fresh claim agent on it from an empty conversation, and reports back in one line built from the backend's record, such as `CLM-1001: decided, approve, $420.00, paid`. If the agent fails or finishes without a decision, `work_claim` records a failure, so the claim goes back in the queue or, the second time, is left for a handler. If the agent approved $1,000 or less and stopped before paying, `work_claim` pays the recorded payout. A claim that is decided, waiting for sign-off or left for a handler is not worked again.
  - The claim agent is never handed the wording or the manual whole: it reads their contents and then the sections the claim needs, and each section it reads is a step on the claim. `agent/steps.py` words each step for the dashboard and posts it to the claim, with refusals in full. Its instructions are in `backend/instructions/claim.md`, and the queue agent's in `backend/instructions/queue.md`.
  - Middleware: model calls and backend timeouts in tools are retried three times before the claim counts as failed, and a claim agent still going after 40 model calls is stopped.
  - `agent/model.py`: `deepseek/deepseek-v4.1-flash` on OpenRouter with low reasoning effort, or `MODEL_NAME` if set. The client retries rate-limited calls for about a minute and abandons a call after 120 seconds. A `MODEL_NAME` starting with `ollama/`, such as `ollama/qwen3.5:4b`, runs on the local Ollama server with a 16,384-token context, since Ollama's default of 4,096 cuts off the instructions. The model must support tools in Ollama.
- `dashboard/`: React pages for the queue (counts by state, the agent's to-do list for the current run with its summary once finished, and every claim), each claim in full with its decision, policy and the agent's steps, and the agent's two sets of instructions (running the queue and working a claim), read only. Hash routes: `#/`, `#/claims/CLM-1001` and `#/instructions`. Light and dark mode follow the system setting. The queue and claim pages refresh every two seconds. A claim waiting for sign-off has a panel where a handler signs off and releases the payment. A claim left for a handler has a Raspberry badge and says so on its page, and its steps show each failure.
  - Layout: `src/pages/` holds the three pages (queue, claim, instructions), and `src/components/` the panels they show, one per file: the counts by state, the claims table, the to-do list, the decision, the policy, the claim's details, the steps, the sign-off and the status badge.
- `e2e/`: Playwright tests, including the to-do list filling in and a claim failed twice, on their own backend (port 8001, database `e2e/e2e.db`, rebuilt each run) and dashboard (port 5174), so they never touch the dev database. They drive the API as the agent would, with no model calls.

## Commands

- `npm run dev`: backend on port 8000 and dashboard on http://localhost:5173
- `uv run -m agent`: run the queue agent over every waiting claim (with the backend running)
- `uv run -m agent --cap 5`: run it over at most five claims, leaving the rest waiting. The cap must be at least 1
- `uv run -m agent CLM-1001`: work one claim, or resume one a stopped run left in progress
- `MODEL_NAME=ollama/qwen3.5:4b` in `.env`: run the agent on a local model, after `ollama pull qwen3.5:4b`
- `uv run -m backend.reset`: rebuild the database from `data/`, so every claim is waiting again. Run it once after pulling the harness, whose database has new columns and a runs table
- `npm run check`: every check

## Not built yet

- Scoring the agent against `data/evals/`
- A way for a handler to act on a claim left for a handler in the dashboard
- Sign-in, real payments and messages to customers, which the spec leaves out

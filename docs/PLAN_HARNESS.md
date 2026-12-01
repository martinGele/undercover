# Plan: the harness

This plan builds `docs/HARNESS.md` on the product as `docs/STATUS.md` describes it. It has six phases. Each one builds on the last and ends with a commit. It is ticked off here, and `docs/PLAN.md` stays as the pilot's finished plan.

## The approach

In the pilot, Python code organizes the work. A loop feeds the agent one claim at a time, the agent gets the whole policy wording each time, and a crash leaves a claim in progress. With the harness, the agent organizes its own work. It gets tools to plan, look things up and hand work off, and code around it catches whatever goes wrong.

### Two agents

- **The queue agent** runs once for each run. Its tools are `list_waiting_claims`, `write_todos` and `work_claim`. It sees claim summaries and one-line results, never a claim in full, so its context stays small however long the run gets. It chooses the order, keeps the to-do list, and ends with a short summary for the handlers.
- **The claim agent** is a subagent. `work_claim` starts a new one for each claim, with an empty conversation. Its tools are `get_claim`, `get_policy`, `get_claim_history`, `list_sections`, `read_section`, `record_decision` and `pay_claim`. Like the pilot, it posts every step to its claim.

Both agents are LangChain's `create_agent`. The subagent is just a tool that runs another `create_agent`, so we add no new framework, as the brief asks. `deepagents` is installed for the labs, but the product doesn't use it.

### `work_claim`: where the harness catches problems

`work_claim(claim_id)` is a tool the queue agent calls, but code decides what happens around the claim agent:

1. **It checks the claim first.** If a claim is decided, waiting for sign-off or left for a handler, it isn't worked again, and the tool says so.
2. **It enforces the cap.** A new claim past the run's cap is refused and stays waiting. When a claim already in this run is tried again, it doesn't count a second time.
3. **It takes the claim from the queue and runs a fresh claim agent** on it. The harness starts the claim, not the agent, so the claim is in progress before the model is called and any failure is counted.
4. **It reports back in one line built from the backend's record**, not from the model's reply: `CLM-1001: approve, $420.00, paid`, `CLM-1003: approve, $1,500.00, waiting for sign-off` or `CLM-1004: decline`. The queue agent and the summary can only repeat what actually happened.
5. **It deals with failures.** The claim agent may raise an error, or finish without recording a decision (the pilot's CLM-1020 problem). Either way, `work_claim` reports a failure to the backend. The backend puts the claim back in the queue, or leaves it for a handler if this is its second failure. The line says which happened.
6. **It finishes an unpaid approval.** Sometimes the claim agent records an approval of $1,000 or less and then stops before paying. That claim is decided, so it isn't tried again. Instead, `work_claim` pays the recorded payout, which the backend allows only once.

**Why code and not instructions:** these rules have to hold every time. Instructions make the right move likely. Code makes it certain, and the model can't skip it.

### The backend still owns the rules

- Claims get a new state, `needs_handler` ("Left for a handler"), and a `failures` count.
- `record_failure` puts an undecided claim in progress back to `waiting`, with a step that says why. On the second failure it sets `needs_handler`. It refuses a claim that has a decision (409), so a failure can never undo a decision.
- `record_decision` and `pay_claim` already refuse a second decision or a second payment. New tests show this still holds when a claim is tried again.

### The to-do list

We write our own `write_todos` tool rather than use LangChain's `TodoListMiddleware`, for two reasons. The brief asks for four states (to do, in progress, done, left for a handler), and the built-in one has three. The built-in one also keeps the list in the agent's memory, where the dashboard can't see it. Ours works the same way, sending the whole list each time, but it sends the list to the backend, where it's stored on the run. The queue page polls it.

### Runs

A new `runs` table holds each run's cap, start and finish times, to-do list and summary. The agent CLI calls `start_run` first. At the end it calls `finish_run` with the queue agent's last reply, which is the summary for the handlers. If the queue agent itself fails, the run is still finished, with a note that it stopped, so the dashboard never shows a dead run as live.

- `uv run -m agent` works the whole queue. The cap is the number of claims waiting at the start.
- `uv run -m agent --cap 5` works at most five claims and leaves the rest waiting.
- `uv run -m agent CLM-1001` sends one claim straight through `work_claim`. It doesn't start the queue agent or a to-do list.

### Middleware

| Middleware | Agent | What it does |
|---|---|---|
| `ModelRetryMiddleware` (LangChain) | Both | Retries a failed model call with backoff, for provider errors the client doesn't retry, such as a malformed response. If the call still fails, it raises, and `work_claim` counts the claim as failed |
| `ToolRetryMiddleware` (LangChain) | Both | Retries a tool call whose backend request timed out or couldn't connect, then raises |
| `ModelCallLimitMiddleware` (LangChain) | Claim agent | Stops a claim agent that goes round in circles after 40 model calls, which counts as a failure |
| `MissedClaimsCheck` (ours) | Queue agent | An `after_model` hook. When the agent is about to finish, it asks the backend which claims are still waiting and should have been worked: any this run tried once that are back in the queue, and any new ones while the run is under its cap. If it finds any, it sends the agent back with their ids, up to three times |

The model client keeps the pilot's retries for rate limits. It also gets a 120-second timeout, so a call that hangs fails and is retried instead of hanging the run.

### The wording and the manual, by section

`backend/documents.py` splits `data/policy_wording.md` and `data/claims_manual.md` at their `## N. Title` headings. The text before section 1 becomes section 0. There are two new routes and two new tools: `list_sections` returns the contents of both documents, and `read_section(document, section)` returns one section. The route and tool that return the whole wording are removed. The claim instructions say which sections to read and when, for example section 9 of the manual whenever the customer has earlier claims. Each read is recorded as a step, such as "Reading the claims manual, section 9, Repeat claims", so the claim page shows what the agent read.

**Why contents and sections, not a search index:** both documents are short and numbered, and a handler turns to the right section from the contents. The contents fit on one screen, and the lookups are predictable and easy to test.

### Instructions

There are two files, `backend/instructions/queue.md` and `backend/instructions/claim.md`. `get_instructions` returns both, and the instructions page shows both. The claim instructions are rewritten from the wording and the manual:

- the order of work from manual section 4
- the three decisions from manual section 2
- the required documents from section 5
- the payout from section 6
- the interpretation notes in section 7, with the topics it covers listed so the agent knows when to read it
- conflicting documents from section 8
- repeat claims from section 9
- meals without receipts from section 10

Nothing comes from `data/evals/`, and this plan never opens it.

### The model

The default becomes `deepseek/deepseek-v4.1-flash` with low reasoning effort. `MODEL_NAME` still overrides it, and Ollama works as before. The pilot sends low effort as `reasoning_effort`. Phase 1's live check confirms that OpenRouter applies this to DeepSeek. If it doesn't, the code sends OpenRouter's own `reasoning` setting instead.

### API changes

| Method and path | `operation_id` | Used by |
|---|---|---|
| `GET /api/documents` | `list_sections` | Claim agent: the contents of the wording and the manual |
| `GET /api/documents/{document}/sections/{section}` | `read_section` | Claim agent: `document` is `wording` or `manual` |
| `GET /api/instructions` | `get_instructions` | Both agents, dashboard: now returns `queue` and `claim` |
| `POST /api/claims/{claim_id}/failure` | `record_failure` | `work_claim`: `reason` |
| `POST /api/runs` | `start_run` | Agent CLI: `cap` |
| `GET /api/runs/current` | `get_current_run` | Dashboard: the latest run, or null before the first |
| `PUT /api/runs/{run_id}/todos` | `write_todos` | Queue agent: `todos`, each with `text` and `status` |
| `POST /api/runs/{run_id}/finish` | `finish_run` | Agent CLI: `summary` |

`GET /api/policy-wording` (`get_policy_wording`) is removed. To-do statuses are `to_do`, `in_progress`, `done` and `left_for_handler`. The database schema changes, so an existing database needs `uv run -m backend.reset` once.

### Claim states

The pilot's four states stay, and one is added:

| State | Meaning | Set by |
|---|---|---|
| `needs_handler` | Failed twice before a decision. The agent leaves it alone | `record_failure` |

Its badge is Raspberry with white text, the fifth color in `docs/BRAND.md`, used for alerts.

### Where each part of the brief is built

| Brief | Phases |
|---|---|
| 1. One run works the whole queue, with a cap or on one claim | 3, 4 |
| 2. A to-do list we can watch | 2, 4, 5 |
| 3. A fresh helper for each claim | 3 |
| 4. The claims manual, looked up by section | 1 |
| 5. Problems are put right automatically | 2, 3, 4 |
| 6. The model | 1 |
| 7. Instructions we can read | 1, 4 |

### Not in this plan

Running claims in parallel, saving the agent's state between runs, shrinking the queue agent's context, letting handlers act on a claim left for them, and scoring against `data/evals/`. The brief doesn't ask for any of them.

### Live runs

Every live run with the real model starts with `uv run -m backend.reset` and works at most five claims, as the brief asks. Setting `MODEL_NAME=openrouter/free` keeps a run free.

---

## Phase 1: Looking things up by section, on the new model

**Builds:**

- `backend/documents.py`, with the `list_sections` and `read_section` routes
- the `get_policy_wording` route and tool removed, and `list_sections` and `read_section` added as tools for the pilot's agent
- step text that names each section read
- `backend/instructions.md` rewritten from the wording and the manual (it becomes `claim.md` in Phase 4)
- DeepSeek V4.1 Flash as the default model, with the 120-second timeout
- `docs/SPEC.md` updated so that decisions follow the wording and the manual, and the manual comes off "Not for now"

**Why first:** looking things up by section changes what the agent reads on every claim, so it's checked on one claim before anything else changes around it. Switching the model here means every later live check runs on the model the brief asks for.

Success criteria:

- [x] `GET /api/documents` lists sections 0 to 12 of the wording and 0 to 14 of the manual, each with its number and title
- [x] `GET /api/documents/manual/sections/9` returns "Repeat claims" with the text of that section, and `GET /api/documents/wording/sections/3` returns "Trip Delay"
- [x] An unknown document or section returns 404
- [x] `GET /api/policy-wording` returns 404, and the `operation_id`s in `/openapi.json` are the pilot's without `get_policy_wording`, plus `list_sections` and `read_section`
- [x] A stub test works a claim that reads the contents and two sections, and its steps include "Reading the claims manual, section 9, Repeat claims"
- [x] A test checks that the instructions name every tool the claim agent has, and no tool it doesn't have
- [x] `model()` defaults to `deepseek/deepseek-v4.1-flash` with low reasoning effort and a 120-second timeout, `MODEL_NAME` still overrides it, and the Ollama test still passes
- [x] Live, after `uv run -m backend.reset`, `uv run -m agent CLM-1001` on the default model leaves `CLM-1001` decided with a reason and a policy section, and its steps list the sections it read
- [x] `npm run check` passes

## Phase 2: Runs, to-do lists and failures in the backend

**Builds:**

- the `runs` table and the `start_run`, `get_current_run`, `write_todos` and `finish_run` routes
- the `failures` column, the `needs_handler` state and `record_failure`
- Pydantic models for the run and the to-do list
- `uv run -m backend.reset` clears runs and failures

**Why here:** as in the pilot, the rules about failures, retries and "never twice" are tested in the backend on their own, before any agent depends on them.

Success criteria:

- [x] `GET /api/runs/current` returns null before any run, and the latest run once there are two
- [x] `POST /api/runs` with `{"cap": 5}` returns a run with its id, a cap of 5, an empty to-do list and no summary
- [x] `PUT /api/runs/{run_id}/todos` with one item in each of the four statuses stores them and returns them in order. An unknown status returns 422
- [x] `POST /api/runs/{run_id}/finish` records the summary and the finish time
- [x] `record_failure` on an undecided claim in progress sets it back to `waiting` with `failures` at 1 and adds a step with the reason. A second failure sets `needs_handler`, and `start_claim` on that claim returns 409
- [x] `record_failure` on a waiting, decided or waiting-for-sign-off claim returns 409 and leaves the claim unchanged
- [x] A claim that failed once can be started, decided and paid. A second decision and a second payment both return 409
- [x] `npm run check:python` passes with coverage at or above 80%

## Phase 3: A fresh claim agent for each claim, through `work_claim`

**Builds:**

- the agent split into small modules: the backend client, the model, the claim agent and, in Phase 4, the queue agent
- the claim agent with `ModelRetryMiddleware`, `ToolRetryMiddleware` and `ModelCallLimitMiddleware`
- `work_claim(claim_id)`, which works as the approach describes
- `uv run -m agent CLM-1001` goes through `work_claim` and prints its line. Until Phase 4, `uv run -m agent` with no claim still loops over the waiting claims in code, but now through `work_claim`

**A change made while building:** the plan gave the claim agent `start_claim`. If the model failed before calling it, the claim stayed `waiting`, `record_failure` refused it, and the failure was never counted, so a claim that always failed early would be tried forever. `work_claim` now starts the claim itself before running the claim agent, and `start_claim` is no longer one of the agent's tools.

**Why this way:** this phase builds the part that keeps a run alive when a claim goes wrong, and tests every failure on its own with a stub model, before an agent is put in charge of the queue.

Success criteria:

- [x] A stub claim agent works `CLM-1001` end to end, and `work_claim` returns `CLM-1001: approve, $420.00, paid` from the backend's record
- [x] Every claim agent starts clean. The first model call for the third claim of a run gets the same two messages as the first claim did: its instructions and "Work claim …"
- [x] A model call that fails once is retried, and the claim is decided
- [x] A backend request that times out inside a tool is retried, and the claim is decided
- [x] A claim agent that raises leaves the claim `waiting` with one failure, and the line says it is back in the queue. A second failure leaves it `needs_handler`, and the line says it is left for a handler
- [x] A claim agent that finishes without `record_decision` counts as a failure in the same way
- [x] A stub that never stops calling tools is stopped by the model call limit and counts as a failure
- [x] A claim agent that approves $420 and fails before paying leaves the claim decided and paid once by `work_claim`, with no failure counted
- [x] A claim agent that approves $1,500 and then fails leaves the claim `awaiting_signoff` with no payment and no failure counted
- [x] `work_claim` on a decided claim doesn't start a claim agent and says the claim is already decided
- [x] Live, after `uv run -m backend.reset`, `uv run -m agent CLM-1003` prints one line that matches the claim's record in the backend
- [x] `npm run check:python` passes

## Phase 4: The queue agent, its to-do list and its cap

**Builds:**

- the queue agent with `list_waiting_claims`, `write_todos` (bound to the run, so the agent can't write to another run) and `work_claim` (bound to the run's cap)
- `MissedClaimsCheck`
- `run_queue(cap)`: start the run, run the queue agent, finish the run with the summary (or a note if the agent failed), and print the summary
- the CLI's `--cap`
- the instructions split into `backend/instructions/queue.md` and `backend/instructions/claim.md`, with `get_instructions` returning both. The queue instructions tell the agent to list the waiting claims, choose an order (oldest submission first unless there is a reason not to), write one to-do item per claim it will work, mark each item as it goes, try a claim back in the queue again, and finish with a summary of decisions, payouts waiting for sign-off and claims left for a handler
- the dashboard's instructions page shows both sets under "Running the queue" and "Working a claim", because the route changes in this phase

**Why a hook for missed claims:** the brief asks the agent to check before it finishes. The instructions tell it to, and the hook makes sure it has. That way a model that stops early is sent back, rather than leaving claims waiting without anyone noticing.

Success criteria:

- [x] A stub queue run over three claims writes a to-do list, works each claim through `work_claim`, marks each item done, and finishes. `GET /api/runs/current` shows every item done with the summary, and the summary is printed
- [x] With a cap of 2, a stub that tries a third claim is refused. Exactly two claims are worked and the rest stay `waiting`
- [x] A claim agent that fails doesn't stop the run: the next claim is decided
- [x] A claim that fails once goes back in the queue, is tried again in the same run and is decided, and it counts once against the cap
- [x] A claim that fails twice is `needs_handler`, its to-do item is `left_for_handler`, and the run carries on
- [x] A stub queue agent that tries to finish with one claim still waiting inside its cap is sent back with that claim's id and works it. The check stays quiet when nothing is missed, and gives up after three reminders
- [x] A queue agent whose model keeps failing still leaves the run finished with a note, and no claim in progress
- [x] `uv run -m agent CLM-1001` works one claim and creates no run
- [x] `GET /api/instructions` returns `queue` and `claim`, and a vitest test shows both on the instructions page
- [x] Live, after `uv run -m backend.reset`, `uv run -m agent --cap 2` works two claims, leaves 23 waiting and prints a summary
- [x] `npm run check` passes

## Phase 5: The to-do list and claims left for a handler in the dashboard

**Builds:**

- a to-do panel on the queue page, from `get_current_run` and refreshed every two seconds. It shows when the run started, its cap, each item with a status badge (to do Cerulean, in progress Marigold, done Sea Green, left for a handler Raspberry) and the summary once the run is finished. Before the first run, it says "The agent has not run yet."
- "Left for a handler" added to the status type, the labels, the badges and the counts by state
- on the claim page, failure steps show next to the other steps, with no new panel

**Why the queue page:** the brief asks for the to-do list there, so the team can see the plan beside the queue it's working.

Success criteria:

- [x] Vitest tests cover the to-do panel with all four statuses, the message before any run, the summary, and the "Left for a handler" badge and count
- [x] Playwright: a run started and given a to-do list through the API shows on the queue page. Items marked done through the API are ticked off without a reload, and the summary appears once the run is finished
- [x] Playwright: a claim failed twice through the API shows "Left for a handler" on the queue page and on its claim page, with both failure steps
- [x] Playwright MCP shows the to-do panel and the new badge in light and dark mode, following `docs/BRAND.md`
- [x] `npm run check:ts` and `npm run e2e` pass, with coverage at or above 80% and no `any`

## Phase 6: A capped run on the real model, and the docs

**Builds:** the trial the brief describes, fixes for anything it turns up (recorded below, as in the pilot), and the docs brought up to date.

What the run turned up, and the fixes:

- Phase 4's live run wrote its summary in Markdown, which the dashboard shows as plain text. The queue instructions now ask for plain text with no Markdown.
- The first capped trial worked five claims on its own in about a minute and a half, but the queue agent marked a referred claim (CLM-1018, a missing proof of value) as "left for a handler", and its summary told the handlers the claim had no decision. A referral is a decision, so the to-do list no longer matched the claims. `work_claim`'s line now says "decided" before every decision (`CLM-1018: decided, refer`), and the queue instructions say a referral's item is done, and that only a claim that failed twice is left for a handler.
- Several reasons in that trial ran to four sentences. The claim instructions now say two or three sentences, never more.
- After reseeding, the second capped trial worked the same five claims in about a minute and a half: CLM-1001 approved and paid $420.00, CLM-1008 ($2,240.00) and CLM-1011 ($1,150.00) approved and waiting for sign-off, CLM-1018 referred for proof of value and CLM-1010 declined. Every to-do item ended done, matching the claims, the summary was plain text and correct, and every reason was two or three sentences. Twenty claims stayed waiting and none was left in progress.

Success criteria:

- [x] After `uv run -m backend.reset`, `uv run -m agent --cap 5` on the default model works five claims on its own. Five claims are decided, waiting for sign-off or left for a handler, 20 are waiting, and none is in progress
- [x] During the run, Playwright MCP shows the to-do list filling in and items being ticked off on the queue page, and a claim's steps arriving on its claim page, including the sections it read
- [x] The run's summary shows on the queue page and in the terminal, and the final to-do list matches the claims' states
- [x] `docs/SPEC.md` describes the manual, one run with a cap, the to-do list, claims left for a handler and the two sets of instructions
- [x] `docs/TECH_STACK.md` describes the queue agent and claim agent, the middleware, the default model and the end of the single `run(claim_id, thread_id)` entry point
- [x] `docs/STATUS.md` lists what's built and every command: `npm run dev`, `uv run -m agent`, `uv run -m agent --cap 5`, `uv run -m agent CLM-1001`, `uv run -m backend.reset` (including once after pulling this change) and `npm run check`
- [x] `npm run check` passes in full

A run capped at five claims on DeepSeek V4.1 Flash should cost a few cents.

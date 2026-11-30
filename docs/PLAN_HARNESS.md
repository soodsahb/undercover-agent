# Plan: the agent's harness

This plan builds `docs/HARNESS.md` on top of the finished pilot (`docs/PLAN.md`, `docs/STATUS.md`) in six phases. Each phase leaves `npm run check` green and is committed before the next one starts. Tick the criteria off here as they pass. `docs/PLAN.md` stays as it is.

When it's done, one run of the agent works the whole queue, or the first N waiting claims, on its own. It keeps a to-do list the dashboard shows, hands each claim to a fresh subagent, looks up the sections of the claims manual and the policy wording that each claim needs, and recovers from failures without help. All of it is built into our own agent with LangChain's `create_agent`. We add no agent framework.

## Design

### Two kinds of agent

- **The queue agent** runs the queue. It lists the waiting claims, writes its to-do list, picks the order, hands each claim to the worker, keeps the list up to date, checks for missed claims and finishes with a summary for the handlers. It never decides a claim itself, so it has no claim tools and no document tools.
- **The claim worker** is the subagent. Each call to the worker builds a new `create_agent` with an empty history, and its system prompt is the claim instructions. It works one claim and replies with one line: the decision and payout, or what went wrong. It does not read the queue agent's history, and the queue agent never sees the worker's steps, so each step stays the same size however long the run goes. Every step the worker takes is still recorded on its claim.

The worker is a tool the queue agent calls, `work_claim(claim_id)`. The tool builds the worker, runs it, records its steps on the claim and returns the worker's last line. This is the same idea as Deep Agents' `task` tool in Week 1 Day 5 Lab 2, written by hand with `create_agent`.

### The queue agent's tools

| Tool | Backend operation | What it does |
| --- | --- | --- |
| `list_claims` | `list_claims` | The queue. Already built |
| `write_todos` | `write_todos` | Replaces the run's to-do list. Each item names a claim and has a status: `todo`, `in_progress`, `done` or `left_for_handler` |
| `work_claim` | `start_claim` and the worker | Hands one claim to a fresh worker and returns its one-line report |
| `finish_run` | `finish_run` | Ends the run with a summary. The backend refuses while claims within the cap have been missed |

### The worker's tools

`get_claim`, `get_policy`, `get_claim_history`, `list_sections`, `read_section`, `record_decision` and `pay_claim`. `list_sections` and `read_section` are new. The worker is handed no document: it gets the outline of the policy wording or of the claims manual, then reads only the sections it decides it needs.

### Looking things up

- The backend splits `policy_wording.md` and `claims_manual.md` on their `## ` headings when it seeds, and stores each section with its number, title and text. The manual is added to the seed files, and `data/evals/` is still never read.
- `list_sections(document)` returns the number and title of every section. `read_section(claim_id, document, number)` returns one section's text. `document` is `wording` or `manual`.
- Every `read_section` call records a read against the claim. `get_claim` returns the reads as `sections_read`, so the claim page can show what the agent read. Because the backend logs the reads, the list is accurate and not something the model wrote down.
- `get_instructions` stops appending the wording. It returns the queue instructions and the claim instructions.

### To-do list and runs

- A `runs` table holds one row for each run: id, the cap, the number of claims that were waiting at the start, a start and finish time and the summary. A `todos` table holds the run's list, one row for each item in order, with its claim id, text and status.
- `start_run(cap)` creates a run and returns it. `write_todos(run_id, items)` replaces the list. `get_current_run` returns the latest run and its list for the dashboard. `finish_run(run_id, summary)` ends it. Every input is required, so a whole-queue run passes the number of waiting claims as its cap.
- A run's job is to work `min(cap, waiting at start)` claims. `finish_run` returns 409 and names the missed claims while fewer than that many claims have been worked in the run, or while a claim is still in progress. This is the check for missed claims, and the model cannot skip it.

### Failures

- A `claims.attempts` column counts failed tries. `fail_claim(claim_id, reason)` is the one way a claim leaves progress after a failure:
  - Failed before a decision, first time: the claim goes back to `waiting` with `attempts` at 1 and a `failure` step is recorded on it.
  - Failed before a decision, second time: the claim becomes `left_for_handler`.
  - Failed after a decision: the claim stays as it is, because a decision is never undone and never made twice. If it was an approval within the limit that was never paid, it becomes `left_for_handler`, so a handler pays it. A claim waiting for sign-off stays waiting for sign-off.
- `record_decision` already refuses a claim that is not in progress, and `pay_claim` refuses a second payment. Together with `fail_claim` that means no claim is decided or paid twice, even if a worker is retried.
- `work_claim` catches any exception from the worker (a timeout, a provider error, a failed tool call), calls `fail_claim` and returns "failed, back in the queue" or "failed twice, left for a handler" to the queue agent. A claim that was sent back can be handed to a new worker by the queue agent in the same run.
- `start_run` first deals with leftovers from a run that was killed: a claim still `in_progress` with no decision is failed the same way. After that, no claim is ever stuck in progress.
- The model client gets a timeout and automatic retries for provider errors. A transient error should never cost a claim a failed attempt.
- A new claim state, `left_for_handler`, is added to the four in `docs/SPEC.md`.

### The model

The agent connects straight to DeepSeek at `https://api.deepseek.com` with `DEEPSEEK_API_KEY` from `.env`, and does not use OpenRouter. The default is DeepSeek V4.1 Flash (`deepseek-flash`) with low reasoning effort, and `MODEL_NAME` still overrides it with another DeepSeek model, such as `deepseek-v4-pro`. The pilot's agent code still points at OpenRouter, so phase 3 switches `agent/main.py` over. The queue agent and the worker use the same model.

### Instructions

Two files, `backend/instructions_queue.md` and `backend/instructions_claim.md`, replace `backend/instructions.md`. They are written from the policy wording and the claims manual and never from `data/evals/`. The claim instructions tell the worker to follow the manual's order of work, look up each section it relies on with `list_sections` and `read_section`, apply the manual's rules (repeat claims, interpretation notes, meals without receipts, document requests and disagreement between the story and the documents) and decide by the wording together with the manual. The queue instructions tell the agent how to plan, choose an order, hand over, retry, check and summarize.

### The command line

- `uv run -m agent` works every waiting claim.
- `uv run -m agent --cap 5` works at most five claims and leaves the rest waiting.
- `uv run -m agent CLM-1001` works one named claim with a worker and no queue agent, and prints its one-line report.
- Each run prints a line per claim as it finishes, then the summary.

### The dashboard

- The queue page shows the to-do list for the current run above the table: each item with its claim id and a status chip. It refreshes with the rest of the page.
- The claim page gets a "What the agent read" panel from `sections_read`, listing each document and section with its title.
- The state tiles and the chips include Left for handler. The instructions page shows both sets of instructions.

### How the criteria are checked

Stub model tests need no network. A stub model is a scripted chat model, and the tests give the queue agent one script and each worker its own. API checks use `curl` against `npm run dev` on a freshly seeded database (`uv run -m backend.seed`). Pages are checked in the browser with the Playwright MCP server at `http://localhost:5173`. Criteria marked "Live" use the real model through DeepSeek, with the `DEEPSEEK_API_KEY` already in `.env`. For every live run, reseed first and cap the run at five claims.

## Phase 1: Look things up in the manual and the wording

Seed the sections of both documents, add `list_sections` and `read_section`, record reads and return them from `get_claim`. The instructions keep the wording until phase 3, when the worker gets the lookup tools, so the pilot's agent works in between.

- [x] `uv run -m backend.seed` still succeeds, and the seed reads `claims_manual.md` and never `data/evals/`
- [x] `curl -s "localhost:8000/api/documents/manual/sections"` returns the manual's 14 sections with numbers and titles, and the same for `wording` returns its 12
- [x] `curl -s localhost:8000/api/claims/CLM-1001/documents/manual/sections/9` after the claim has started returns the text of "Repeat claims"
- [x] An unknown document or section number returns 404, and `read_section` for an unknown claim returns 404
- [x] `get_claim` on `CLM-1001` shows `sections_read` with the manual's section 9 after that call, and reading the same section twice lists it once
- [x] The OpenAPI test passes with the new operations: every operation has an `operation_id` and a one-line description, and every input is required
- [x] `grep -rn evals backend agent dashboard/src` finds nothing
- [x] `npm run check` passes

## Phase 2: Runs, to-do lists and recovery

Add the `runs` and `todos` tables, `start_run`, `write_todos`, `get_current_run` and `finish_run`, add `attempts`, `fail_claim` and the `left_for_handler` state, and make `start_run` recover claims left in progress.

- [x] pytest: `start_run` with cap 5 on a fresh database returns a run with cap 5 and 25 claims waiting at the start
- [x] pytest: `write_todos` replaces the list, `get_current_run` returns the items in order with their statuses, and a status other than the four is rejected with 422
- [x] pytest: `finish_run` returns 409 naming the missed claims when fewer than `min(cap, waiting at start)` claims have been worked, and 200 with the summary once they have
- [x] pytest: `finish_run` returns 409 while a claim is still in progress
- [x] pytest: `fail_claim` on an in-progress claim with no decision puts it back to `waiting` with `attempts` 1, and a second failure after another start makes it `left_for_handler`
- [x] pytest: `fail_claim` after a decision leaves the decision as it is. An unpaid approval within the limit becomes `left_for_handler`, and a claim waiting for sign-off stays waiting for sign-off
- [x] pytest: a failed claim that is started and decided again can't be decided twice (409) or paid twice (409)
- [x] pytest: `start_run` recovers a claim left in progress with no decision, the same way as a failure
- [x] `grep -rn "in_progress" backend --include=*.py` shows no path that leaves a failed claim in progress
- [x] `npm run check` passes

## Phase 3: The claim worker

Replace the single claim agent with the worker: a fresh agent for each claim with the new document tools and the claim instructions. Make `run` the one entry point for a named claim and recover from its failures. Change the default model.

- [x] A pytest test checks the worker's tools are exactly `get_claim`, `get_policy`, `get_claim_history`, `list_sections`, `read_section`, `record_decision` and `pay_claim`, each named after a backend operation
- [x] Stub model test: the stub lists the manual's sections, reads two sections, then decides and pays. The claim is `decided` and paid, its steps are recorded in order and `get_claim` shows the two sections under `sections_read`
- [x] Stub model test: the worker's system prompt is the claim instructions, and it contains no policy wording text
- [x] Stub model test: two workers for two claims in one process share no messages
- [x] Stub model test: a stub that raises partway through a claim leaves it `waiting` with `attempts` 1 and a `failure` step. Running it again and failing again makes it `left_for_handler`
- [x] Stub model test: a failure after the decision, before payment, leaves the decision and does not decide again
- [x] A test checks the model is built for `https://api.deepseek.com` with `DEEPSEEK_API_KEY`, that the default is `deepseek-flash` with low reasoning effort, and that `MODEL_NAME` replaces it
- [x] `grep -rni openrouter agent backend` finds nothing
- [x] Live: after reseeding, `uv run -m agent CLM-1001` prints one line with the decision and payout, and `curl -s localhost:8000/api/claims/CLM-1001` shows a decision with a section and a reason of two or three sentences
- [x] Live: `curl -s localhost:8000/api/claims/CLM-1001` shows `sections_read` listing the sections the agent looked up, and the steps show `list_sections` and `read_section` calls and no whole document
- [x] `npm run check` passes

## Phase 4: The queue agent

Build the queue agent with `list_claims`, `write_todos`, `work_claim` and `finish_run`, its instructions, the cap and the command line.

- [x] A pytest test checks the queue agent's tools are exactly `list_claims`, `write_todos`, `work_claim` and `finish_run`, and that it has no claim or document tool
- [x] Stub model test, to-do list: the stub writes a list of 3 claims, hands each to a worker (each with its own stub) and ticks each item off. `get_current_run` shows the items in the order the stub chose, with the statuses `in_progress` along the way and `done` at the end
- [x] Stub model test, cap: with 6 claims waiting and a cap of 3, the run works 3, finishes and leaves 3 `waiting`. `uv run -m agent --cap 3` parses to a cap of 3
- [x] Stub model test, a failed claim: one worker raises. The run carries on and works the others, the failed claim goes back to `waiting`, and the stub hands it to a new worker which decides it
- [x] Stub model test, failing twice: a claim whose worker raises both times is `left_for_handler` and its item is `left_for_handler`, and the run still finishes
- [x] Stub model test, missed claims: a stub that calls `finish_run` early gets the 409 naming the missed claim as a tool message, works it and then finishes
- [x] Stub model test: the queue agent's history contains each worker's one-line report and none of its steps, and each claim's steps are on that claim
- [x] Stub model test: no claim ends up decided or paid twice in any of the runs above
- [x] `uv run -m agent CLM-1001` still works one named claim, with no queue agent
- [x] Live: reseed, then `uv run -m agent --cap 5` works five claims, prints a line for each and the summary, and `curl -s localhost:8000/api/claims` shows 20 still `waiting` and none `in_progress`
- [x] Live: `curl -s localhost:8000/api/runs/current` shows the to-do list with every item `done` or `left_for_handler` and the summary the agent wrote
- [x] `npm run check` passes

## Phase 5: The dashboard

Show the to-do list on the queue page, what the agent read on each claim, the new state and the new instructions.

- [x] vitest, against a stubbed `fetch`: the to-do list shows each item with its claim id and status, updates when the stub returns new statuses (fake timers), and is absent when there has been no run
- [x] vitest: the claim page lists each section read with its document and title, and says nothing was read for a claim with no reads
- [x] vitest: Left for handler appears as a state chip and as a tile on the queue page
- [x] vitest: the instructions page shows the queue instructions and the claim instructions and still has no input or edit button
- [x] Browser, `/`: with a run set up through the API, the to-do list shows items as To do, In progress, Done and Left for handler, and the state tiles count each state including Left for handler
- [x] Browser, `/claims/CLM-1001`: after reading a section through the API, the "What the agent read" panel lists it with its title
- [x] Browser, `/instructions`: both sets of instructions show, with no text box, input or edit button in the snapshot
- [x] Browser: with `browser_evaluate`, each new chip has a color from `BRAND.md`, and `browser_console_messages` shows no errors on any page
- [x] Browser: screenshots of the queue and a claim in light and dark mode show rounded panels with no outlines, no one-edge borders and no gradients
- [x] `npm run check` passes

## Phase 6: Instructions, end to end and the live trial

Write the final instructions from the wording and the manual, add the Playwright tests, update the documents and run the live trial.

- [x] `backend/instructions_queue.md` and `backend/instructions_claim.md` follow the manual's order of work and its rules on repeat claims, interpretation, meals without receipts, document requests and disagreeing documents, and `grep -rn evals backend/instructions_*.md` finds nothing
- [x] e2e: a test stands in for the agent through the API: it starts a run with cap 3, writes a to-do list, works a claim and reads a section. Without a reload the page shows the list filling in and the claim's sections read
- [x] e2e: a claim failed twice through the API shows as Left for handler on the queue
- [x] `docs/SPEC.md` no longer lists the manual under "Not for now", says decisions follow the wording and the manual, and lists Left for handler
- [x] `docs/TECH_STACK.md` describes the queue agent, the claim worker and the model, which now runs on DeepSeek directly with `DEEPSEEK_API_KEY` in place of OpenRouter, and `docs/STATUS.md` describes the product as it now is: the new operations, the commands, the run and the cap
- [x] Live trial: reseed, then `uv run -m agent --cap 5` on the default model works five claims on its own. In the browser the to-do list fills in and is ticked off, each worked claim's steps show the sections it read, and the other 20 claims stay waiting. Record the counts, time and cost in `docs/STATUS.md`
- [x] Every approval over $1,000 in the trial is waiting for sign-off with no payment, and every other approval is paid exactly its payout
- [x] `npm run check` passes, and I report the results

## Not in this plan

- Scoring the agent against the handlers' decisions in `data/evals/`. That is its own step, since `docs/PROCESS.md` says not to open `data/evals/` unless asked.
- Starting a run from the dashboard. The queue is worked from the command line and the dashboard shows the work as it happens.
- Messages to customers, sign-in and real payments, as `docs/SPEC.md` says.
- Running claims in parallel. The queue agent hands over one claim at a time.

## Questions for you

- **Where the plan is written.** You asked for `docs/harness.md`. On Windows that is the brief itself (`docs/HARNESS.md`), and the brief says to write the plan to `docs/PLAN_HARNESS.md`, so that is where it is.
- **The model and key.** The brief names the model as a model on OpenRouter. The plan uses DeepSeek directly with `DEEPSEEK_API_KEY`, as you said, and `docs/TECH_STACK.md` is updated to match.

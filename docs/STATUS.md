# Status

The claims pilot in `docs/PLAN.md` is built: all six phases are done.

## Running it

- `npm run dev` starts the backend on port 8000 and the dashboard on http://localhost:5173.
- `uv run -m backend.seed` rebuilds the database from `data/`, putting every claim back in the queue.
- `uv run -m agent` works every waiting claim in queue order and prints each decision, then a count. `uv run -m agent CLM-1001` works one claim. Both use the real model through OpenRouter.

## Built

- `backend/`: SQLite database seeded from `data/` (never `data/evals/`), at `undercover.db` or the path in `UNDERCOVER_DB`, created on startup when missing. Read operations: `health`, `list_claims`, `get_claim`, `get_policy`, `get_claim_history`, `list_handlers`, `list_steps`, `get_instructions`. Workflow operations: `start_claim`, `record_step`, `record_decision`, `pay_claim`, `sign_off_claim`. A claim moves from waiting to in progress to decided, or to waiting for sign-off when an approval pays over the limit in `company.json`. `pay_claim` refuses such a payout with a 403 until a handler signs off, and signing off pays it. The agent's instructions are in `backend/instructions.md`, and `get_instructions` serves them followed by the policy wording. A test checks that every operation follows the API rules.
- `agent/`: `run(claim_id, thread_id)` starts the claim, fetches its instructions from the backend and works the claim with five tools named after backend operations: `get_claim`, `get_policy`, `get_claim_history`, `record_decision` and `pay_claim`. It records every tool call, tool result and message as a step. `work_queue()` runs it on each waiting claim, and reports a failed claim and moves on.
- `dashboard/`: the queue (`/`), with counts by state and a line per claim. A claim in full (`/claims/:claimId`), with its policy, earlier claims, the decision and payment, the agent's steps as it works, and a sign-off form for a held payout. The agent's instructions (`/instructions`), read only. The queue and a claim page refresh every two seconds. Styled to `BRAND.md` in light and dark mode.
- `e2e/`: tests of the three pages, the agent's steps appearing on a claim page, and a handler signing off a held payout. Playwright runs its own backend on port 8001 with `e2e/undercover.db`, and its own dashboard on port 5174, so it can run next to `npm run dev`.

## Last live run

On September 27, 2026, `uv run -m agent` with `openai/gpt-6-luna` worked all 25 claims in 2 minutes 47 seconds: 17 approve, 5 decline and 3 refer. Three approvals were over $1,000 and waited for sign-off (CLM-1003, CLM-1008 and CLM-1011), and every other approval was paid its payout. These decisions have not yet been scored against the handlers' decisions in `data/evals/`.

## Harness build in progress (`docs/PLAN_HARNESS.md`)

- Phase 1 done: `list_sections` and `read_section` serve the numbered sections of the policy wording and the claims manual, and the backend records each read on the claim (`sections_read` in `get_claim`).
- Phase 2 done: runs and to-do lists (`start_run`, `write_todos`, `get_current_run`, `finish_run`), and `fail_claim`. A claim that fails before a decision goes back to waiting, a second failure leaves it for a handler (`left_for_handler`), and `start_run` recovers claims left in progress. `finish_run` refuses until every claim within the cap has been worked.
- Phase 3 done: `agent.run` is the claim worker. Each call builds a fresh agent that works one claim with `list_sections` and `read_section` in place of the whole wording, and returns a one-line report. A failure is reported to the backend with `fail_claim`. The agent now connects straight to DeepSeek (`deepseek-flash`, low reasoning effort, `DEEPSEEK_API_KEY`). `get_instructions` returns the queue instructions and the claim instructions, kept in `backend/instructions_queue.md` and `backend/instructions_claim.md`.

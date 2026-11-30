# Status

The claims pilot (`docs/PLAN.md`) and the agent's harness (`docs/PLAN_HARNESS.md`) are built.

## Running it

- `npm run dev` starts the backend on port 8000 and the dashboard on http://localhost:5173.
- `uv run -m backend.seed` rebuilds the database from `data/`, putting every claim back in the queue. Run it with the backend stopped, or restart the backend afterwards.
- `uv run -m agent` starts one run of the queue agent, which works every waiting claim.
- `uv run -m agent --cap 5` caps the run at five claims and leaves the rest waiting. Use this for trials.
- `uv run -m agent CLM-1001` works one named claim with a claim worker, with no queue agent.
- The agent connects straight to DeepSeek with `DEEPSEEK_API_KEY` in `.env`. It uses `deepseek-flash` with low reasoning effort, or the model in `MODEL_NAME`.

## Built

- `backend/`: SQLite database seeded from `data/` (never `data/evals/`), at `undercover.db` or the path in `UNDERCOVER_DB`, created on startup when missing.
  - Claims: `list_claims`, `get_claim` (with the decision, payment and the sections the agent read), `get_policy`, `get_claim_history`, `start_claim`, `record_step`, `list_steps`, `record_decision`, `pay_claim`, `sign_off_claim`, `list_handlers`.
  - Documents: `list_sections` and `read_section` serve the numbered sections of the policy wording and the claims manual. Each `read_section` is recorded against the claim.
  - Runs: `start_run(cap)`, `write_todos`, `get_current_run` and `finish_run`. `finish_run` refuses (409) until every claim within the cap has been worked and none is in progress.
  - Failures: `fail_claim`. A claim that fails before a decision goes back to waiting, and a second failure makes it `left_for_handler`. A failure after a decision keeps the decision, and an approval within the limit that was never paid is left for a handler. `start_run` recovers claims left in progress by a run that stopped. A claim is never decided or paid twice.
  - States: waiting, in progress, waiting for sign-off, decided and left for a handler. A payout over the limit in `company.json` waits for sign-off, and `pay_claim` refuses it with a 403 until a handler signs off.
  - `get_instructions` serves `backend/instructions_queue.md` and `backend/instructions_claim.md`.
  - A test checks that every operation follows the API rules.
- `agent/`:
  - The claim worker, `agent.main.run(claim_id, thread_id)`, builds a fresh agent for each claim with seven tools named after backend operations: `get_claim`, `get_policy`, `get_claim_history`, `list_sections`, `read_section`, `record_decision` and `pay_claim`. It looks up the sections it needs and returns one line. It records every tool call, result and message as a step on the claim. Any failure is reported with `fail_claim` and the one-line report says where the claim went.
  - The queue agent, `agent.queue_agent.work_queue(cap)`, starts a run and has four tools: `list_claims`, `write_todos`, `work_claim` and `finish_run`. It plans the to-do list, chooses the order, hands each claim to a worker and finishes with a summary for the handlers. It never decides a claim, and it sees only each worker's one-line report.
- `dashboard/`: the queue (`/`) with counts by state, the agent's to-do list for the current run and a line per claim. A claim in full (`/claims/:claimId`) with its policy, earlier claims, the decision and payment, the agent's steps as it works, what the agent read and a sign-off form for a held payout. The instructions (`/instructions`) for running the queue and for working a claim, read only. Pages refresh every two seconds. Styled to `BRAND.md` in light and dark mode.
- `e2e/`: tests of the pages, the agent's steps appearing, the to-do list filling in, the sections read, a claim left for a handler and a handler signing off a held payout. Playwright runs its own backend on port 8001 with `e2e/undercover.db`, and its own dashboard on port 5174, so it can run next to `npm run dev`.

## Last live run

On November 30, 2026, after reseeding, `uv run -m agent --cap 5` on `deepseek-flash` worked five claims in 10 minutes 7 seconds. The agent chose CLM-1008, CLM-1011, CLM-1015, CLM-1003 and CLM-1012, wrote its to-do list, handed each claim to a worker and finished with a summary. Three claims were approved over $1,000 and are waiting for sign-off (CLM-1003, CLM-1008 and CLM-1011), and two were declined (CLM-1012 and CLM-1015). Nothing failed. The other 20 claims stayed waiting. The agent's cost was not measured. These decisions have not been scored against the handlers' decisions in `data/evals/`.

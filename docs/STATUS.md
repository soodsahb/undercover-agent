# Status

The claims pilot (`docs/PLAN.md`) and the agent's harness (`docs/PLAN_HARNESS.md`) are built.

## Running it

- `npm run dev` starts the backend on port 8000 and the dashboard on http://localhost:5173.
- `uv run -m backend.seed` rebuilds the database from `data/`, putting every claim back in the queue. Run it with the backend stopped, or restart the backend afterwards.
- `uv run -m agent` starts one run of the queue agent, which works every waiting claim.
- `uv run -m agent --cap 5` caps the run at five claims and leaves the rest waiting. Use this for trials.
- `uv run -m agent CLM-1001` works one named claim with a claim worker, with no queue agent.
- `UNDERCOVER_BACKEND_URL` points the agent at another backend, such as one on port 8002 with its own `UNDERCOVER_DB`, which keeps a trial away from your own data.
- The agent connects straight to DeepSeek with `DEEPSEEK_API_KEY` in `.env`. It uses `deepseek-flash` with low reasoning effort, or the model in `MODEL_NAME`.

## Built

- `backend/`: SQLite database seeded from `data/` (never `data/evals/`), at `undercover.db` or the path in `UNDERCOVER_DB`, created on startup when missing. `main.py` only wires the routers: `claims.py`, `documents.py`, `runs.py` and `reference.py`. `dependencies.py` gives each request its database connection.
  - Claims: `list_claims`, `get_claim` (with the decision, payment and the sections the agent read), `get_policy`, `get_claim_history`, `start_claim`, `record_step`, `list_steps`, `record_decision`, `pay_claim`, `sign_off_claim`, `list_handlers`.
  - Documents: `list_sections` and `read_section` serve the numbered sections of the policy wording and the claims manual, and refuse any other document with a 422. Each `read_section` is recorded against the claim.
  - Runs: `start_run(cap)`, `write_todos`, `get_current_run` and `finish_run`. `finish_run` refuses (409) until every claim within the cap has been worked and none is in progress.
  - Failures: `fail_claim`. A claim that fails before a decision goes back to waiting, and a second failure makes it `left_for_handler`. A failure after a decision keeps the decision, and an approval within the limit that was never paid is left for a handler. `start_run` recovers claims left in progress by a run that stopped. A claim is never decided or paid twice.
  - States: waiting, in progress, waiting for sign-off, decided and left for a handler. A payout over the limit in `company.json` waits for sign-off, and `pay_claim` refuses it with a 403 until a handler signs off.
  - `get_instructions` serves `backend/instructions_queue.md` and `backend/instructions_claim.md`.
  - A test checks that every operation follows the API rules.
- `agent/`, in four modules that depend one way, `__main__` then `harness` then `tools` then `api`:
  - `api.py`: the only module that talks to the backend. The address is `BACKEND_URL`, `http://localhost:8000` or `UNDERCOVER_BACKEND_URL`, and there is one function for each operation. A refusal raises `BackendError`.
  - `tools.py`: all eleven tools, each named after a backend operation (`work_claim` is the exception). The claim worker has seven: `get_claim`, `get_policy`, `get_claim_history`, `list_sections`, `read_section`, `record_decision` and `pay_claim`. Its tools take the claim from the run context, `ClaimContext`, so a worker acts on its own claim only. The queue agent has four: `list_claims`, `write_todos`, `work_claim` and `finish_run`, which take the run from `QueueContext`.
  - `harness.py`: the model, a fresh agent for each run with `create_agent`, the recording of every step on the claim, and failure recovery. `run(claim_id, thread_id)` works one claim and returns one line. `work_queue(cap)` starts a run and runs the queue agent, which plans the to-do list, chooses the order, hands each claim to a worker and finishes with a summary. It never decides a claim, and it sees only each worker's one-line report. Middleware gives a backend refusal to the model as the tool's result, and any other error fails the claim.
  - `__main__.py`: the command line.
  - The instructions are goals and rules, not scripts: `backend/instructions_claim.md` and `backend/instructions_queue.md`.
  - `agent/tests/test_structure.py` fails when a backend URL appears outside `api.py` or an import goes the wrong way.
- `dashboard/`: the queue (`/`) with counts by state, the agent's to-do list for the current run and a line per claim. A claim in full (`/claims/:claimId`) with its policy, earlier claims, the decision and payment, the agent's steps as it works, what the agent read and a sign-off form for a held payout. The instructions (`/instructions`) for running the queue and for working a claim, read only. Pages refresh every two seconds. Styled to `BRAND.md` in light and dark mode.
- `e2e/`: tests of the pages, the agent's steps appearing, the to-do list filling in, the sections read, a claim left for a handler and a handler signing off a held payout. Playwright runs its own backend on port 8001 with `e2e/undercover.db`, and its own dashboard on port 5174, so it can run next to `npm run dev`.

## Last live run

On December 1, 2026, after the review in `docs/HUMAN_REVIEW_HARNESS.md` restructured the agent and rewrote its instructions as goals, `uv run -m agent --cap 5` on `deepseek-flash` worked five claims in 10 minutes 52 seconds against a separate, freshly seeded backend. The agent chose CLM-1001, CLM-1008, CLM-1011, CLM-1018 and CLM-1010, kept its to-do list up to date, handed each claim to a worker and finished with a summary. Three claims were approved (CLM-1001 was paid, CLM-1008 and CLM-1011 are waiting for sign-off), one was declined (CLM-1010) and one was referred (CLM-1018). Nothing failed. The other 20 claims stayed waiting. The previous run, with the longer scripted instructions, took 10 minutes 7 seconds. The agent's cost was not measured, and these decisions have not been scored against the handlers' decisions in `data/evals/`.

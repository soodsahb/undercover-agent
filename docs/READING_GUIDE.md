# Reading guide: understand the code, in order

This guide is for someone who knows what UnderCover does but is new to reading code. It lists every file worth reading, in the order that makes each one easier to understand than the last. The files now carry plenty of comments that explain what each part does and why.

Plan on about 3 to 4 hours for everything, spread over a few sittings. You do not need to understand every line. Aim to understand what each file is for, and how the files connect.

## Step 0: The big picture (15 minutes)

UnderCover has three programs that talk to each other. Keep this picture in your head.

```
  You, in a browser                 The agent, in a terminal
          |                                   |
          v                                   v
  DASHBOARD (dashboard/)             AGENT (agent/)
  shows the queue, claims,           reads claims, looks things up,
  the to-do list, the steps          decides, pays
          \                                   /
           \         both talk over          /
            +-----> BACKEND (backend/) <----+
                     holds all the data,
                     enforces the rules,
                     stores it in undercover.db
```

The three rules that shape the design:

1. **Only the backend touches the data.** The dashboard and the agent just ask the backend questions over HTTP, the same way a browser asks a website for a page.
2. **The backend enforces the safety rules, not the agent.** For example, the agent can try to pay a $2,000 claim. The backend refuses until a human signs off.
3. **The agent has only the tools we give it.** It cannot sign off payments or open the handlers' answer key in `data/evals/`.

Words you will see a lot:

| Word | Meaning |
| --- | --- |
| Endpoint | One thing the backend can do, reached by a web address, such as `GET /api/claims/CLM-1001`. |
| Tool | A function the AI model is allowed to call. Each agent tool makes one backend request. |
| Agent | An AI model that calls tools in a loop until it has an answer. |
| Worker | The agent that decides one claim, from a clean start. |
| Queue agent | The "manager" agent that plans a run and hands claims to workers. |
| Run | One go at working the queue. It has a cap (the most claims to work) and a to-do list. |
| Step | One line in a claim's "Agent at work" list: a tool call, a result, a message or a failure. |
| Status | Where a claim stands: waiting, in progress, waiting for sign-off, decided, left for handler. |
| Seed | Fill the database from the files in `data/`. |
| Cap | The most claims a run may work, set with `--cap`. |

## Step 1: What the agent is told (20 minutes)

Start with the plain-English files. No programming needed, and they explain the job.

1. `data/README.md`: what is in the business data. Skim it.
2. `backend/instructions_claim.md`: the instructions the claim worker follows. This is the heart of how a claim is decided. Read it fully.
3. `backend/instructions_queue.md`: the instructions the queue agent follows to run a whole queue.

When you read these, ask: where do the steps tell the agent to look things up, and where do they tell it to stop?

## Step 2: The backend (60 to 75 minutes)

Read in this order. Each file builds on the one before.

1. `backend/models.py` (15 minutes). The shapes of the data: a claim, a decision, a payment, a run, a to-do item. Read the comments and notice which classes end in `Request`. Those are what a caller sends.
2. `backend/database.py` (15 minutes). The tables the data is stored in, and the `seed` function that fills them from `data/`. Read the comment above `SCHEMA` first. Notice that `data/evals/` is never read.
3. The endpoints, in `backend/`, one module for each part of the API (35 to 45 minutes). `main.py` is only the app, and it includes the four routers:
   - `claims.py`: the key module. Reading a claim, then `start_claim`, `record_decision`, `pay_claim`, `sign_off_claim` and `fail_claim`. Read `pay_claim` slowly. It is the $1,000 rule in code. Read `fail` for what happens to a claim that goes wrong.
   - `documents.py`: the sections of the wording and the manual, and the instructions.
   - `runs.py`: `start_run`, `write_todos` and `finish_run`. Read `finish_run` for the "did you miss a claim?" check.
   - `reference.py`: policies, customer history and handlers.
   - `dependencies.py`: the database connection each request is given.
4. `backend/seed.py` (2 minutes). The tiny command behind `uv run -m backend.seed`.

Try this while reading the endpoints: start the project with `npm run dev`, then open http://localhost:8000/docs in your browser. FastAPI draws a page listing every endpoint from these modules. You can press "Try it out" to call an endpoint and see the real answer.

## Step 3: The agent (45 to 60 minutes)

1. `agent/api.py` (5 minutes). The only module that talks to the backend: the address in one place and one function for each backend operation.
2. `agent/tools.py` (10 minutes). Every tool the two agents have, in one file. Notice how small each one is: one call to `api`. Notice what is missing (no sign-off, no evals), and that the worker's tools act on its own claim, which they get from the run context.
3. `agent/harness.py` (20 to 25 minutes). The harness: everything about running an agent that is not about claims.
   - `model()` picks DeepSeek.
   - `build_agent()` and `messages()` build an agent and stream what it does.
   - `steps()` turns a message into a line in the dashboard's step list.
   - `work()` is the loop for one claim. `run()` wraps it in a safety net, so one failure never stops a run.
   - `work_queue()` starts a run and runs the queue agent, which only ever sees each worker's one-line report.
4. `agent/__main__.py` (5 minutes). What actually runs when you type `uv run -m agent`.
5. `backend/instructions_claim.md` and `backend/instructions_queue.md` (5 minutes). What each agent is asked to achieve. They state a goal and the rules, not a script.

## Step 4: The dashboard (60 to 75 minutes)

This is React and TypeScript. The comments explain the ideas as they come up.

1. `dashboard/index.html` and `dashboard/src/main.tsx` (5 minutes). How the page starts.
2. `dashboard/src/App.tsx` (5 minutes). The header and the three pages.
3. `dashboard/src/api.ts` (15 minutes). The types that mirror `backend/models.py`, and the one place the dashboard calls the backend.
4. `dashboard/src/useLoad.ts` (10 minutes). The small helper that fetches data and refreshes it every 2 seconds. This one idea explains why the page updates live.
5. `dashboard/src/format.ts` (5 minutes). How money, dates and labels are shown.
6. The pages, in `dashboard/src/pages/`:
   - `QueuePage.tsx`: the home page.
   - `ClaimPage.tsx`: one claim in full.
   - `InstructionsPage.tsx`: the read-only instructions.
7. The pieces the pages use, in `dashboard/src/components/`:
   - `TodoList.tsx`: the agent's to-do list.
   - `StepList.tsx`: the live "Agent at work" list.
   - `DecisionPanel.tsx` and `SignOffForm.tsx`: the decision, and the human sign-off.
   - `SectionsRead.tsx`: what the agent read.
   - `PolicyPanels.tsx`, `Chips.tsx`, `Message.tsx`: smaller pieces.
8. `dashboard/src/styles.css` (skim for 5 minutes). Read the comment at the top, which explains the brand colors and how light and dark mode work.

## Step 5: The tests (optional, 30 minutes)

Tests show how the pieces are meant to behave. Each one has a header that says what it covers. They are the best examples of "what should happen".

1. `backend/tests/test_workflow.py`: the claim rules, including the $1,000 rule.
2. `backend/tests/test_runs.py`: failures, retries and the to-do list.
3. `agent/tests/test_agent.py`: how a fake model stands in for the real AI. Read `StubModel` and the first test.
4. `agent/tests/test_queue.py`: the queue agent's behavior, one situation per test.
5. `e2e/harness.spec.ts`: a real browser test that plays the agent through the backend and watches the dashboard update.

No test ever calls a real model, so running them costs nothing.

## Step 6: The plans (optional)

- `docs/SPEC.md`: what the business asked for.
- `docs/PLAN.md` and `docs/PLAN_HARNESS.md`: how the work was planned and what was checked at each phase. Good for seeing why things were built this way.
- `docs/STATUS.md`: what exists now and the last live trial.

## Files you can ignore

- `node_modules/`, `.venv/`, `uv.lock`, `package-lock.json`: installed libraries.
- `labs/`, `guides/`, `setup/`, `assets/`, `community_contributions/`: course material.
- `data/evals/`: the handlers' answer key. The agent must never see it, so there is no reason for you to open it either, unless you are scoring the agent.

## How to check your understanding

After the backend and agent steps, you should be able to answer these without looking:

1. What stops an agent paying a claim over $1,000? (`pay_claim` in `backend/claims.py`.)
2. What happens to a claim whose worker crashes? (`run()` in `agent/harness.py`, then `fail()` in `backend/claims.py`.)
3. Why does the queue agent not slow down as a run gets longer? (Each claim gets a fresh worker; the manager sees only a one-line report.)
4. Where does the "What the agent read" list come from? (`read_section` records it in the backend.)
5. How does the dashboard update while the agent works? (`useLoad` asks again every 2 seconds.)

If you get stuck on any file, ask me to explain a specific function or walk through a request from the dashboard to the database. The most useful single journey to trace is a claim being decided: `agent/tools.py` `record_decision` to `backend/claims.py` `record_decision` to the `decisions` table, then back out to `ClaimPage.tsx`.

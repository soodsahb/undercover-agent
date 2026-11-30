# Watch the agent in a trial

How to put the queue back to the start, run the agent on five claims, and watch what it does. All commands work in the VS Code terminal on Windows (PowerShell) and on a Mac.

A five-claim trial takes about 10 minutes and uses a small amount of DeepSeek credit. You need `DEEPSEEK_API_KEY` in the `.env` file at the root of the repo.

## What you need open

- **Terminal 1** runs the project (backend and dashboard) and stays open.
- **Terminal 2** runs the agent.
- **A browser** shows the dashboard at http://localhost:5173/

In VS Code, open a second terminal with the `+` button in the terminal panel.

## Step 1: Start from a fresh queue (reseed)

Reseeding wipes every decision, payment, step and to-do list and puts all 25 claims back to "Waiting". Do this before every trial.

Stop the project first, because it holds the database open. In Terminal 1, press `Ctrl+C` (if it is running). Then:

```
uv run -m backend.seed
```

You should see:

```
Seeded 25 claims, 50 policies, 49 customers and 3 handlers into undercover.db
```

## Step 2: Start the project (Terminal 1)

```
npm run dev
```

Wait until you see the backend say `Application startup complete` and Vite print `Local: http://localhost:5173/`. Leave this terminal alone.

Check it works by opening http://localhost:5173/ in your browser. You should see 25 claims, with 25 under "Waiting", and no to-do list yet.

## Step 3: Run the agent on five claims (Terminal 2)

```
uv run -m agent --cap 5
```

The `--cap 5` is important. It tells the agent to work at most five claims and leave the other 20 waiting, so the trial is cheap. Without it, the agent works the whole queue, which takes much longer and costs more.

The terminal prints one line each time a claim is finished, then a summary from the agent at the end. Nothing prints for the first minute or two while it plans and reads. That is normal.

## Step 4: What to watch in the browser

Keep the dashboard open while the agent runs. It refreshes itself every 2 seconds, so you do not need to reload.

| Where | What you will see |
| --- | --- |
| http://localhost:5173/ | The to-do list appears above the table when the agent writes its plan. Items move from "To do" to "In progress" to "Done". The counts at the top change as claims are decided. |
| Click a claim id in the list (for example `CLM-1008`) | The claim page. "Agent at work" fills with each tool the agent calls and each result. Click a "Result" line to open it. "What the agent read" lists the sections of the wording and the manual it looked up. |
| The "Decision" box on a claim | Appears when the agent decides: Approved, Declined or Referred, the payout, the section relied on, and the reason. |
| A claim marked "Waiting for sign-off" | The payout is over $1,000. The agent approved it but could not pay. The Decision box shows a sign-off form. |

Try signing one off: choose a handler (such as Dana Whitfield) and press "Sign off". The claim moves to "Decided" and shows "Paid ... signed off by ...".

Good claims to open while the run is going are the ones the agent picked first. The queue agent chooses the order itself, so read the to-do list to see which.

## Step 5: When it finishes

The agent's last message in Terminal 2 is its summary for the handlers. It also appears on the queue page under the to-do list, with "Finished". After a five-claim run you should see:

- the to-do list with every item "Done" (or "Left for handler" if something failed twice)
- five claims decided or waiting for sign-off, and 20 still "Waiting"
- no claim stuck "In progress"

## Looking behind the dashboard (optional)

The dashboard shows what the backend stores. You can ask the backend directly too. These work in PowerShell and on a Mac.

The current run and its to-do list:

```
curl http://localhost:8000/api/runs/current
```

In Windows PowerShell, `curl` is an alias for something else. If the output looks odd, use:

```
Invoke-RestMethod http://localhost:8000/api/runs/current | ConvertTo-Json -Depth 5
```

One claim in full, with its decision and the sections read:

```
Invoke-RestMethod http://localhost:8000/api/claims/CLM-1008 | ConvertTo-Json -Depth 5
```

Every step the agent took on a claim:

```
Invoke-RestMethod http://localhost:8000/api/claims/CLM-1008/steps | ConvertTo-Json -Depth 3
```

There is also a page that lists every backend operation and lets you try them: http://localhost:8000/docs

## Work just one claim

To watch the claim worker alone, with no queue agent and no to-do list, name the claim:

```
uv run -m agent CLM-1001
```

A claim that has already been worked answers "not started: Claim CLM-1001 is not waiting", so reseed first if you want to run it again.

## Run the whole queue

Only when you are ready to spend more time and credit. It works all 25 claims. My estimate is 40 to 60 minutes, based on about two minutes a claim in the five-claim trial:

```
uv run -m agent
```

## Stop and start over

- To stop the agent partway, press `Ctrl+C` in Terminal 2. A claim being worked will be left "In progress". The next run recovers it automatically and puts it back to "Waiting".
- To stop the project, press `Ctrl+C` in Terminal 1.
- To start over completely, stop the project, run `uv run -m backend.seed`, then `npm run dev` again.

## If something goes wrong

| What you see | What it means and what to do |
| --- | --- |
| `KeyError: 'DEEPSEEK_API_KEY'` | The key is missing. Add `DEEPSEEK_API_KEY=...` to the `.env` file in the repo root and run again. |
| `Connection refused` or `All connection attempts failed` | The backend is not running. Start `npm run dev` in Terminal 1 first. |
| The dashboard shows "Loading..." for a long time or an error message | The backend is not running, or is still starting. Wait for "Application startup complete". |
| The agent says `not started: Claim ... is not waiting` | That claim was already worked. Reseed to get a fresh queue. |
| The queue page shows an old state after code changes | The backend sometimes does not reload on Windows. Press `Ctrl+C` in Terminal 1 and run `npm run dev` again. |
| `Port 8000 is already in use` | An old backend is still running. Close the old terminal, or restart VS Code, then try again. |
| A claim shows "Left for handler" | The agent failed on it twice (for example a provider timeout). Open the claim page and look at its "Failed" steps for the reason. Nothing was decided twice. |
| The run seems stuck for several minutes | Reasoning models can be slow. A single claim often takes 1 to 3 minutes. Look at the "Agent at work" list of the claim in progress: if new lines keep appearing, it is working. |

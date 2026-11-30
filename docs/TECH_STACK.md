# Tech stack

- `backend/`: FastAPI and SQLite. Every API operation has an `operation_id`, a one-line docstring and no optional inputs. Paying a claim is a separate operation that takes the amount.
- `agent/`: LangChain's `create_agent`, in two parts. The queue agent runs the queue: it keeps a to-do list, hands each claim to a worker and finishes with a summary. The claim worker is a fresh agent for each claim, with one entry point that takes a claim id and a thread id. Both reach claims, the sections of the wording and the manual, and their instructions only through the backend's API. They connect straight to DeepSeek and use `deepseek-flash` with low reasoning effort by default, or the DeepSeek model in the environment variable `MODEL_NAME` if set, such as `deepseek-v4-pro`.
- `dashboard/`: React, Vite and TypeScript.
- `e2e/`: Playwright tests.
- `data/`: the business data the backend starts from. The agent never sees `data/evals/`, which holds the answer key.

Python 3.12 with uv, all in the root `pyproject.toml`. Node 26. The DeepSeek key is `DEEPSEEK_API_KEY` in `.env`.

# Code standards

1. Keep it simple, do not overcomplicate.
2. Comments only when necessary: say why, never narrate what the code does. Explanations for newcomers go in `docs/READING_GUIDE.md`.
3. Be concise: a short README and no emojis.
4. IMPORTANT: avoid overly defensive code. Handle exceptions only when necessary.
5. Use uv: ALWAYS `uv run`, NEVER `python3`.
6. TypeScript: strict mode, never `any`.

## Structure

7. One place for each fact. A service's address, an endpoint path, a model name and a status each appear once. All calls to a service go through one client module with one function per operation (`agent/api.py`, `dashboard/src/api.ts`). Nothing else builds a URL or sends a request, and no URL is written twice.
8. Modules have one job and depend one way. In `agent/`, `__main__` calls `harness`, which uses `tools`, which call `api`. The harness is how an agent runs: the model, the loop, recording, recovery. Tools are what it can do, all in `tools.py`. Business rules live in the backend, not in the agent. A module never imports another module's entry point, and never reaches back up the chain. The backend is a small `main.py` that wires routers, one module for each part of the API.
9. Use the framework before writing your own. Per-run state goes in `context_schema` and `ToolRuntime`, tool errors are handled by middleware, and the backend uses routers and dependencies. When a plan hand-rolls something a library does, it says why.
10. Instructions give an agent a goal, its rules and the knowledge it needs, never a numbered procedure. A step that must always happen is enforced in code, such as a backend check or a tool that does not exist, not asked for in prose.
11. Fixed structure rules get a test, so the checks catch them. See `agent/tests/test_structure.py`.

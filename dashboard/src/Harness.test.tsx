import { act, cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "./App";
import type { Run, Step } from "./api";
import { claim, history, policy, stubApi, summary } from "./testing";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function renderAt(path: string) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

const run: Run = {
  run_id: 3,
  cap: 5,
  waiting_at_start: 25,
  started_at: "2026-11-30T09:00:00+00:00",
  finished_at: null,
  summary: null,
  todos: [
    { claim_id: "CLM-1001", text: "Decide the delay", status: "done" },
    { claim_id: "CLM-1002", text: "Decide the baggage", status: "in_progress" },
    { claim_id: "CLM-1003", text: "Decide the medical", status: "todo" },
    {
      claim_id: "CLM-1004",
      text: "Decide the theft",
      status: "left_for_handler",
    },
  ],
};

it("shows the to-do list for the current run", async () => {
  stubApi({ "GET /api/claims": [summary], "GET /api/runs/current": run });
  renderAt("/");
  const list = await screen.findByRole("list", { name: "" });
  const items = within(list).getAllByRole("listitem");
  expect(items).toHaveLength(4);
  expect(within(items[0]).getByText("Done")).toBeDefined();
  expect(within(items[1]).getByText("In progress")).toBeDefined();
  expect(within(items[2]).getByText("To do")).toBeDefined();
  expect(within(items[3]).getByText("Left for handler")).toBeDefined();
  expect(
    within(items[0])
      .getByRole("link", { name: "CLM-1001" })
      .getAttribute("href"),
  ).toBe("/claims/CLM-1001");
  expect(screen.getByText(/Run 3, up to 5 claims/)).toBeDefined();
});

it("updates the to-do list as the agent works", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const routes: Record<string, unknown> = {
    "GET /api/claims": [summary],
    "GET /api/runs/current": { ...run, todos: [] },
  };
  stubApi(routes);
  renderAt("/");
  expect(await screen.findByText(/has not planned its work/)).toBeDefined();

  routes["GET /api/runs/current"] = run;
  await act(() => vi.advanceTimersByTimeAsync(2000));
  expect(screen.getByText("Decide the delay")).toBeDefined();

  routes["GET /api/runs/current"] = {
    ...run,
    finished_at: "2026-11-30T09:10:00+00:00",
    summary: "Worked four claims.",
  };
  await act(() => vi.advanceTimersByTimeAsync(2000));
  expect(screen.getByText("Worked four claims.")).toBeDefined();
  expect(screen.getByText(/Finished/)).toBeDefined();
});

it("shows no to-do list when there has been no run", async () => {
  stubApi({ "GET /api/claims": [summary] });
  renderAt("/");
  await screen.findByRole("link", { name: "CLM-1002" });
  expect(screen.queryByText("The agent's to-do list")).toBeNull();
});

it("counts claims left for a handler", async () => {
  stubApi({
    "GET /api/claims": [{ ...summary, status: "left_for_handler" }],
  });
  renderAt("/");
  expect(await screen.findByLabelText("Left for handler: 1")).toBeDefined();
  const row = screen.getByRole("row", { name: /CLM-1002/ });
  expect(within(row).getByText("Left for handler")).toBeDefined();
});

function showClaim(overrides: Partial<typeof claim>, steps: Step[] = []) {
  stubApi({
    "GET /api/claims/CLM-1002": { ...claim, ...overrides },
    "GET /api/claims/CLM-1002/steps": steps,
    "GET /api/policies/POL-2002": policy,
    "GET /api/customers/CUS-3002/claims": history,
  });
  renderAt("/claims/CLM-1002");
}

it("lists the sections the agent read", async () => {
  showClaim({
    sections_read: [
      { document: "manual", number: 9, title: "Repeat claims" },
      { document: "wording", number: 3, title: "Trip Delay" },
    ],
  });
  expect(
    await screen.findByText("Manual section 9, Repeat claims"),
  ).toBeDefined();
  expect(screen.getByText("Wording section 3, Trip Delay")).toBeDefined();
});

it("says nothing has been read yet", async () => {
  showClaim({});
  expect(await screen.findByText(/Nothing yet/)).toBeDefined();
});

it("shows a failure step", async () => {
  showClaim({}, [
    {
      step_id: 1,
      thread_id: "t-1",
      kind: "failure",
      content: "TimeoutError: the provider timed out",
      created_at: "2026-11-30T09:00:00+00:00",
    },
  ]);
  expect(
    await screen.findByText("TimeoutError: the provider timed out"),
  ).toBeDefined();
  expect(screen.getByText("Failed")).toBeDefined();
});

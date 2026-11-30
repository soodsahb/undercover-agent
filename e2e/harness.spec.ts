import { type APIRequestContext, expect, test } from "@playwright/test";

// These tests stand in for the queue agent and its workers by calling the API
// through the dashboard's proxy, and watch the pages update without a reload.

async function send(
  request: APIRequestContext,
  path: string,
  data: object,
  method: "post" | "put" = "post",
) {
  const response = await request[method](path, { data });
  expect(response.ok()).toBe(true);
}

const todo = (claimId: string, status: string) => ({
  claim_id: claimId,
  text: `Decide ${claimId}`,
  status,
});

test("the to-do list fills in and the claim shows what was read", async ({
  page,
  request,
}) => {
  await page.goto("/");
  await expect(page.getByRole("link", { name: /^CLM-/ })).toHaveCount(25);

  const run = await request.post("/api/runs", { data: { cap: 3 } });
  const { run_id: runId } = (await run.json()) as { run_id: number };
  const todos = `/api/runs/${String(runId)}/todos`;
  await send(
    request,
    todos,
    { items: [todo("CLM-1005", "todo"), todo("CLM-1006", "todo")] },
    "put",
  );
  const list = page.getByRole("region", { name: "The agent's to-do list" });
  await expect(list.getByText("Decide CLM-1005")).toBeVisible();
  await expect(list.getByText("To do")).toHaveCount(2);

  await send(request, "/api/claims/CLM-1005/start", { thread_id: "e2e-h1" });
  await send(
    request,
    todos,
    { items: [todo("CLM-1005", "in_progress"), todo("CLM-1006", "todo")] },
    "put",
  );
  await expect(list.getByText("In progress")).toBeVisible();

  const manual = "/api/claims/CLM-1005/documents/manual/sections/9";
  expect((await request.get(manual)).ok()).toBe(true);
  await send(
    request,
    "/api/claims/CLM-1005/decision",
    {
      decision: "refer",
      payout: 0,
      section: "Manual section 9, Repeat claims",
      reason: "A third claim in 12 months.",
    },
    "post",
  );
  await send(
    request,
    todos,
    { items: [todo("CLM-1005", "done"), todo("CLM-1006", "todo")] },
    "put",
  );
  await expect(list.getByText("Done")).toBeVisible();

  await page.getByRole("link", { name: "CLM-1005" }).first().click();
  const read = page.getByRole("region", { name: "What the agent read" });
  await expect(read.getByText("Manual section 9, Repeat claims")).toBeVisible();
});

test("a claim that fails twice is left for a handler", async ({
  page,
  request,
}) => {
  for (const thread of ["e2e-f1", "e2e-f2"]) {
    await send(request, "/api/claims/CLM-1007/start", { thread_id: thread });
    await send(request, "/api/claims/CLM-1007/failure", {
      reason: "TimeoutError: the provider timed out",
    });
  }
  await page.goto("/");
  const row = page.getByRole("row", { name: /CLM-1007/ });
  await expect(row.getByText("Left for handler")).toBeVisible();
  await expect(page.getByLabel("Left for handler: 1")).toBeVisible();

  await page.goto("/claims/CLM-1007");
  await expect(
    page.getByText("TimeoutError: the provider timed out").first(),
  ).toBeVisible();
});

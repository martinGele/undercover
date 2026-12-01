import { expect, test } from "@playwright/test";

test("the to-do list fills in and is ticked off as the agent works", async ({
  page,
  request,
}) => {
  await page.goto("/");
  const panel = page.getByRole("region", { name: "Agent's to-do list" });
  await expect(panel.getByText("The agent has not run yet.")).toBeVisible();

  const run = (await (
    await request.post("/api/runs", { data: { cap: 2 } })
  ).json()) as { run_id: number };
  await expect(
    panel.getByText("The agent is planning its work."),
  ).toBeVisible();

  const write = (first: string, second: string) =>
    request.put(`/api/runs/${String(run.run_id)}/todos`, {
      data: {
        todos: [
          { text: "CLM-1007 Bag lost by the airline", status: first },
          { text: "CLM-1008 Trip canceled after a tornado", status: second },
        ],
      },
    });
  await write("in_progress", "to_do");
  const items = panel.getByRole("listitem");
  await expect(items).toHaveText([
    "In progress CLM-1007 Bag lost by the airline",
    "To do CLM-1008 Trip canceled after a tornado",
  ]);

  await write("done", "left_for_handler");
  await expect(items).toHaveText([
    "Done CLM-1007 Bag lost by the airline",
    "Left for a handler CLM-1008 Trip canceled after a tornado",
  ]);
  await expect(panel.getByText("still working")).toBeVisible();

  await request.post(`/api/runs/${String(run.run_id)}/finish`, {
    data: { summary: "Worked two claims. One is left for a handler." },
  });
  await expect(panel.getByText("Summary for the handlers")).toBeVisible();
  await expect(
    panel.getByText("Worked two claims. One is left for a handler."),
  ).toBeVisible();
});

test("a claim that fails twice is left for a handler", async ({
  page,
  request,
}) => {
  for (const reason of ["The provider timed out.", "The model call failed."]) {
    expect((await request.post("/api/claims/CLM-1006/start")).ok()).toBe(true);
    const failed = await request.post("/api/claims/CLM-1006/failure", {
      data: { reason },
    });
    expect(failed.ok()).toBe(true);
  }

  await page.goto("/");
  const row = page.getByRole("row").filter({ hasText: "CLM-1006" });
  await expect(row.getByText("Left for a handler")).toBeVisible();

  await row.getByRole("link", { name: "CLM-1006" }).click();
  await expect(
    page.locator(".claim-header").getByText("Left for a handler"),
  ).toBeVisible();
  await expect(
    page.getByText(
      "Failed: The provider timed out. It is back in the queue to be tried again.",
    ),
  ).toBeVisible();
  await expect(
    page.getByText(
      "Failed: The model call failed. It has failed twice and is left for a handler.",
    ),
  ).toBeVisible();
});

import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Run } from "../api";
import { mockApi } from "../testing";
import { RunPanel } from "./RunPanel";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const run: Run = {
  run_id: 3,
  cap: 5,
  started_at: "2026-12-01 19:12:15",
  finished_at: null,
  summary: null,
  todos: [
    { text: "CLM-1001 Flight home canceled", status: "done" },
    { text: "CLM-1003 Laptop damaged", status: "in_progress" },
    { text: "CLM-1004 Bag stolen", status: "to_do" },
    { text: "CLM-1005 Passport lost", status: "left_for_handler" },
  ],
};

async function panel() {
  render(<RunPanel />);
  return within(
    await screen.findByRole("region", { name: "Agent's to-do list" }),
  );
}

it("shows each item with its status", async () => {
  mockApi({ "/api/runs/current": run });
  const found = await panel();
  const items = await found.findAllByRole("listitem");
  expect(items.map((item) => item.textContent)).toEqual([
    "Done CLM-1001 Flight home canceled",
    "In progress CLM-1003 Laptop damaged",
    "To do CLM-1004 Bag stolen",
    "Left for a handler CLM-1005 Passport lost",
  ]);
  expect(found.getByText("Left for a handler").className).toBe(
    "badge left_for_handler",
  );
  expect(found.getByText(/capped at 5 claims/).textContent).toContain(
    "still working",
  );
  expect(found.queryByText("Summary for the handlers")).toBeNull();
});

it("shows the summary once the run is finished", async () => {
  mockApi({
    "/api/runs/current": {
      ...run,
      finished_at: "2026-12-01 19:14:02",
      summary: "Worked four claims.\nOne is left for a handler.",
    },
  });
  const found = await panel();
  expect(await found.findByText("Summary for the handlers")).toBeDefined();
  expect(found.getByText(/Worked four claims/).textContent).toBe(
    "Worked four claims.\nOne is left for a handler.",
  );
  expect(found.getByText(/capped at 5 claims/).textContent).toContain(
    "finished 2026-12-01 19:14",
  );
});

it("says so before the first run", async () => {
  mockApi({ "/api/runs/current": null });
  const found = await panel();
  expect(await found.findByText("The agent has not run yet.")).toBeDefined();
});

it("says while the agent is still planning", async () => {
  mockApi({ "/api/runs/current": { ...run, todos: [] } });
  const found = await panel();
  expect(
    await found.findByText("The agent is planning its work."),
  ).toBeDefined();
});

it("says when the run can't be loaded", async () => {
  mockApi({});
  const found = await panel();
  expect(
    await found.findByText("Could not load the agent's run."),
  ).toBeDefined();
});

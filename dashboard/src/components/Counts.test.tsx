import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { summary } from "../testing";
import { Counts } from "./Counts";

afterEach(() => {
  cleanup();
});

it("counts the claims in each state, in order", () => {
  render(
    <Counts
      claims={[
        summary,
        { ...summary, claim_id: "CLM-1002" },
        { ...summary, claim_id: "CLM-1003", status: "needs_handler" },
      ]}
    />,
  );
  const counts = screen.getByRole("region", { name: "Claims by state" });
  expect(counts.className).toBe("counts");
  const panels = Array.from(counts.children);
  expect(panels.map((panel) => panel.className)).toEqual([
    "panel count waiting",
    "panel count in_progress",
    "panel count awaiting_signoff",
    "panel count decided",
    "panel count needs_handler",
  ]);
  expect(panels.map((panel) => panel.textContent)).toEqual([
    "2Waiting",
    "0In progress",
    "0Waiting for sign-off",
    "0Decided",
    "1Left for a handler",
  ]);
  expect(within(counts).getByText("2").className).toBe("number");
});

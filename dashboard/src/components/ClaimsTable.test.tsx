import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { summary } from "../testing";
import { ClaimsTable } from "./ClaimsTable";

afterEach(() => {
  cleanup();
});

it("lists each claim with a link, its amounts and its state", () => {
  render(
    <ClaimsTable
      claims={[
        summary,
        {
          ...summary,
          claim_id: "CLM-1002",
          status: "decided",
          decision: "approve",
          payout: 1250,
        },
      ]}
    />,
  );
  const [header, waiting, decided] = screen.getAllByRole("row");
  expect(
    within(header)
      .getAllByRole("columnheader")
      .map((cell) => [cell.textContent, cell.className]),
  ).toEqual([
    ["Claim", ""],
    ["Customer", ""],
    ["Type", ""],
    ["Summary", ""],
    ["Claimed", "amount"],
    ["Payout", "amount"],
    ["State", ""],
  ]);
  expect(
    within(waiting)
      .getAllByRole("cell")
      .map((cell) => [cell.textContent, cell.className]),
  ).toEqual([
    ["CLM-1001", ""],
    ["Maya Patel", ""],
    ["Trip delay", ""],
    ["Flight home canceled", ""],
    ["$420.00", "amount mono"],
    ["", "amount mono"],
    ["Waiting", ""],
  ]);
  const link = within(decided).getByRole("link", { name: "CLM-1002" });
  expect(link.getAttribute("href")).toBe("#/claims/CLM-1002");
  expect(link.className).toBe("mono");
  expect(within(decided).getByText("$1,250.00")).toBeDefined();
  expect(within(decided).getByText("Decided").className).toBe("badge decided");
});

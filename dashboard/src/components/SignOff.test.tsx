import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { mockApi } from "../testing";
import { SignOff } from "./SignOff";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("signs off the claim it is given, for the payout it is given", async () => {
  const fetch = mockApi({
    "/api/handlers": [
      { handler_id: "HND-01", name: "Dana Whitfield", role: "Senior" },
    ],
    "POST /api/claims/CLM-1003/signoff": {},
  });
  const onSignedOff = vi.fn();
  render(
    <SignOff claimId="CLM-1003" payout={2500} onSignedOff={onSignedOff} />,
  );
  expect(screen.getByText("$2,500.00").className).toBe("mono");
  await screen.findByRole("option", { name: "Dana Whitfield" });
  fireEvent.change(screen.getByLabelText("Handler"), {
    target: { value: "HND-01" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Sign off and pay $2,500.00" }),
  );
  await waitFor(() => {
    expect(onSignedOff).toHaveBeenCalledOnce();
  });
  const posted = fetch.mock.calls.filter(([, init]) => init?.method === "POST");
  expect(posted.map(([path]) => path)).toEqual([
    "/api/claims/CLM-1003/signoff",
  ]);
  expect(screen.queryByRole("alert")).toBeNull();
});

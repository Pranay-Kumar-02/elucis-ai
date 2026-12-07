import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { healthyResponse, json, mockFetch, renderSignedIn } from "@/test/utils";

describe("app shell keyboard access", () => {
  it("offers a skip link first, which leads to the main content", async () => {
    mockFetch({ "/api/v1/health": () => json(healthyResponse) });
    await renderSignedIn("/workspaces");
    const skip = screen.getByRole("link", { name: "Skip to main content" });
    expect(skip).toHaveAttribute("href", "#main");
    expect(screen.getByRole("main")).toHaveAttribute("id", "main");
    await userEvent.tab();
    expect(skip).toHaveFocus(); // the first stop for a keyboard user
  });
});

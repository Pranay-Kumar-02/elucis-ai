import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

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

describe("lost connection", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("says the server is not reachable and keeps the page", async () => {
    mockFetch({
      "/api/v1/health": () => {
        throw new TypeError("Failed to fetch");
      },
    });
    await renderSignedIn("/workspaces");
    expect(await screen.findByText("The server can’t be reached.")).toBeInTheDocument();
    expect(screen.getByText("Server not reachable")).toBeInTheDocument();
    expect(screen.queryByText("All systems operational")).toBeNull();
    expect(screen.getByRole("main")).toBeInTheDocument();
  });

  it("still asks the local API when the browser has no internet connection", async () => {
    vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
    window.dispatchEvent(new Event("offline"));
    try {
      mockFetch({ "/api/v1/health": () => json(healthyResponse) });
      await renderSignedIn("/workspaces");
      expect(await screen.findByText("AI features paused")).toBeInTheDocument();
    } finally {
      window.dispatchEvent(new Event("online"));
    }
  });
});

import { onlineManager } from "@tanstack/react-query";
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

describe("lost connection", () => {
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

  it("notices at once when the browser goes offline", async () => {
    let down = false;
    mockFetch({
      "/api/v1/health": () => {
        if (down) throw new TypeError("Failed to fetch");
        return json(healthyResponse);
      },
    });
    await renderSignedIn("/workspaces");
    expect(await screen.findByText("AI features paused")).toBeInTheDocument();
    down = true;
    window.dispatchEvent(new Event("offline"));
    try {
      expect(await screen.findByText("The server can’t be reached.")).toBeInTheDocument();
    } finally {
      window.dispatchEvent(new Event("online"));
    }
  });

  it("still asks the local API when the browser has no internet connection", async () => {
    onlineManager.setOnline(false);
    try {
      mockFetch({ "/api/v1/health": () => json(healthyResponse) });
      await renderSignedIn("/workspaces");
      expect(await screen.findByText("AI features paused")).toBeInTheDocument();
    } finally {
      onlineManager.setOnline(true);
    }
  });
});

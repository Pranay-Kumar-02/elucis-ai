import { act, fireEvent, render, screen } from "@testing-library/react";
import { useEffect } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SculptureScene } from "@/features/auth/SculptureScene";
import { saveTheme } from "@/lib/theme";
import { mockFetch, notSignedIn, renderRoute } from "@/test/utils";

const scene = vi.hoisted((): { fails: boolean; lose: () => void } => ({
  fails: false,
  lose: () => undefined,
}));

// jsdom cannot draw WebGL: this stands in for the scene and reports its first frame.
vi.mock("@/features/auth/sculpture/Sculpture", () => ({
  default: function FakeSculpture({
    theme,
    active,
    onReady,
    onLost,
  }: {
    theme: string;
    active: boolean;
    onReady: () => void;
    onLost: () => void;
  }) {
    if (scene.fails) throw new Error("no graphics context");
    useEffect(() => {
      scene.lose = onLost;
      onReady();
    }, [onReady, onLost]);
    return <canvas data-testid="canvas" data-theme={theme} data-active={active} />;
  },
}));

function browser({ wide = true, reduced = false, webgl = true }) {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query.includes("min-width") ? wide : reduced,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(
    (webgl ? { getExtension: () => null } : null) as never,
  );
}

/** Lets the page settle, which is when the live scene would start. */
async function settle() {
  fireEvent.load(screen.getByTestId("sculpture-still"));
  await act(async () => {
    await vi.advanceTimersByTimeAsync(1000);
  });
}

describe("SculptureScene", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    scene.fails = false;
  });
  afterEach(() => {
    vi.useRealTimers();
    window.localStorage.clear();
  });

  it("shows the still first and swaps in the live scene after its first frame", async () => {
    browser({});
    render(<SculptureScene />);
    expect(screen.getByTestId("sculpture-still")).not.toHaveClass("opacity-0");
    expect(screen.queryByTestId("canvas")).not.toBeInTheDocument();
    await settle();
    expect(screen.getByTestId("canvas")).toBeInTheDocument();
    expect(screen.getByTestId("sculpture-still")).toHaveClass("opacity-0");
  });

  it("stays a still image, with no graphics context, where 3D is not wanted", async () => {
    browser({});
    const context = vi.spyOn(HTMLCanvasElement.prototype, "getContext");
    render(<SculptureScene still />);
    await settle();
    expect(screen.getByTestId("sculpture-still")).not.toHaveClass("opacity-0");
    expect(screen.queryByTestId("canvas")).not.toBeInTheDocument();
    expect(context).not.toHaveBeenCalled();
  });

  it.each([
    ["/sign-in", true],
    ["/register", false],
  ])("%s starts 3D: %s", async (path, starts) => {
    browser({});
    mockFetch({ "/api/v1/auth/me": notSignedIn });
    // The page's code loads in real time; only the wait before 3D uses the fake clock.
    vi.useRealTimers();
    renderRoute(path);
    await screen.findByTestId("sculpture-still");
    vi.useFakeTimers();
    await settle();
    expect(screen.queryAllByTestId("canvas")).toHaveLength(starts ? 1 : 0);
  });

  it("waits while the person is typing", async () => {
    browser({});
    render(<SculptureScene />);
    fireEvent.load(screen.getByTestId("sculpture-still"));
    for (let key = 0; key < 4; key += 1) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(600);
      });
      fireEvent.keyDown(window, { key: "a" });
    }
    expect(screen.queryByTestId("canvas")).not.toBeInTheDocument();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(screen.getByTestId("canvas")).toBeInTheDocument();
  });

  it.each([
    ["on a phone", { wide: false }],
    ["with reduced motion", { reduced: true }],
    ["without WebGL", { webgl: false }],
  ])("keeps the still %s", async (_, options) => {
    browser(options);
    render(<SculptureScene />);
    await settle();
    expect(screen.queryByTestId("canvas")).not.toBeInTheDocument();
    expect(screen.getByTestId("sculpture-still")).not.toHaveClass("opacity-0");
  });

  it("follows the theme, in the still and in the live scene", async () => {
    browser({});
    render(<SculptureScene />);
    act(() => {
      saveTheme("light");
    });
    expect(screen.getByTestId("sculpture-still")).toHaveAttribute(
      "src",
      expect.stringContaining("light"),
    );
    await settle();
    expect(screen.getByTestId("canvas")).toHaveAttribute("data-theme", "light");
    act(() => {
      saveTheme("dark");
    });
    expect(screen.getByTestId("sculpture-still")).toHaveAttribute(
      "src",
      expect.stringContaining("dark"),
    );
    expect(screen.getByTestId("canvas")).toHaveAttribute("data-theme", "dark");
  });

  it("stops drawing while the tab is hidden", async () => {
    browser({});
    render(<SculptureScene />);
    await settle();
    expect(screen.getByTestId("canvas")).toHaveAttribute("data-active", "true");
    const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(true);
    fireEvent(document, new Event("visibilitychange"));
    expect(screen.getByTestId("canvas")).toHaveAttribute("data-active", "false");
    hidden.mockReturnValue(false);
    fireEvent(document, new Event("visibilitychange"));
    expect(screen.getByTestId("canvas")).toHaveAttribute("data-active", "true");
  });

  it("goes back to the still when the scene fails or loses its graphics context", async () => {
    browser({});
    const { unmount } = render(<SculptureScene />);
    await settle();
    act(() => {
      scene.lose();
    });
    expect(screen.queryByTestId("canvas")).not.toBeInTheDocument();
    expect(screen.getByTestId("sculpture-still")).not.toHaveClass("opacity-0");
    unmount();

    vi.spyOn(console, "error").mockImplementation(() => undefined);
    scene.fails = true;
    render(<SculptureScene />);
    await settle();
    expect(screen.queryByTestId("canvas")).not.toBeInTheDocument();
    expect(screen.getByTestId("sculpture-still")).not.toHaveClass("opacity-0");
  });
});

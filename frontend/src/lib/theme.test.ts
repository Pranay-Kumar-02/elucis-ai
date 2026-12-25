import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import html from "../../index.html?raw";
import { initTheme, readTheme, saveTheme, useTheme } from "@/lib/theme";

const root = document.documentElement;

/** A system setting the test can change, as the operating system would. */
function system(dark: boolean) {
  const listeners = new Set<() => void>();
  const state = { dark };
  vi.stubGlobal("matchMedia", () => ({
    get matches() {
      return state.dark;
    },
    addEventListener: (_: string, run: () => void) => listeners.add(run),
    removeEventListener: (_: string, run: () => void) => listeners.delete(run),
  }));
  return (next: boolean) => {
    state.dark = next;
    listeners.forEach((run) => {
      run();
    });
  };
}

beforeEach(() => {
  window.localStorage.clear();
  root.classList.remove("dark");
});
afterEach(() => {
  window.localStorage.clear();
  root.classList.remove("dark");
});

describe("theme", () => {
  it("follows the system until someone chooses, then keeps the choice", () => {
    const change = system(true);
    initTheme();
    expect(readTheme()).toBe("dark");
    expect(root).toHaveClass("dark");
    change(false);
    expect(readTheme()).toBe("light");
    expect(root).not.toHaveClass("dark");

    saveTheme("dark");
    expect(root).toHaveClass("dark");
    change(true);
    change(false);
    expect(readTheme()).toBe("dark");
    expect(root).toHaveClass("dark");
    saveTheme("light");
    change(true);
    expect(readTheme()).toBe("light");
    expect(root).not.toHaveClass("dark");
  });

  it("tells components when the theme changes", () => {
    system(false);
    const { result } = renderHook(useTheme);
    expect(result.current).toBe("light");
    act(() => {
      saveTheme("dark");
    });
    expect(result.current).toBe("dark");
  });

  it.each([
    ["the system setting on a first visit", null, true, true],
    ["a light system on a first visit", null, false, false],
    ["the saved choice over the system", "light", true, false],
    ["the saved dark choice", "dark", false, true],
  ])("sets the page before the app loads: %s", (_, saved, systemDark, dark) => {
    system(systemDark);
    if (saved) window.localStorage.setItem("pmc.theme", saved);
    const page = new DOMParser().parseFromString(html, "text/html");
    const script = page.head.querySelector("script:not([src])");
    expect(script).not.toBeNull();
    window.eval(script?.textContent ?? "");
    expect(root.classList.contains("dark")).toBe(dark);
    expect(root.style.colorScheme).toBe(dark ? "dark" : "light");
  });
});

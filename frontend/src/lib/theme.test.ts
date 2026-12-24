import { afterEach, describe, expect, it } from "vitest";

import { readTheme, saveTheme } from "@/lib/theme";

afterEach(() => {
  window.localStorage.clear();
  document.documentElement.classList.remove("dark");
});

describe("theme", () => {
  it("is dark until someone chooses, then keeps the choice", () => {
    expect(readTheme()).toBe("dark");
    saveTheme("light");
    expect(readTheme()).toBe("light");
    expect(document.documentElement).not.toHaveClass("dark");
    saveTheme("dark");
    expect(document.documentElement).toHaveClass("dark");
    saveTheme("system");
    expect(readTheme()).toBe("system");
  });
});

import { useSyncExternalStore } from "react";

/** Light or dark. The system setting decides until someone chooses; the choice is kept per browser. */
export type Theme = "light" | "dark";

const STORAGE_KEY = "pmc.theme";
const media = () => window.matchMedia("(prefers-color-scheme: dark)");
const listeners = new Set<() => void>();

function savedTheme(): Theme | null {
  try {
    const value = window.localStorage.getItem(STORAGE_KEY);
    return value === "light" || value === "dark" ? value : null;
  } catch {
    return null;
  }
}

export function readTheme(): Theme {
  return savedTheme() ?? (media().matches ? "dark" : "light");
}

function applyTheme(theme: Theme): void {
  document.documentElement.classList.toggle("dark", theme === "dark");
  document.documentElement.style.colorScheme = theme;
  listeners.forEach((listener) => {
    listener();
  });
}

export function saveTheme(theme: Theme): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, theme);
  } catch {
    // Storage can be unavailable (private mode); the choice then lasts for this page only.
  }
  applyTheme(theme);
}

/** The script in index.html sets the theme before first paint; this keeps it in step after that. */
export function initTheme(): void {
  applyTheme(readTheme());
  media().addEventListener("change", () => {
    if (!savedTheme()) applyTheme(readTheme());
  });
}

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
};
const shownTheme = (): Theme =>
  document.documentElement.classList.contains("dark") ? "dark" : "light";

/** The theme on screen, kept current when it changes. */
export function useTheme(): Theme {
  return useSyncExternalStore(subscribe, shownTheme);
}

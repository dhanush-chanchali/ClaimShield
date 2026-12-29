import { MouseEvent, useCallback, useEffect, useLayoutEffect, useState } from "react";
import { flushSync } from "react-dom";
import { prefersReducedMotion } from "../lib/scroll";

export type ThemeMode = "light" | "dark";

// Keep in step with the inline script in index.html, which applies the theme before first paint.
const STORAGE_KEY = "claimshield-theme";

function readSavedTheme(): ThemeMode | null {
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    return saved === "dark" || saved === "light" ? saved : null;
  } catch {
    return null;
  }
}

function systemTheme(): ThemeMode {
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

/** Follows the OS theme until the user picks one; only an explicit choice is saved. */
export function useTheme(): { theme: ThemeMode; toggleTheme: (e: MouseEvent) => void } {
  const [theme, setTheme] = useState<ThemeMode>(() => readSavedTheme() ?? systemTheme());

  useLayoutEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark");
  }, [theme]);

  useEffect(() => {
    const query = window.matchMedia("(prefers-color-scheme: dark)");
    const onChange = () => {
      if (!readSavedTheme()) setTheme(systemTheme());
    };
    query.addEventListener("change", onChange);
    return () => query.removeEventListener("change", onChange);
  }, []);

  const toggleTheme = useCallback(
    (e: MouseEvent) => {
      const next: ThemeMode = theme === "dark" ? "light" : "dark";
      try {
        window.localStorage.setItem(STORAGE_KEY, next);
      } catch {
        // Storage can be blocked; the toggle still works for this visit.
      }
      // Not every browser has view transitions; without them the theme simply switches.
      if (!document.startViewTransition || prefersReducedMotion()) {
        setTheme(next);
        return;
      }
      const button = e.currentTarget.getBoundingClientRect();
      const root = document.documentElement.style;
      root.setProperty("--reveal-x", `${button.left + button.width / 2}px`);
      root.setProperty("--reveal-y", `${button.top + button.height / 2}px`);
      document.startViewTransition(() => flushSync(() => setTheme(next)));
    },
    [theme]
  );

  return { theme, toggleTheme };
}

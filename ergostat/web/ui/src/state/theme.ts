import { useCallback, useState } from "react";

/* The page's colour theme: the system's (the default: the stylesheet follows prefers-color-scheme), or light or dark
   chosen here, whatever the system says. The choice is set on <html> as data-theme (styles/style.css reads it) and
   kept in this browser (localStorage: a convenience, read and written in try/catch, never needed). Charts drawn on a
   canvas hear of a change by the THEME_EVENT (components/charts/theme.ts useScheme). */

export type Theme = "system" | "light" | "dark";
export const THEMES: Theme[] = ["system", "light", "dark"];
export const THEME_WORDS: Record<Theme, string> = { system: "Auto", light: "Light", dark: "Dark" };
export const THEME_EVENT = "ergostat-theme";

const KEY = "ergostat.theme";
const isTheme = (v: unknown): v is Theme => v === "system" || v === "light" || v === "dark";

export function keptTheme(): Theme {
  try {
    const v = localStorage.getItem(KEY);
    return isTheme(v) ? v : "system";
  } catch {
    return "system";
  }
}

/** Sets the theme on the page now: called before the first render (main.tsx) and on each choice. */
export function applyTheme(t: Theme) {
  const el = document.documentElement;
  if (t === "system") delete el.dataset.theme; else el.dataset.theme = t;
  window.dispatchEvent(new Event(THEME_EVENT));
}

export function useTheme(): { theme: Theme; setTheme: (t: Theme) => void } {
  const [theme, set] = useState<Theme>(keptTheme);
  const setTheme = useCallback((t: Theme) => {
    try {
      if (t === "system") localStorage.removeItem(KEY); else localStorage.setItem(KEY, t);
    } catch { /* this page only */ }
    applyTheme(t);
    set(t);
  }, []);
  return { theme, setTheme };
}

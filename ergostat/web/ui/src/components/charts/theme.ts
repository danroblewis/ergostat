import { useEffect, useState } from "react";
import type uPlot from "uplot";
import { THEME_EVENT } from "../../state/theme";

/* Charts in the page's theme. uPlot draws its axes, ticks and grid on a canvas, where CSS does not reach: their colours
   are read here from the page's tokens (--muted, --line, styles/style.css), light or dark, and a chart is drawn again
   when the theme changes (useScheme). */

const DARK = "(prefers-color-scheme: dark)";

/** Dark now: a theme chosen in the header (data-theme on <html>: state/theme.ts) wins, else the system's. */
function darkNow(query: MediaQueryList | null): boolean {
  const chosen = typeof document !== "undefined" ? document.documentElement.dataset.theme : undefined;
  return chosen === "dark" || (chosen !== "light" && !!query?.matches);
}

/** The page's colour scheme now, as the stylesheet draws it: the header's choice, or the system's. */
export function useScheme(): "light" | "dark" {
  const query = typeof window !== "undefined" && window.matchMedia ? window.matchMedia(DARK) : null;
  const [dark, setDark] = useState(() => darkNow(query));
  useEffect(() => {
    const on = () => setDark(darkNow(query));
    query?.addEventListener("change", on);
    window.addEventListener(THEME_EVENT, on);
    return () => { query?.removeEventListener("change", on); window.removeEventListener(THEME_EVENT, on); };
  }, [query]);
  return dark ? "dark" : "light";
}

const token = (name: string, fallback: string) =>
  getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;

/** One axis in the theme's colours: its labels secondary text, its grid and ticks hairlines. */
export function themedAxis(axis: uPlot.Axis = {}): uPlot.Axis {
  const text = token("--muted", "#666d74"), line = token("--line", "#dee2e6");
  return {
    stroke: text,
    grid: { stroke: line, width: 1 },
    ticks: { stroke: line, width: 1 },
    border: { show: false },
    ...axis,
  };
}

/** A chart's two axes (time, then value) in the theme, each over what the caller sets. */
export const themedAxes = (x: uPlot.Axis = {}, y: uPlot.Axis = {}): uPlot.Axis[] => [themedAxis(x), themedAxis(y)];

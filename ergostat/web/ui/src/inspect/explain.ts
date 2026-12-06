/* Explain on or off: an INSPECTION TOOL for the page solver, like the browser's devtools (lib/layout/trace.ts). Not page
   content, not a panel kind, never on a dashboard. Switched by the page's environment variable `ergostat.explain`
   (lib/env.ts): "on" (margin notes over each panel), "drawer" (and the page-level explanation open), unset: off. It
   applies to every page the solver lays out. Alt+Shift+E toggles it (writes the same key). `?explain` in an address
   is only a one-time setter: it writes the key (`?explain=drawer`, `?explain=0` to unset) and is then ignored. */

import { useSyncExternalStore } from "react";
import { env, setEnv } from "../lib/env";

export type ExplainMode = "on" | "drawer" | null;
const subs = new Set<() => void>();

const read = (): ExplainMode => { const v = env("explain"); return v === "on" || v === "drawer" ? v : null; };

let once = false;
function fromAddress(): void {
  if (once || typeof location === "undefined") return;
  once = true;
  try {
    const u = new URLSearchParams(location.search).get("explain");
    if (u == null) return;
    setEnv("explain", u === "0" || u === "off" || u === "false" ? null : u === "drawer" ? "drawer" : "on");
  } catch { /* no address */ }
}

export function explainMode(): ExplainMode { fromAddress(); return read(); }
export const explainOn = (): boolean => explainMode() !== null;

export function setExplain(v: ExplainMode): void {
  setEnv("explain", v);
  subs.forEach((f) => f());
}

let keyed = false;
function listen(): void {
  if (keyed || typeof window === "undefined") return;
  keyed = true;
  window.addEventListener("keydown", (e) => {
    if (!(e.altKey && e.shiftKey && e.code === "KeyE")) return;
    const t = e.target as HTMLElement | null;
    if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
    e.preventDefault();
    setExplain(explainOn() ? null : "on");
  });
  // (set in another tab, or in the console followed by a storage event: followed here too)
  window.addEventListener("storage", () => subs.forEach((f) => f()));
}

/** Whether explain is on (and the shortcut listened for). */
export function useExplain(): boolean {
  listen();
  return useSyncExternalStore((f) => { subs.add(f); return () => { subs.delete(f); }; }, explainOn, () => false);
}

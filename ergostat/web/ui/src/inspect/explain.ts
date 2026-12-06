/* Explain on or off: an INSPECTION TOOL for the page solver, like the browser's devtools (lib/layout/trace.ts). Not page
   content, not a panel kind, never on a dashboard. Switched by the page's environment variable `ergostat.explain`
   (lib/env.ts): "on" (the overlay over the whole page), "drawer" (and the detailed tables open), "notes" (only thin
   margin notes over each panel), "elements" (each panel's visual elements boxed, as the eye models read them:
   inspect/ElementsOverlay.tsx), unset: off. It
   applies to every page the solver lays out. Alt+Shift+E toggles it (writes the same key). `?explain` in an address
   is only a one-time setter: it writes the key (`?explain=drawer`, `?explain=0` to unset) and is then ignored. */

import { useSyncExternalStore } from "react";
import { env, setEnv } from "../lib/env";

export type ExplainMode = "on" | "drawer" | "notes" | "elements" | null;
const subs = new Set<() => void>();

const read = (): ExplainMode => { const v = env("explain"); return v === "on" || v === "drawer" || v === "notes" || v === "elements" ? v : null; };

let once = false;
function fromAddress(): void {
  if (once || typeof location === "undefined") return;
  once = true;
  try {
    const u = new URLSearchParams(location.search).get("explain");
    if (u == null) return;
    setEnv("explain", u === "0" || u === "off" || u === "false" ? null : u === "drawer" || u === "notes" || u === "elements" ? u : "on");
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

/** Which explain view is on (null: off), followed as it changes. */
export function useExplainMode(): ExplainMode {
  listen();
  return useSyncExternalStore((f) => { subs.add(f); return () => { subs.delete(f); }; }, explainMode, () => null);
}

/** Whether explain is on (and the shortcut listened for). */
export function useExplain(): boolean {
  listen();
  return useSyncExternalStore((f) => { subs.add(f); return () => { subs.delete(f); }; }, explainOn, () => false);
}

// ---------------------------------------------------------------------------------------------------------------
// never silent: what explain is explaining on this page, or why it cannot (the owner, 2026-12-06: /diagrams with
// explain on showed nothing at all). Each explainer says what it explains (`explaining`); the status line
// (ExplainStatus, in the Shell) shows it, and says why there is nothing when no one does.

export interface Said { path: string; text: string }
let said: Said[] = [];
const saidSubs = new Set<() => void>();

/** An explainer on this page says what it explains (logged once to the console, shown in the status line). */
export function explaining(text: string): void {
  const path = typeof location !== "undefined" ? location.pathname : "";
  if (said.some((s) => s.path === path && s.text === text)) return;
  said = [...said.filter((s) => s.path === path), { path, text }];
  try { console.info(`ergostat explain: ${text}`); } catch { /* no console */ }
  saidSubs.forEach((f) => f());
}

export function useSaid(): Said[] {
  return useSyncExternalStore((f) => { saidSubs.add(f); return () => { saidSubs.delete(f); }; }, () => said, () => said);
}

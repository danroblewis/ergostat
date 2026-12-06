/* Explain on or off: an INSPECTION TOOL for the page solver, like the browser's devtools (lib/layout/trace.ts). Not page
   content, not a panel kind, never on a dashboard, never saved: on with `?explain` in the address (`?explain=0` off),
   or toggled with Alt+Shift+E (kept for this tab only, in sessionStorage). */

import { useSyncExternalStore } from "react";

const KEY = "ergostat.explain";
const subs = new Set<() => void>();
let on: boolean | null = null;

function initial(): boolean {
  try {
    const u = new URLSearchParams(location.search).get("explain");
    if (u != null) {
      // (kept for the tab: a page that rewrites its own address (the Query page's query text) keeps explain on)
      const v = u !== "0" && u !== "off" && u !== "false";
      try { sessionStorage.setItem(KEY, v ? "1" : "0"); } catch { /* a convenience only */ }
      return v;
    }
    return sessionStorage.getItem(KEY) === "1";
  } catch { return false; }
}

export function explainOn(): boolean { if (on === null) on = initial(); return on; }

export function setExplain(v: boolean): void {
  on = v;
  try { sessionStorage.setItem(KEY, v ? "1" : "0"); } catch { /* a convenience only */ }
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
    setExplain(!explainOn());
  });
}

/** Whether explain is on (and the shortcut listened for). */
export function useExplain(): boolean {
  listen();
  return useSyncExternalStore((f) => { subs.add(f); return () => { subs.delete(f); }; }, explainOn, () => false);
}

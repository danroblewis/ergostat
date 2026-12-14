/* What the browser keeps while work is under way (localStorage: across reloads, tabs and a browser closed and opened
   again, until it is saved or cancelled), so that a reload, a remount, another tab or an address that lost its history
   state does not lose it: the materialization workbench's draft, and that a materialization at an address is a new one not yet
   saved. Every access may throw (storage off, full, a private window): then nothing is kept, and nothing breaks. */

export function keptGet<T>(key: string): T | null {
  try { const s = localStorage.getItem(key); return s == null ? null : (JSON.parse(s) as T); } catch { return null; }
}

export function keptSet(key: string, v: unknown): void {
  try { localStorage.setItem(key, JSON.stringify(v)); } catch { /* not kept */ }
}

export function keptDrop(...keys: string[]): void {
  for (const k of keys) { try { localStorage.removeItem(k); } catch { /* nothing kept */ } }
}

/** Where a materialization's draft is kept: its YAML text (and as it was when editing began), and the workbench's steps. */
export const draftKey = (system: string, materialization: string) => `ergostat:workbench:${system}:${materialization}`;
export const stepsKey = (system: string, materialization: string) => `ergostat:workbench-steps:${system}:${materialization}`;
/** A new materialization (the nav bar's +) at an address, until it is saved or cancelled. */
export const newMaterializationKey = (pathname: string) => `ergostat:new-materialization:${pathname}`;

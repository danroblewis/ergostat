import { createContext, useCallback, useContext, useMemo, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";

/* The window the page looks over (since=, "1h" unless the address says otherwise) and the moment it shows (at=,
   live when absent). Both live in the address, so a link pasted opens the same view. A window brushed on a chart
   (B4: a drag across time) is its own length in seconds (window=5400s) ending at its moment. */
export const WINDOWS = { "10m": 600, "1h": 3600, "6h": 21600, "1d": 86400, "7d": 604800 } as const;
export type WindowKey = keyof typeof WINDOWS;
export const WINDOW_WORDS: Record<string, string> = {
  "10m": "Last 10 minutes", "1h": "Last hour", "6h": "Last 6 hours", "1d": "Last day", "7d": "Last 7 days",
};
export const isWindow = (k: string | null): k is WindowKey => k != null && Object.hasOwn(WINDOWS, k);
const BRUSHED = /^([1-9][0-9]{0,7})s$/;              // a brushed window: whole seconds, at most a few years
const MOST = 400 * 86400;                            // (query/parse.py MOST_WINDOW)

interface Time {
  /** the window's words as the address and the server take them: a key of WINDOWS, or a brushed one, "5400s" */
  since: string;
  seconds: number;
  /** The moment shown (epoch seconds), or null for live. */
  at: number | null;
  setSince: (k: WindowKey) => void;
  setAt: (t: number | null) => void;
  /** a window brushed across time (B4): from `from` to `until`, in epoch seconds */
  setRange: (from: number, until: number) => void;
}

const TimeContext = createContext<Time | null>(null);

export function TimeProvider({ children }: { children: ReactNode }) {
  const [q, setQ] = useSearchParams();
  const w = q.get("window");
  const brushed = w ? BRUSHED.exec(w) : null;
  const since: string = isWindow(w) ? w : brushed && +brushed[1] <= MOST ? w! : "1h";
  const atRaw = q.get("at");
  const at = atRaw && Number.isFinite(+atRaw) ? +atRaw : null;

  const setSince = useCallback(
    (k: WindowKey) => setQ((p) => { const n = new URLSearchParams(p); if (k === "1h") n.delete("window"); else n.set("window", k); return n; }, { replace: true }),
    [setQ],
  );
  const setAt = useCallback(
    (t: number | null) => setQ((p) => { const n = new URLSearchParams(p); if (t == null) n.delete("at"); else n.set("at", String(Math.round(t))); return n; }, { replace: true }),
    [setQ],
  );
  const setRange = useCallback((from: number, until: number) => setQ((p) => {
    const n = new URLSearchParams(p);
    const s = Math.max(60, Math.min(MOST, Math.round(until - from)));
    n.set("window", `${s}s`);
    if (until >= Date.now() / 1000 - 1) n.delete("at"); else n.set("at", String(Math.round(until)));
    return n;
  }), [setQ]);
  const seconds = isWindow(since) ? WINDOWS[since] : +since.slice(0, -1);
  const value = useMemo(() => ({ since, seconds, at, setSince, setAt, setRange }), [since, seconds, at, setSince, setAt, setRange]);
  return <TimeContext.Provider value={value}>{children}</TimeContext.Provider>;
}

export function useTime(): Time {
  const t = useContext(TimeContext);
  if (!t) throw new Error("useTime outside TimeProvider");
  return t;
}

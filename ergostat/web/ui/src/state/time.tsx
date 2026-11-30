import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { apiGet } from "../lib/api";

/* The window the page looks over (since=, "1h" unless the address says otherwise) and the moment it shows (at=,
   live when absent). Both live in the address, so a link pasted opens the same view. A window brushed on a chart
   (B4: a drag across time) is its own length in seconds (window=5400s) ending at its moment. A record younger than
   the default hour is looked over whole: the window is since it began (to the next minute, asked again every few
   minutes while it is young), so a chart fills its width rather than its last quarter. */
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
  /** the window is the whole record, since it began (no window asked, and the record younger than the default):
   *  then `since` is "start", anchored to the record's first moment by the server, never measured back from now */
  whole: boolean;
  /** the record's first moment (epoch seconds), when the window is the whole record */
  first: number | null;
  /** the window as a query's payload says it: its seconds, or "start" (the whole record, anchored to its first moment) */
  span: number | "start";
  /** the whole record: how long it has been recorded (seconds), which its events' own times may span more than */
  recorded: number | null;
  setSince: (k: WindowKey) => void;
  setAt: (t: number | null) => void;
  /** a window brushed across time (B4): from `from` to `until`, in epoch seconds */
  setRange: (from: number, until: number) => void;
}

const TimeContext = createContext<Time | null>(null);
const DEFAULT = WINDOWS["1h"];
const AGAIN = 5 * 60 * 1000;                         // a young record's age asked again this often (ms)

const WAIT_MS = 2000;                                // the page drawn after this long even with no answer (ms)

/** The record's age (seconds) when last asked: asked only while no window is asked for and the record is young (the
 *  window changes only when it is asked again, not on every drawing); and whether the first answer has come (until
 *  then the page is not drawn, so it is not drawn over an hour and again over the record). */
function useAge(asked: boolean): { age: number | null; first: number | null; known: boolean } {
  const [age, setAge] = useState<number | null>(null);
  const [first, setFirst] = useState<number | null>(null);
  const [old, setOld] = useState(false);
  const [known, setKnown] = useState(false);
  useEffect(() => {
    if (asked || old) return;
    let stop = false;
    const ask = () => apiGet<{ first?: number | null; start?: number | null }>("status").then((s) => {
      if (stop) return;
      const a = s?.first != null ? Date.now() / 1000 - s.first : null;
      setAge(a);
      setFirst(s?.start ?? s?.first ?? null);      // the earliest event by its own time: where Since start begins
      if (a != null && a >= DEFAULT) setOld(true);
    }).catch(() => {}).finally(() => { if (!stop) setKnown(true); });
    ask();
    const t = setInterval(ask, AGAIN);
    const late = setTimeout(() => setKnown(true), WAIT_MS);
    return () => { stop = true; clearInterval(t); clearTimeout(late); };
  }, [asked, old]);
  return { age: old ? null : age, first: old ? null : first, known: known || old };
}

export function TimeProvider({ children }: { children: ReactNode }) {
  const [q, setQ] = useSearchParams();
  const w = q.get("window");
  const brushed = w ? BRUSHED.exec(w) : null;
  const asked = isWindow(w) || !!(brushed && +brushed[1] <= MOST);
  const { age, first, known } = useAge(asked);
  const whole = !asked && age != null && age < DEFAULT;
  // the whole record: "start", from its first moment wherever now is (a window measured back from now slid with the
  // clock, so a stopped instance's numbers changed from one reload to the next); its length for the words only
  const since: string = asked ? w! : whole ? "start" : "1h";
  // its length from its earliest event's own time (where the server starts it), not from when it was recorded: a
  // backfill's events reach back hours before the first was taken in, and the window says the span its charts draw
  const spanned = whole ? Math.max(age!, first != null ? Date.now() / 1000 - first : 0) : 0;
  const wholeSeconds = whole ? Math.max(60, Math.ceil((spanned + 1) / 60) * 60) : 0;
  const atRaw = q.get("at");
  const at = atRaw && Number.isFinite(+atRaw) ? +atRaw : null;

  const setSince = useCallback(
    (k: WindowKey) => setQ((p) => { const n = new URLSearchParams(p); if (k === "1h" && !whole) n.delete("window"); else n.set("window", k); return n; }, { replace: true }),
    [setQ, whole],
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
  const seconds = whole ? wholeSeconds : isWindow(since) ? WINDOWS[since] : +since.slice(0, -1);
  const span: number | "start" = whole ? "start" : seconds;
  const recorded = whole ? age : null;
  const value = useMemo(() => ({ since, seconds, at, whole, first: whole ? first : null, span, recorded, setSince, setAt, setRange }),
    [since, seconds, at, whole, first, span, recorded, setSince, setAt, setRange]);
  return <TimeContext.Provider value={value}>{asked || known ? children : null}</TimeContext.Provider>;
}

export function useTime(): Time {
  const t = useContext(TimeContext);
  if (!t) throw new Error("useTime outside TimeProvider");
  return t;
}

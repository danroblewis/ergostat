import { useEffect, useRef } from "react";
import { useLocation, useNavigationType } from "react-router-dom";
import { useStatus } from "../state/status";
import { apiSend, isPublic } from "./api";

/* The owner's use of the page, recorded so the page designer's sensors of understanding can say whether its pages
   answer at a glance (ergostat/understanding.py; docs/research/user-understanding-metrics.md). Only when the model
   turns it on (modelling's record-use: true: /api/status says records_use); never on a public, read-only page. What is
   sent is what the page already knows: the address, and a query's text and how it answered. Nothing here waits for it
   or says it failed: a record missed is not the owner's problem. */

let on = false;

/** Sends one use to the server (use/viewed, use/ran) while recording is on. */
export function recordUse(path: "use/viewed" | "use/ran", body: Record<string, unknown>) {
  if (!on || isPublic()) return;
  apiSend(path, body).catch(() => undefined);
}

/** A query run (the Query page's Run, a `!!make` line) and how it answered. */
export function recordRan(source: string, text: string, result?: { error?: unknown; rows?: unknown; total?: unknown; series?: unknown; shape?: unknown }) {
  if (!text.trim()) return;
  const rows = result && Array.isArray(result.rows) ? Number(result.total ?? result.rows.length)
    : result && Array.isArray(result.series) ? result.series.length : undefined;
  recordUse("use/ran", {
    source, text, address: location.pathname,
    ...(result?.error ? { error: String(result.error).slice(0, 300) } : rows != null ? { rows } : {}),
    ...(typeof result?.shape === "string" ? { shape: result.shape } : {}),
  });
}

/** Each page shown (its path changed; a redirect within 400 ms is the page it led to): how it was reached (typed, the
 *  nav bar, a link, Back) and the page before it. Called once, by the shell. */
export function useRecordViews() {
  const { status } = useStatus();
  on = !!status?.records_use;
  const { pathname } = useLocation();
  const nav = useNavigationType();
  const last = useRef<string | null>(null);
  const how = useRef("link");
  useEffect(() => {
    const click = (e: MouseEvent) => {
      const a = (e.target as Element | null)?.closest?.("a");
      if (a) how.current = a.closest("header.bar") ? "nav" : "link";
    };
    document.addEventListener("click", click, true);
    return () => document.removeEventListener("click", click, true);
  }, []);
  useEffect(() => {
    if (!on || pathname === last.current) return;
    const t = setTimeout(() => {
      const from = last.current;
      const h = from === null ? "typed" : nav === "POP" ? "back" : how.current;
      last.current = pathname;
      how.current = "link";
      recordUse("use/viewed", { address: pathname, ...(from ? { from } : {}), how: h });
    }, 400);
    return () => clearTimeout(t);
  }, [pathname, nav, status?.records_use]); // eslint-disable-line react-hooks/exhaustive-deps
}

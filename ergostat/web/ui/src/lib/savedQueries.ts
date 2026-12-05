import { useEffect, useRef } from "react";
import { useApi } from "../hooks/useApi";
import { apiSend, isPublic } from "./api";

/* Queries the owner looked at, named and kept (ergostat/savedqueries.py; the owner, 2026-12-05: "named + saved queries
   are dashboards, on the navbar, the best 4 or 5"). Each is an object, ergostat.query/SIGNATURE, folded from its
   events; its page (/ergostat.query/SIGNATURE) is a dashboard of its answer's panels. The Query page records a look
   when an answer has been on screen DWELL seconds, and the rest of the time as the owner leaves it. */

export type SavedPanel = { source: string; text: string; kind?: string; title?: string };

export type SavedQuery = {
  id: string; state: string; name: string; named: boolean; named_by: string | null;
  source: string; text: string; kind: string | null; draw: Record<string, unknown> | null;
  panels: SavedPanel[] | null; why: string | null; by: string | null;
  looked: number; dwell: number; last_looked: number | null; pinned: boolean; use: number;
};

export type SavedQueries = { bar: SavedQuery[]; all: SavedQuery[]; proposals: SavedQuery[]; dwell: number; most: number; off?: boolean };

const CHANGED = "ergostat:queries-changed";

/** The nav bar's queries, every one looked at, and the proposals waiting (asked again every 20 s, and at once after a
 *  change made on this page). */
export function useSavedQueries() {
  const got = useApi<SavedQueries>("queries", {}, { every: 20000, window: false });
  const { refresh } = got;
  useEffect(() => {
    window.addEventListener(CHANGED, refresh);
    return () => window.removeEventListener(CHANGED, refresh);
  }, [refresh]);
  return got;
}

/** Sends one change to a query (looked, name, pin, remove, save, dismiss) or a remark; never on a read-only page. */
export function querySend(what: "looked" | "name" | "pin" | "remove" | "save" | "dismiss" | "remark", body: Record<string, unknown>) {
  if (isPublic()) return Promise.resolve(null);
  return apiSend(what === "remark" ? "remark" : `queries/${what}`, body)
    .then((r) => { window.dispatchEvent(new Event(CHANGED)); return r; });
}

const DWELL_MS = 20000;

/** Records the time a query's answer is on screen: a look once it has been DWELL seconds (the page visible), then the
 *  rest of the time as the owner leaves it (another query, another page, the tab hidden). Nothing for an empty query
 *  or a failed answer. */
export function useDwell(asked: { source: string; text: string; kind: string; draw: Record<string, unknown>; system: string } | null) {
  const key = asked && asked.text.trim() ? `${asked.source}\u0000${asked.text}` : "";
  const now = useRef(asked);
  now.current = asked;
  useEffect(() => {
    if (!key || isPublic()) return;
    let shown = 0;                       // ms on screen, counted while the page is visible
    let since = document.visibilityState === "visible" ? Date.now() : 0;
    let counted = false;
    const body = () => {
      const a = now.current!;
      return { source: a.source, text: a.text, kind: a.kind, ...(Object.keys(a.draw || {}).length ? { draw: a.draw } : {}),
        ...(a.system ? { system: a.system } : {}) };
    };
    const tally = () => { if (since) { shown += Date.now() - since; since = 0; } };
    const timer = window.setInterval(() => {
      if (counted || !since) return;
      if (shown + Date.now() - since >= DWELL_MS) {
        tally();
        since = Date.now();
        counted = true;
        querySend("looked", { ...body(), dwell: shown / 1000, first: true }).catch(() => undefined);
        shown = 0;
      }
    }, 1000);
    const vis = () => { if (document.visibilityState === "visible") { if (!since) since = Date.now(); } else tally(); };
    document.addEventListener("visibilitychange", vis);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", vis);
      tally();
      if (counted && shown >= 1000) querySend("looked", { ...body(), dwell: shown / 1000 }).catch(() => undefined);
    };
  }, [key]);
}

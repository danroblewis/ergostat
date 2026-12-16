import { useEffect, useMemo, useRef, useState } from "react";
import { useApi } from "../../hooks/useApi";
import { retryAfter } from "../../hooks/usePoll";
import { encodeQuery, plan, split, type Answer, type Panel, type Result } from "../../lib/query";
import { useTime } from "../../state/time";

/* Panels' queries asked over the page's window: many panels on one page share one request (usePanelResults), each
   panel's answers split back by its queries' ids (lib/query.ts plan and split). */

/** Every panel's queries in one request over the header's window, asked again every ``every`` ms (none: once) and
 *  whenever ``refreshKey`` changes (a page's "Refresh now"). A query the server had no time left to read (its result
 *  ``error_kind: busy``) is never shown as failing: its panel keeps its last answer, or stays loading, and the request
 *  is asked again on its own (2 s, then longer, at most 30 s), so a slow page fills in without being loaded again. */
export function usePanelResults(panels: Panel[], { every = 30000, points = 120, refreshKey, live }: { every?: number | null; points?: number; refreshKey?: unknown; live?: boolean } = {}) {
  const { span, at: moment } = useTime();
  const at = live ? null : moment;                          // (live: asked as of now whatever the moment: B4's $at strip)
  const { queries, wanted } = useMemo(() => plan(panels), [panels]);
  const q = queries.length ? encodeQuery({ since: span, until: at, points, queries }) : null;
  const answer = useApi<Answer>(q ? "query" : null, { q }, { window: false, every: every || null });
  const kept = useRef(new Map<string, Result>());          // each query's last answer that was read, by its sent id
  const busy = !!answer.data?.results?.some((r) => r.error_kind === "busy");
  const { shown, unread } = useMemo(() => {
    const unread = new Set<string>();                       // sent ids not read yet, with no answer before
    if (!answer.data) return { shown: undefined, unread };
    const results = (answer.data.results || []).flatMap((r) => {
      if (r.error_kind !== "busy") {
        kept.current.set(r.id, r);
        return [r];
      }
      const was = kept.current.get(r.id);
      if (!was) unread.add(r.id);
      return was ? [was] : [];
    });
    return { shown: { ...answer.data, results } as Answer, unread };
  }, [answer.data]);
  useEffect(() => { kept.current = new Map(); }, [q]);
  const [tries, setTries] = useState(0);
  useEffect(() => {
    if (!busy) {
      setTries(0);
      return;
    }
    const t = setTimeout(() => { setTries((n) => n + 1); answer.refresh(); }, retryAfter(tries + 1));
    return () => clearTimeout(t);
  }, [busy, answer.data]); // eslint-disable-line react-hooks/exhaustive-deps
  const byPanel = useMemo(() => {
    const got = split(panels, shown, wanted);
    // a panel one of whose queries is still to be read: loading (no results), never "busy" said as a failure
    const waiting = new Set(wanted.filter((w) => unread.has(w.as)).map((w) => w.panel));
    return new Map([...got].map(([id, rs]) => [id, waiting.has(id) ? [] : rs]));
  }, [panels, shown, unread, wanted]);
  const asked = useRef(refreshKey);
  useEffect(() => {
    if (asked.current === refreshKey) return;
    asked.current = refreshKey;
    answer.refresh();
  }, [refreshKey]); // eslint-disable-line react-hooks/exhaustive-deps
  return { byPanel, error: answer.error, loading: answer.loading || unread.size > 0, refresh: answer.refresh };
}

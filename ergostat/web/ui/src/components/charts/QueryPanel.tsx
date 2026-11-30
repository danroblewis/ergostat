import { useEffect, useMemo, useRef } from "react";
import { useApi } from "../../hooks/useApi";
import { encodeQuery, plan, split, type Answer, type Panel } from "../../lib/query";
import { useTime } from "../../state/time";

/* Panels' queries asked over the page's window: many panels on one page share one request (usePanelResults), each
   panel's answers split back by its queries' ids (lib/query.ts plan and split). */

/** Every panel's queries in one request over the header's window, asked again every ``every`` ms (none: once) and
 *  whenever ``refreshKey`` changes (a page's "Refresh now"). */
export function usePanelResults(panels: Panel[], { every = 30000, points = 120, refreshKey }: { every?: number | null; points?: number; refreshKey?: unknown } = {}) {
  const { span, at } = useTime();
  const { queries, wanted } = useMemo(() => plan(panels), [panels]);
  const q = queries.length ? encodeQuery({ since: span, until: at, points, queries }) : null;
  const answer = useApi<Answer>(q ? "query" : null, { q }, { window: false, every: every || null });
  const byPanel = useMemo(() => split(panels, answer.data, wanted), [panels, answer.data, wanted]);
  const asked = useRef(refreshKey);
  useEffect(() => {
    if (asked.current === refreshKey) return;
    asked.current = refreshKey;
    answer.refresh();
  }, [refreshKey]); // eslint-disable-line react-hooks/exhaustive-deps
  return { byPanel, error: answer.error, loading: answer.loading, refresh: answer.refresh };
}


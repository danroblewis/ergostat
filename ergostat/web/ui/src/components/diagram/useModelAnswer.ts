import { useMemo } from "react";
import type { Panel, Query, Result } from "../../lib/query";
import { usePanelResults } from "../charts/QueryPanel";

/* A model query asked as every panel asks (/api/query, components/charts/QueryPanel): its answer, or why it has none,
   and the answers of the queries asked beside it (``extra``, each by its id: a subscript's elements, C9's
   dynamicsDraw.ts). What the diagram panels draw from (DiagramPanel.tsx, AddressDiagram.tsx). */

export const DIAGRAM_EVERY = 5000;

export function useModelAnswer(id: string, text: string, params: Record<string, unknown>, vars: Record<string, string[]> = {},
  every: number | null = DIAGRAM_EVERY, refreshKey?: unknown, extra: Query[] = []) {
  const panels = useMemo<Panel[]>(() => (text ? [{ id, title: "", form: "diagram",
    queries: [{ id: "diagram", source: "model", text, params, ...(Object.keys(vars).length ? { vars } : {}) }, ...extra] }] : []),
  [id, text, JSON.stringify(params), JSON.stringify(vars), JSON.stringify(extra)]); // eslint-disable-line react-hooks/exhaustive-deps
  const { byPanel, error } = usePanelResults(panels, { every, refreshKey });
  const rs = byPanel.get(id);
  const r = rs?.find((x) => String(x.id) === "diagram") ?? rs?.[0];
  const beside = useMemo(() => new Map<string, Result>((rs || []).filter((x) => x !== r).map((x) => [String(x.id), x])), [rs, r]);
  return { data: r && !r.error ? r : undefined, beside,
    error: r?.error || (error ? `The server is not answering (${error.message}).` : null) };
}

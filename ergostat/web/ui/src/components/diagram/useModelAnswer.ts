import { useMemo } from "react";
import type { Panel } from "../../lib/query";
import { usePanelResults } from "../charts/QueryPanel";

/* A model query asked as every panel asks (/api/query, components/charts/QueryPanel): its answer, or why it has none.
   What the diagram panels draw from (DiagramPanel.tsx, AddressDiagram.tsx). */

export const DIAGRAM_EVERY = 5000;

export function useModelAnswer(id: string, text: string, params: Record<string, unknown>, vars: Record<string, string[]> = {},
  every: number | null = DIAGRAM_EVERY, refreshKey?: unknown,
  /** asked as a section of a bare slice (the Query page, story 11): under its exploring bounds, systems folded past 120 parts */
  bare?: string, engine?: string) {
  const panels = useMemo<Panel[]>(() => (text ? [{ id, title: "", form: "diagram",
    queries: [{ id: "diagram", source: "model", text, params, ...(Object.keys(vars).length ? { vars } : {}),
      ...(bare ? { bare } : {}), ...(engine ? { engine } : {}) }] }] : []),
  [id, text, JSON.stringify(params), JSON.stringify(vars), bare, engine]); // eslint-disable-line react-hooks/exhaustive-deps
  const { byPanel, error } = usePanelResults(panels, { every, refreshKey });
  const r = byPanel.get(id)?.[0];
  return { data: r && !r.error ? r : undefined,
    error: r?.error || (error ? `The server is not answering (${error.message}).` : null) };
}

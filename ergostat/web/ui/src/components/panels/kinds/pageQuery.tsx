import { useEffect, useRef, useState, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { scopeHref } from "../../../lib/hrefs";
import { baseQuery, followed } from "../../../lib/pageQuery";
import { useAddress } from "../../../state/dashboards";
import { useScope, wordsOf } from "../../../state/variables";
import { QueryEditor } from "../../query";
import type { PanelBodyProps, PanelKind } from "../types";

/* The page's query (the owner, 2026-12-05: "just putting the query editor text box at the top, it can be very small
   and short with minimal padding and margins, it should always be shown, and it should auto-resize when the content
   of the text box is multi-line, it should also have syntax highlighting and autocomplete suggestions"): what the page
   is about, as a model query (lib/pageQuery.ts: its `$slice` written out), in the query editor the Query page uses
   (components/query: the model query's highlighting, completion from GET /api/query/complete), one line high and
   growing with its lines. Enter says it; Shift-Enter starts a new line. Said unchanged, nothing happens; another value
   of the page's own scope (another item, goal, agent, materialization or system) goes to that page; anything else opens the
   Query page with it (until the page itself follows its query: the layout solver). Back returns. No heading, no frame:
   a box across the top of the page, every default dashboard's first panel. A prototype ahead of the owner's approval
   (a kind of panel that draws no data shape: the Design Bible, *Not a component: the page's query*). */

function PageQuery({ tools }: PanelBodyProps & { tools?: ReactNode }) {
  const { pathname, key } = useLocation();
  const navigate = useNavigate();
  const { at, scope, table } = useAddress();
  const { bound } = useScope();
  const base = baseQuery(table, at, pathname);
  const [text, setText] = useState(base || "");
  useEffect(() => { setText(base || ""); }, [base, key]);  // (another page, or this one again by Back: its own query)
  const box = useRef<HTMLElement>(null);
  useEffect(() => {          // its height on the page, so Edit, laid beside the page's head, stays in the head's row
    const el = box.current;
    const page = el?.closest<HTMLElement>(".page");
    if (!el || !page || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => page.style.setProperty("--page-query-h", `${el.getBoundingClientRect().height}px`));
    ro.observe(el);
    return () => { ro.disconnect(); page.style.removeProperty("--page-query-h"); };
  }, [base]);
  if (!base) return null;
  const say = (t: string) => {
    const said = t.trim();
    if (!said || said.replace(/\s+/g, " ") === base) return;
    const to = followed(table, at, base, said);
    setText(base);                                          // (the page keeps its own query: Back finds it so)
    navigate(to ?? scopeHref(scope, "query", new URLSearchParams({ source: "model", q: said }).toString()));
  };
  const words = wordsOf(bound);
  return (
    <section ref={box} className="page-query" aria-label="The page's query" data-testid="page-query">
      <QueryEditor source="model" value={text} onChange={setText} onSubmit={say} label="The page's query"
        variables={[...new Set(["system", "item", "agent", "goal", "materialization", "session", ...Object.keys(bound)])]}
        values={{ ...words, system: scope }} />
      {tools && <span className="page-query-tools">{tools}</span>}
    </section>
  );
}

export const PAGE_QUERY: Record<string, PanelKind> = {
  "page-query": { label: "The page's query (what the page is about, as a model query)", Frame: PageQuery },
};

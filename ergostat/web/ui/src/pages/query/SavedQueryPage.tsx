import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { AppLink, Button, ErrorNote, Loading, Muted, Page } from "../../components";
import { type PanelDef } from "../../components/panels";
import { SolvedDashboard } from "../../components/panels/DashboardView";
import { useComponentAnswers } from "../../components/panels/kinds/general";
import { filled, kindOfQuery } from "../../components/panels/normalize";
import { useApi } from "../../hooks/useApi";
import { ago, dur } from "../../lib/format";
import { scopeHref } from "../../lib/hrefs";
import { querySend, type SavedPanel, type SavedQuery } from "../../lib/savedQueries";
import { panelOf } from ".";
import { isPlan, SliceView } from "./SliceView";

/* A saved query's page (/ergostat.query/SIGNATURE: the object's own page; ergostat/savedqueries.py): a dashboard of its
   answer's panels (one, its kind and options as it was looked at; a proposed layout's several; a bare slice's sections
   as the Query page lays them out), laid out by the page solver as every page is (their sizes its preferences), under a line saying what it is: its name and who named it, how often and how long
   it was looked at, and what the owner may do with it: rename, pin to the nav bar or unpin, remove, open in Query.
   (The owner, 2026-12-05: "we treat named + saved queries as dashboards, put them on the navbar".) */

const FIRST: Record<string, string> = { model: "table", sql: "table", promql: "time-chart", events: "log" };

/** The panel a query is drawn by: its kind as looked at, else its `as`'s, else its source's first. */
function panelFor(p: SavedPanel & { draw?: Record<string, unknown> | null }, i: number, size: string, system: string): PanelDef {
  const kind = p.kind || (p.source === "model" ? kindOfQuery({ model: p.text }) : undefined) || FIRST[p.source] || "table";
  return filled({ ...panelOf(p.source as "model", p.text, kind, p.draw || {}), id: `saved-${i}`, size, title: p.title || "",
    fit: true } as PanelDef, { system });   // (its whole answer: the page is this query's alone)
}

export default function SavedQueryPage({ id, system = "" }: { id: string; system?: string }) {
  const got = useApi<SavedQuery | null>(`queries/${encodeURIComponent(id.replace(/^ergostat\.query\//, ""))}`, {}, { window: false, every: 30000 });
  const q = got.data;
  if (got.error) return <Page title="A saved query"><ErrorNote error={got.error} /></Page>;
  if (!q) return got.loading ? <Loading /> : <Page title="A saved query"><p className="muted">No query is kept as {id}.</p></Page>;
  return <Saved key={q.id} q={q} system={system} refresh={got.refresh} />;
}

function Saved({ q, system, refresh }: { q: SavedQuery; system: string; refresh: () => void }) {
  const navigate = useNavigate();
  const [naming, setNaming] = useState<string | null>(null);
  const [said, setSaid] = useState("");
  const many = q.panels && q.panels.length > 1;
  const panels: PanelDef[] = many
    ? q.panels!.map((p, i) => panelFor(p, i, q.panels!.length === 2 ? "m" : i === 0 ? "full" : "m", system))
    : [panelFor({ source: q.source, text: q.text, kind: q.kind || undefined, draw: q.draw }, 0, "full", system)];
  // a model query with no `as`: perhaps a bare slice, drawn as the Query page draws it (its sections)
  const bare = !many && q.source === "model" && !kindOfQuery({ model: q.text });
  const asked = useComponentAnswers(filled({ panel: "table", query: bare ? [{ model: q.text, id: "q", bare: "plan" }] : [] } as PanelDef,
    { system }));
  const plan = bare ? asked.by.get("q") : undefined;
  const open = scopeHref(system, "query", new URLSearchParams({ source: q.source, q: q.text,
    ...(q.kind && q.kind !== FIRST[q.source] ? { kind: q.kind } : {}), ...(q.draw ? { draw: JSON.stringify(q.draw) } : {}) }).toString());
  const act = (p: Promise<unknown> | null, words: string) => (p || Promise.resolve()).then(() => { setSaid(words); refresh(); })
    .catch((e) => setSaid(String((e as Error).message || e)));
  const nameNow = naming?.trim();
  const who = !q.named ? "its own words (no one has named it)" : q.named_by && q.named_by !== "owner" && !q.named_by.includes("@")
    ? `named by ${q.named_by}` : "named by you";
  return (
    <Page className="saved-query-page" title={naming != null
      ? <form className="saved-query-naming" onSubmit={(e) => { e.preventDefault(); if (nameNow) act(querySend("name", { id: q.id, name: nameNow }), "Renamed"); setNaming(null); }}>
          <input autoFocus aria-label="The query's name" value={naming} maxLength={40} onChange={(e) => setNaming(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Escape") setNaming(null); }} />
          <Button className="primary" type="submit" disabled={!nameNow}>Rename</Button>
          <Button onClick={() => setNaming(null)}>Cancel</Button>
        </form>
      : q.name}
      actions={naming == null && <>
        <Button onClick={() => setNaming(q.name)} title="Give it a name of your own (40 characters at most)">Rename</Button>
        {q.state === "proposed"
          ? <>
              <Button className="primary" onClick={() => act(querySend("save", { id: q.id }), "Kept in the nav bar")}>Accept</Button>
              <Button onClick={() => act(querySend("dismiss", { id: q.id }), "Dismissed").then(() => navigate(-1))}>Dismiss</Button>
            </>
          : <Button onClick={() => act(querySend(q.pinned ? "pin" : "save", q.pinned ? { id: q.id, pinned: false } : { id: q.id }),
              q.pinned ? "No longer pinned: it stays in the nav bar while you use it" : "Pinned to the nav bar")}
              title={q.pinned ? "Let it go from the front of the nav bar: there while it is among the most used" : "Keep it in the nav bar, ahead of the most used"}>
              {q.pinned ? "Unpin" : "Pin to the nav bar"}</Button>}
        {q.state !== "proposed" && <Button onClick={() => act(querySend("remove", { id: q.id }), "Removed from the nav bar")}
          title="Off the nav bar, until you keep it again">Remove</Button>}
        <AppLink className="button" to={open}>Open in Query</AppLink>
      </>}>
      <p className="muted small saved-query-line" data-testid="saved-query-line">
        <span>{who}</span>
        {q.state === "proposed" ? <>{" · proposed"}{q.by ? ` by ${q.by}` : ""}{q.why ? `: ${q.why}` : ""}</>
          : <>{q.looked ? <>{" · looked at "}{q.looked === 1 ? "once" : `${q.looked} times`}</> : " · kept, not looked at for long yet"}{q.dwell ? `, ${dur(q.dwell)} in all` : ""}
            {q.last_looked ? `, last ${ago(q.last_looked)}` : ""}{q.pinned ? " · pinned" : q.state === "removed" ? " · removed from the nav bar" : ""}</>}
        {" · "}<Muted small><code>{q.source}</code> {q.text.length > 120 ? q.text.slice(0, 118) + "…" : q.text}</Muted>
        {said && <span role="status">{" · "}{said}</span>}
      </p>
      {bare && isPlan(plan)
        ? <SliceView plan={plan} text={q.text} bind={{ system }} onRun={(t) => navigate(scopeHref(system, "query", new URLSearchParams({ source: "model", q: t }).toString()))} />
        : bare && !plan ? <Loading />
        : <SolvedDashboard panels={panels} every={30000} />}
    </Page>
  );
}

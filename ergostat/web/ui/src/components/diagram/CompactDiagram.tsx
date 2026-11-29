import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { fmt, plural } from "../../lib/format";
import { goalRank } from "../../lib/goals";
import { diagramHref, projectionHref } from "../../lib/hrefs";
import { scopedBy } from "../../lib/scoped";
import { useDashboards } from "../../state/dashboards";
import { usePanelAnswer } from "../panels/shared";
import { StateGraph } from "../StateGraph";
import { AppLink, Loading, StatusWord } from "../ui";
import { graphOf, type ViewKey } from "./useLayout";

/* A diagram small enough for a dashboard's cell (a diagram panel with `compact: true`, a system's Overview's three):
   not the full drawing shrunk (its text unreadable at that size) but a summary of the view, drawn at the page's own
   text size, each part a way into the full diagram around it, "Open" the whole one:

   - Dynamics: the system's stocks as boxes, each with its value, and the flows from one to another as arrows (a flow
     in from outside or out to it a short stub; its names on hover); a subsystem one box, with how many stocks it
     holds. Auxiliaries, connectors, clouds and the flows' names left out. Past MOST_BOXES, the first and "and N more".
   - Blocks: a row a goal loop, those that need someone first: its word, the goal, what acts for it, the stock it keeps
     and where. Past MOST_LOOPS, "and N more".
   - Process: the busiest projection's graph of states (StateGraph), the rest named as "and N more". */

const MOST_BOXES = 12, MOST_LOOPS = 5;
/** The built-in projections a system's Overview shows elsewhere (the runs panel, the Inbox, Goals and Agents pages). */
const PAGED = new Set(["ergostat.run", "ergostat.inbox", "ergostat.goal", "ergostat.agent"]);

export function CompactDiagram({ view, system }: { view: ViewKey; system: string }) {
  return (
    <div className="diagram-compact" data-view={view}>
      {view === "process" ? <ProcessSummary system={system} /> : <GraphSummary view={view} system={system} />}
    </div>
  );
}
export default CompactDiagram;

function GraphSummary({ view, system }: { view: ViewKey; system: string }) {
  // its subsystems closed, each one box: what the system itself holds
  const got = usePanelAnswer<any>("graph", { view, system, open: "-" }, 15000);
  const g = graphOf(view, got.data);
  if (!g) return got.error ? <p className="note lvl-error">The server is not answering ({got.error.message}).</p> : <Loading />;
  return view === "blocks" ? <LoopsSummary g={g} system={system} /> : <StocksSummary g={g} system={system} />;
}

// ---- Dynamics: stocks and the flows between them

type Box = { id: string; label: string; kind: "stock" | "system"; value?: string; title: string; href: string; ins: string[]; outs: string[] };
type Arrow = { from: string; to: string; names: string[] };

/** The stocks (and closed subsystems) of a Dynamics graph, the flows between them collapsed to one arrow a pair, and
 *  the flows from and to outside each box's own. Ranked by the longest way in (back edges left out). */
export function stockSummary(g: any, system: string): { ranks: Box[][]; arrows: Arrow[]; more: number } {
  const nodes: any[] = g?.nodes || [], edges: any[] = (g?.edges || []).filter((e: any) => e.kind === "pipe");
  const byId = new Map<string, any>(nodes.map((n) => [n.id, n]));
  const boxy = (id: string) => ["stock", "system"].includes(byId.get(id)?.kind);
  const into = new Map<string, string[]>(), outOf = new Map<string, string[]>();
  for (const e of edges) {
    (into.get(e.target) || into.set(e.target, []).get(e.target)!).push(e.source);
    (outOf.get(e.source) || outOf.set(e.source, []).get(e.source)!).push(e.target);
  }
  const flowName = (id: string) => byId.get(id)?.label || id.split(":").slice(1).join(":");
  const boxes = new Map<string, Box>();
  for (const n of nodes.filter((n) => boxy(n.id))) {
    const name = String(n.id).split(":").slice(1).join(":");
    const stocks = n.kind === "system" ? (n.holds || []).filter((h: string) => h.startsWith("stock:")).length : 0;
    boxes.set(n.id, {
      id: n.id, label: n.label || name, kind: n.kind,
      value: n.kind === "system" ? plural(stocks, "stock") : n.value == null ? "?" : `${fmt(n.value)}${n.unit && n.unit !== "1" ? ` ${n.unit}` : ""}`,
      title: n.kind === "system" ? `${n.label}: ${n.size || ""}${n.description ? `. ${n.description}` : ""}` : `${n.label}${n.value == null ? ": no reading in the window" : `: ${fmt(n.value)}`}`,
      href: n.kind === "system" ? diagramHref({ system: name }) : diagramHref({ system, around: `stock/${name}` }),
      ins: [], outs: [],
    });
  }
  const pairs = new Map<string, Arrow>();
  for (const f of nodes.filter((n) => n.kind === "valve" || n.kind === "disturbance")) {
    const from = (into.get(f.id) || []).filter(boxy), to = (outOf.get(f.id) || []).filter(boxy);
    for (const a of from) {
      if (!to.length) boxes.get(a)!.outs.push(flowName(f.id));
      for (const b of to) {
        if (a === b) continue;
        const k = `${a}\u0000${b}`;
        (pairs.get(k) || pairs.set(k, { from: a, to: b, names: [] }).get(k)!).names.push(flowName(f.id));
      }
    }
    if (!from.length) for (const b of to) boxes.get(b)!.ins.push(flowName(f.id));
  }
  const arrows = [...pairs.values()];
  // the longest way into each, back edges (a depth-first walk) left out
  const ids = [...boxes.keys()];
  const next = new Map<string, string[]>(ids.map((i) => [i, []]));
  for (const a of arrows) next.get(a.from)!.push(a.to);
  const back = new Set<string>(), seen = new Set<string>(), on = new Set<string>();
  const walk = (s: string) => {
    seen.add(s); on.add(s);
    for (const t of next.get(s)!) { if (on.has(t)) back.add(`${s}\u0000${t}`); else if (!seen.has(t)) walk(t); }
    on.delete(s);
  };
  const heads = ids.filter((i) => !arrows.some((a) => a.to === i));
  for (const s of [...heads, ...ids]) if (!seen.has(s)) walk(s);
  const rank = new Map<string, number>(ids.map((i) => [i, 0]));
  for (let i = 0; i < ids.length; i++) {
    let changed = false;
    for (const a of arrows) {
      if (back.has(`${a.from}\u0000${a.to}`)) continue;
      const r = rank.get(a.from)! + 1;
      if (r > rank.get(a.to)!) { rank.set(a.to, r); changed = true; }
    }
    if (!changed) break;
  }
  // the connected ones first (what flows), then those alone; the first MOST_BOXES drawn
  const linked = (i: string) => arrows.some((a) => a.from === i || a.to === i);
  const order = [...ids].sort((a, b) => rank.get(a)! - rank.get(b)! || Number(linked(b)) - Number(linked(a)));
  const shown = new Set(order.slice(0, MOST_BOXES));
  const ranks: Box[][] = [];
  for (const i of order) if (shown.has(i)) (ranks[rank.get(i)!] ||= []).push(boxes.get(i)!);
  return { ranks: ranks.filter(Boolean), arrows: arrows.filter((a) => shown.has(a.from) && shown.has(a.to)), more: ids.length - shown.size };
}

type Drawn = { d: string; key: string; title: string; stub?: boolean };

function StocksSummary({ g, system }: { g: any; system: string }) {
  const { ranks, arrows, more } = useMemo(() => stockSummary(g, system), [g, system]);
  const box = useRef<HTMLDivElement>(null);
  const [lines, setLines] = useState<{ w: number; h: number; paths: Drawn[] }>({ w: 0, h: 0, paths: [] });
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const draw = () => {
      const o = el.getBoundingClientRect();
      const at = new Map<string, DOMRect>();
      el.querySelectorAll<HTMLElement>("[data-part]").forEach((b) => at.set(b.dataset.part!, b.getBoundingClientRect()));
      const r = (id: string) => { const q = at.get(id)!; return { x: q.left - o.left, y: q.top - o.top, w: q.width, h: q.height }; };
      const paths: Drawn[] = [];
      for (const a of arrows) {
        if (!at.has(a.from) || !at.has(a.to)) continue;
        const s = r(a.from), t = r(a.to);
        let d: string;
        if (t.y > s.y + s.h / 2) {                       // below: bottom to top
          const x1 = s.x + s.w / 2, y1 = s.y + s.h, x2 = t.x + t.w / 2, y2 = t.y - 1, c = (y2 - y1) / 2;
          d = `M${x1},${y1} C${x1},${y1 + c} ${x2},${y2 - c} ${x2},${y2}`;
        } else if (Math.abs(t.y - s.y) < s.h / 2) {      // alongside: side to side
          const right = t.x > s.x, x1 = right ? s.x + s.w : s.x, x2 = right ? t.x - 1 : t.x + t.w + 1, y = s.y + s.h / 2;
          d = `M${x1},${y} L${x2},${t.y + t.h / 2}`;
        } else {                                         // back up: round the left
          const x1 = s.x, y1 = s.y + s.h / 2, x2 = t.x, y2 = t.y + t.h / 2, lx = Math.min(x1, x2) - 14;
          d = `M${x1},${y1} C${lx},${y1} ${lx},${y2} ${x2 - 1},${y2}`;
        }
        paths.push({ d, key: `${a.from}>${a.to}`, title: a.names.join(", ") });
      }
      for (const b of ranks.flat()) {                    // in from outside, out to it: a short stub
        if (!at.has(b.id)) continue;
        const q = r(b.id);
        if (b.ins.length) paths.push({ d: `M${q.x + 10},${q.y - 9} L${q.x + 10},${q.y - 1}`, key: `in>${b.id}`, title: `in: ${b.ins.join(", ")}`, stub: true });
        if (b.outs.length) paths.push({ d: `M${q.x + q.w - 10},${q.y + q.h} L${q.x + q.w - 10},${q.y + q.h + 8}`, key: `${b.id}>out`, title: `out: ${b.outs.join(", ")}`, stub: true });
      }
      setLines({ w: el.scrollWidth, h: el.scrollHeight, paths });
    };
    draw();
    const ro = new ResizeObserver(draw);
    ro.observe(el);
    return () => ro.disconnect();
  }, [ranks, arrows]);
  if (!ranks.length) return <p className="muted compact-empty">No stocks here: nothing to draw.</p>;
  return (
    <div className="compact-sum compact-stocks" ref={box}>
      <svg className="cs-lines" width={lines.w} height={lines.h} aria-hidden="true">
        <defs>
          <marker id="cs-head" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
            <path d="M0,0 L8,4 L0,8 z" />
          </marker>
        </defs>
        {lines.paths.map((p) => (
          <path key={p.key} d={p.d} className={p.stub ? "cs-stub" : "cs-flow"} markerEnd="url(#cs-head)"><title>{p.title}</title></path>
        ))}
      </svg>
      {ranks.map((row, i) => (
        <div key={i} className="cs-rank">
          {row.map((b) => (
            <AppLink key={b.id} to={b.href} data-part={b.id} className={`cs-box cs-${b.kind}`}
              title={[b.title, b.ins.length ? `in: ${b.ins.join(", ")}` : "", b.outs.length ? `out: ${b.outs.join(", ")}` : ""].filter(Boolean).join("\n")}>
              <span className="cs-name">{b.label}</span>
              <span className={`cs-val${b.value === "?" ? " muted" : ""}`}>{b.value}</span>
            </AppLink>
          ))}
        </div>
      ))}
      {more > 0 && <AppLink to={diagramHref({ system })} className="cs-more small">and {plural(more, "more stock")}</AppLink>}
    </div>
  );
}

// ---- Blocks: a row a goal loop

/** Each goal loop of a Blocks graph: its word, the goal, what acts for it (its blocks, the implied keep-GOAL left out),
 *  the stock it keeps and where; those that need someone first. */
export function loopRows(g: any): { name: string; word: string; acts: string[]; inside: string[]; stock: string; setpoint: string; value: any }[] {
  const label = new Map<string, string>((g?.nodes || []).map((n: any) => [n.id, n.label || n.id]));
  const role = new Map<string, string>((g?.nodes || []).map((n: any) => [n.id, n.role]));
  // the loops drawn here alone (the graph's loops can name every goal's; a loop none of whose parts is drawn is elsewhere)
  return Object.entries<any>(g?.loops || {}).filter(([, lp]) => (lp.nodes || []).some((n: string) => label.has(n))).map(([name, lp]) => {
    const blocks: string[] = (lp.nodes || []).filter((n: string) => n.startsWith("blk:"));
    const acts = blocks.filter((b) => label.get(b) !== `keep-${name}`)
      .sort((a, b) => Number(role.get(b) === "controller") - Number(role.get(a) === "controller"))
      .map((b) => label.get(b)!);
    // a loop held inside a closed subsystem: what acts for it is drawn there, not here
    const inside = (lp.nodes || []).filter((n: string) => n.startsWith("sys:")).map((n: string) => label.get(n) || n.slice(4));
    return { name, word: lp.word || "unmeasured", acts, inside, stock: lp.stock, setpoint: lp.setpoint || "", value: lp.value };
  }).sort((a, b) => goalRank(a) - goalRank(b) || a.name.localeCompare(b.name));
}

function LoopsSummary({ g, system }: { g: any; system: string }) {
  const rows = useMemo(() => loopRows(g), [g]);
  if (!rows.length) return <p className="muted compact-empty">No goal here: no loop to draw.</p>;
  const shown = rows.slice(0, MOST_LOOPS);
  return (
    <div className="compact-sum compact-loops">
      <ul className="cl-rows">
        {shown.map((r) => (
          <li key={r.name} data-goal={r.name} data-word={r.word}>
            <AppLink to={diagramHref({ view: "blocks", system, around: `loop/${r.name}` })} className="cl-row" title={`${r.name}: ${r.word}`}>
              <span className="cl-head"><StatusWord status={r.word} /> <b className="cl-goal">{r.name}</b></span>
              <span className="cl-chain">
                <span className="cl-acts">{r.acts.length ? (r.acts.length > 3 ? `${r.acts.slice(0, 3).join(", ")} +${r.acts.length - 3}` : r.acts.join(", ")) : r.inside.length ? <i>inside {r.inside.join(", ")}</i> : <i>nothing acts</i>}</span>
                <span className="cl-to" aria-hidden="true"> → </span>
                <span className="cl-stock">{r.stock}{r.setpoint ? ` ${r.setpoint}` : ""}{r.value != null ? <span className="muted"> (now {fmt(r.value)})</span> : null}</span>
              </span>
            </AppLink>
          </li>
        ))}
      </ul>
      {rows.length > shown.length && <AppLink to={diagramHref({ view: "blocks", system })} className="cs-more small">and {plural(rows.length - shown.length, "more goal")}</AppLink>}
    </div>
  );
}

// ---- Process: the busiest projection's graph of states

function ProcessSummary({ system }: { system: string }) {
  const got = usePanelAnswer<any>("items-overview", {}, 15000, undefined, true);
  const s = scopedBy(useDashboards().table, system);
  const ks: any[] = (got.data?.projections || []).filter((k: any) => !PAGED.has(k.name) && k.name !== "session"
    && (!s || s.has("projections", k.name)) && k.states?.length && k.total);
  if (!got.data) return got.error ? <p className="note lvl-error">The server is not answering ({got.error.message}).</p> : <Loading />;
  if (!ks.length) return <p className="muted compact-empty">No projection here has items in the window.</p>;
  const k = [...ks].sort((a, b) => (b.arrived || 0) - (a.arrived || 0) || (b.total || 0) - (a.total || 0))[0];
  return (
    <div className="compact-sum compact-process" data-projection={k.name}>
      <AppLink to={projectionHref(k.name)} className="cp-name">
        {k.title || k.name} <span className="muted">· {fmt(k.unfinished)} unfinished of {fmt(k.total)}</span>
      </AppLink>
      <StateGraph k={{ ...k, counts: k.now }} counts reached />
      {ks.length > 1 && (
        <AppLink to={diagramHref({ view: "process", system })} className="cs-more small" title={ks.filter((x) => x !== k).map((x) => x.title || x.name).join(", ")}>
          and {plural(ks.length - 1, "more projection")}
        </AppLink>
      )}
    </div>
  );
}

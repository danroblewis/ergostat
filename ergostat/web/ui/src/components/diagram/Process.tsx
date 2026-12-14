import { arrowHead, edgePoints, midOf, roundedPath } from "./geom";
import { pmNodeSub, PM, type Layout } from "./layout";
import { clock, dur, stamp } from "../../lib/format";
import { itemHref } from "../../lib/hrefs";
import type { Acts } from "./Dynamics";
import { gridMap, shortId, stay, STRIP, valueStream, type GridBox, type ProcessDraw } from "./processGrid";

/* The Process view: how items moved, from the record (process.js's pmNode, pmEdgeContent), each materialization in its frame. */

export const pmLabel = (e: any, show: string) =>
  show === "none" ? "" : e.kind === "related" ? (show === "times" ? e.relation : `${e.relation} ${e.count}`)
    : show === "times" ? (e.median != null ? dur(e.median) : "") : String(e.count);

/** A frame's line: how many of its items moved in the window, and since when (the map reads the window's events, so
 *  an item with none in it is not counted: never its objects in all), then how it is drawn. */
export const moved = (k: { items?: number; by?: string }, since?: number) =>
  `${k.items ?? ""} item${k.items === 1 ? "" : "s"} moved ${since != null && Number.isFinite(+since) ? `since ${Date.now() / 1000 - +since < 86400 ? clock(+since) : stamp(+since).slice(0, 16)}` : "in the window"}`
  + (k.by ? ` · ${k.by}` : "");

function PmNode({ n, w, h, most }: { n: any; w: number; h: number; most: number }) {
  if (n.kind !== "activity") {
    const cy = h / 2;
    return (
      <g>
        <rect className="hit" width={w} height={h} rx={h / 2} fill="var(--panel)" stroke="var(--ink)" strokeWidth={1.4} />
        {n.kind === "start" ? <path d={`M13,${cy - 5} L21,${cy} L13,${cy + 5} Z`} fill="var(--ink)" />
          : <rect x={12} y={cy - 4.5} width={9} height={9} fill="var(--ink)" />}
        <text x={28} y={cy + 4} className="t-label">{n.label}<tspan className="t-sub" dx={6}>{n.count}</tspan></text>
      </g>
    );
  }
  const f = most ? Math.sqrt(n.count / most) : 0;
  return (
    <g>
      <rect className="hit" width={w} height={h} rx={6} fill="var(--panel)" stroke="var(--ink)" strokeWidth={1.2} />
      <rect x={0.6} y={0.6} width={w - 1.2} height={h - 1.2} rx={5.5} fill="var(--ink)" opacity={(0.02 + 0.1 * f).toFixed(3)} pointerEvents="none" />
      <text x={w / 2} y={18} textAnchor="middle" className="t-label">{n.label}</text>
      <text x={w / 2} y={34} textAnchor="middle" className="t-sub">{pmNodeSub(n)}</text>
    </g>
  );
}

export function ProcessDrawing({ g, lay, acts, show }: { g: any; lay: Layout; acts: Acts; show: string }) {
  const byId: Record<string, any> = Object.fromEntries(g.nodes.map((n: any) => [n.id, n]));
  const edgeById: Record<string, any> = Object.fromEntries(g.edges.map((e: any) => [e.id, e]));
  const most = Math.max(0, ...g.nodes.map((n: any) => n.count || 0));
  const top = Math.max(1, ...g.edges.map((e: any) => e.count || 0));
  return (
    <>
      <g className="pm-frames">
        {lay.hulls.map((f) => {
          const k = (g.materializations || []).find((x: any) => x.name === f.name) || {};
          return (
            <g key={f.name} className="pm-frame hull" data-materialization={f.name}>
              <rect x={f.x} y={f.y} width={f.width} height={f.height} rx={6} fill="none" stroke="var(--frame, #bbb)" />
              <text x={f.x + 14} y={f.y + 18} className="pm-title">
                {f.name}<tspan className="t-sub" dx={8}>{moved(k, g.since)}</tspan>
              </text>
            </g>
          );
        })}
      </g>
      <g>
        {lay.edges.map((le) => {
          const e = edgeById[le.id], pts = edgePoints(le);
          if (!e || pts.length < 2) return null;
          const w = 1.2 + 4.8 * Math.sqrt((e.count || 0) / top);
          const t = pmLabel(e, show), lb = le.labels?.[0], m = midOf(pts);
          return (
            <g key={le.id} className={["edge", "pm-" + e.kind, e.rework ? "rework" : ""].join(" ")} data-id={e.id}>
              <path d={roundedPath(pts, 6)} fill="none" stroke="var(--ink)" strokeOpacity={0.55} strokeWidth={w} />
              <path d={arrowHead(pts, 8 + w)} fill="var(--ink)" fillOpacity={0.7} />
              {t && <text x={lb ? lb.x + lb.width / 2 : m.x} y={lb ? lb.y + 11 : m.y - 5} textAnchor="middle" className="t-sub elabel"
                paintOrder="stroke" stroke="var(--bg)" strokeWidth={4}>{t}</text>}
              <path d={roundedPath(pts, 6)} className="edge-hit" />
            </g>
          );
        })}
      </g>
      <g>
        {lay.children.map((c) => {
          const n = byId[c.id];
          if (!n) return null;
          return (
            <g key={n.id} className={`node k-${n.kind} pm-node${acts.sel === n.id ? " sel" : ""}`} transform={`translate(${c.x},${c.y})`} data-id={n.id}
              onClick={() => acts.pick(n)}>
              <PmNode n={n} w={c.width} h={c.height} most={most} />
            </g>
          );
        })}
      </g>
    </>
  );
}
export { PM };

/* ---- the Process map on a fixed column grid (draw: options; processGrid.ts lays it out): readable boxes, each a
   state's short name with its full name on hover, the counts in the gap above each line, bypasses above the row and
   returns below it, a finished state double-ruled; and the value stream. Flat and greyscale: ink hairlines, square
   corners; the accent only for a chosen state and the links; amber only for the bottleneck's words. */

export interface GridActs {
  /** the state chosen now (B2), drawn in the accent */
  chosen?: string | null;
  /** a click on a state (B2: set its variable); none: nothing */
  pick?: (state: string) => void;
  /** an item's page (B1: its token) */
  open?: (id: string) => void;
}

const ARROW = "pm-grid-arrow", ARROW_LIGHT = "pm-grid-arrow-light";

function GridDefs() {
  return (
    <defs>
      <marker id={ARROW} viewBox="0 0 8 8" refX={7} refY={4} markerWidth={7} markerHeight={7} orient="auto-start-reverse">
        <path d="M0,0 L8,4 L0,8 Z" fill="var(--ink-2)" />
      </marker>
      <marker id={ARROW_LIGHT} viewBox="0 0 8 8" refX={7} refY={4} markerWidth={7} markerHeight={7} orient="auto-start-reverse">
        <path d="M0,0 L8,4 L0,8 Z" fill="var(--ink-2-line)" />
      </marker>
    </defs>
  );
}

function hoverOf(b: GridBox): string {
  const r = b.r;
  return [`${b.state} (${b.materialization}): ${r.now} now`, r.median != null ? `median stay ${stay(r.median)}` : "",
    r.p90 != null ? `p90 ${stay(r.p90)}` : "", r.oldest != null ? `the oldest there ${stay(r.oldest)}` : "",
    r.finished ? "finished" : "", r.entered ? `entered ${r.entered} times` : "not reached"].filter(Boolean).join("; ");
}

function emptyGrid(g: any): string {
  const ks = (g?.materializations || []).map((k: any) => k.name);
  return ks.length ? `Nothing to draw yet for ${ks.join(", ")}: it declares no states.` : "No materializations here.";
}

const tokenClick = (acts: GridActs, id: string) => (e: { stopPropagation: () => void; preventDefault: () => void }) => {
  e.stopPropagation();
  if (acts.open) { e.preventDefault(); acts.open(id); }
};

export function ProcessGridDrawing({ g, draw, compact = false, acts = {} }: { g: any; draw: ProcessDraw; compact?: boolean; acts?: GridActs }) {
  const m = gridMap(g, draw, compact);
  if (!m.rows.some((r) => r.boxes.length)) return <p className="pm-grid-empty">{draw.empty || emptyGrid(g)}</p>;
  const pad = 36;
  const W = m.width + pad * 2, H = m.height + 8;
  return (
    <svg className="pm-grid" viewBox={`${-pad} 0 ${W} ${H}`} width={W} style={{ maxWidth: "100%", height: "auto" }} role="img"
      aria-label={`The process map of ${m.rows.map((r) => r.materialization).join(", ")}`}>
      <GridDefs />
      {m.rows.map((row) => (
        <g key={row.materialization} className="pm-grid-row" data-materialization={row.materialization}>
          {m.rows.length > 1 && <text x={0} y={row.y + 12} className="pm-grid-caption">{row.materialization}</text>}
          {row.lines.map((l) => (l.kind === "arrive" ? (
            <text key={l.id} x={-pad + 2} y={l.ly} className="pm-grid-count" data-move="^">{l.label}</text>
          ) : (
            <g key={l.id} className={`pm-grid-move pm-grid-${l.kind}${l.path ? ` pm-path-${l.path}` : ""}${l.known ? " pm-grid-known" : ""}`} data-move={`${l.from}>${l.to}`} data-path={l.path}
              data-known={l.known ? l.known.how : undefined}>
              <title>{l.known ? `${l.from} → ${l.to}: none in the window; ${l.known.how === "declared" ? "its declared states' order (no move recorded yet)" : `${l.known.n} move${l.known.n === 1 ? "" : "s"} in all its record`}`
                : `${l.from} → ${l.to}: ${l.count} move${l.count === 1 ? "" : "s"}${l.median != null ? `; median ${stay(l.median)} in ${l.from}` : ""}${l.p90 != null ? `, p90 ${stay(l.p90)}` : ""}${l.path === "on" ? "; this item made it" : ""}`}</title>
              <path d={l.d} fill="none" stroke={l.path === "on" ? "var(--ink)" : l.path === "off" || l.known ? "var(--ink-2-line)" : "var(--ink-2)"}
                strokeWidth={l.path === "on" ? 2.5 : l.path === "off" || l.known ? 1 : 1.5} strokeDasharray={l.dashed ? "6 5" : undefined}
                markerEnd={`url(#${l.path === "off" || l.known ? ARROW_LIGHT : ARROW})`} />
              {l.label && <text x={l.lx} y={l.ly} textAnchor="middle" className="pm-grid-count">{l.label}</text>}
              {l.time && (l.tx != null ? <text x={l.tx} y={l.ty} textAnchor="middle" className="pm-grid-time">{l.time}</text>
                : <text x={l.lx} y={l.ly + (l.kind === "bypass" ? -11 : 11)} textAnchor="middle" className="pm-grid-time">{l.time}</text>)}
            </g>
          )))}
          {row.boxes.map((b) => {
            const chosen = acts.chosen === b.state;
            const ink = chosen ? "var(--accent)" : b.path === "off" ? "var(--ink-2-line)" : "var(--ink)";
            return (
              <g key={b.id} className={`pm-grid-state${b.r.finished ? " finished" : ""}${chosen ? " chosen" : ""}${acts.pick ? " pickable" : ""}${b.path ? ` pm-path-${b.path}` : ""}${b.now ? " pm-now" : ""}`}
                data-state={b.state} data-path={b.path} data-now={b.now ? "" : undefined} transform={`translate(${b.x},${b.y})`} onClick={acts.pick ? () => acts.pick!(b.state) : undefined}>
                <title>{hoverOf(b) + (b.now ? `; ${row.item ? shortId(row.item) : "this item"} is here now` : b.path === "on" ? "; this item was here" : "")}</title>
                {b.now && <rect x={-4} y={-4} width={b.w + 8} height={b.h + 8} fill="none" stroke="var(--ink)" strokeWidth={2} data-ring />}
                <rect width={b.w} height={b.h} fill="var(--bg)" stroke={ink} strokeWidth={chosen ? 2 : b.path === "on" ? 1.5 : 1} />
                {b.r.finished && <rect x={3} y={3} width={b.w - 6} height={b.h - 6} fill="none" stroke={ink} strokeWidth={1} />}
                <text x={b.w / 2} y={22} textAnchor="middle" className="pm-grid-name">{b.short}</text>
                {b.lines.map((t, i) => <text key={i} x={b.w / 2} y={40 + i * 14} textAnchor="middle" className="pm-grid-sub">{t}</text>)}
                {b.tokens.map((id, i) => (
                  <a key={id} href={itemHref(id)} className="pm-grid-token" data-token={id} onClick={tokenClick(acts, id)}>
                    <text x={b.w / 2} y={40 + (b.lines.length + i) * 14} textAnchor="middle">{b.labels?.[i] ?? shortId(id)}</text>
                  </a>
                ))}
              </g>
            );
          })}
          {row.rarer && (
            <text x={0} y={row.y + row.h - 6 - (row.hidden.length ? 18 : 0)} className="pm-grid-said" data-rarer>{row.rarer}</text>
          )}
          {row.hidden.length > 0 && (
            <text x={0} y={row.y + row.h - 6} className="pm-grid-said">{`Not reached, left out: ${row.hidden.join(", ")}.`}</text>
          )}
        </g>
      ))}
    </svg>
  );
}

/** A value-stream map (v3's proposal 1): the steps' data boxes, the queues between them, suppliers above, the owner's
 *  step below, returns routed under the row, and the lead-time ladder aligned under the steps. */
export function ValueStreamDrawing({ g, draw, acts = {} }: { g: any; draw: ProcessDraw; acts?: GridActs }) {
  const v = valueStream(g, draw);
  if (!v.steps.length) return <p className="pm-grid-empty">{draw.empty || emptyGrid(g)}</p>;
  const mid = v.rowY + 48;
  const W = v.width + 8, H = v.height + 12;
  const cx = (i: number) => v.steps[i].x + v.steps[i].w / 2;
  const arrow = (d: string, dash?: string) => (
    <path d={d} fill="none" stroke="var(--ink-2)" strokeWidth={1.5} strokeDasharray={dash} markerEnd={`url(#${ARROW})`} />);
  return (
    <svg className="pm-grid pm-vs" viewBox={`0 -4 ${W} ${H}`} width={W} style={{ maxWidth: "100%", height: "auto" }} role="img"
      aria-label={`A value stream of ${v.steps.length} steps: ${v.steps.map((s) => s.name).join(", ")}`}>
      <GridDefs />
      {v.suppliers.map((s) => {
        const t = v.steps[s.into];
        return (
          <g key={s.name} className="pm-vs-supplier" data-supplier={s.name}>
            <rect x={s.x} y={s.y} width={s.w} height={s.h} fill="var(--bg)" stroke="var(--ink)" />
            <text x={s.x + 8} y={s.y + 17} className="pm-grid-name">{s.name}</text>
            <text x={s.x + 8} y={s.y + 32} className="pm-grid-sub">{[s.who !== s.name ? s.who : "", s.rung].filter(Boolean).join(" · ")}</text>
            {s.says && <text x={s.x + 8} y={s.y + 46} className="pm-grid-sub">{s.says}</text>}
            {t && arrow(`M${s.x + s.w / 2},${s.y + s.h} L${s.x + s.w / 2},${t.y - 2}`)}
          </g>
        );
      })}
      {[v.sources, v.written].map((b, i) => b && (
        <g key={i ? "written" : "sources"} className="pm-vs-end" data-vs-end={i ? "written" : "sources"}>
          <rect x={b.x} y={b.y} width={b.w} height={b.h} fill="var(--bg)" stroke="var(--ink)" />
          <text x={b.x + b.w / 2} y={b.y + 20} textAnchor="middle" className="pm-grid-name">{b.name}</text>
          {b.lines.map((t, j) => <text key={j} x={b.x + b.w / 2} y={b.y + 36 + j * 14} textAnchor="middle" className="pm-grid-sub">{t}</text>)}
          {i === 0 && v.steps[0] && arrow(`M${b.x + b.w},${mid} L${v.steps[0].x - 2},${mid}`)}
          {i === 1 && (() => { const l = v.steps[v.steps.length - 1]; return arrow(`M${l.x + l.w},${mid} L${b.x - 2},${mid}`); })()}
        </g>
      ))}
      {v.steps.map((s, i) => {
        const prev = v.steps[i - 1];
        const qx = s.x - v.gap / 2;
        return (
          <g key={s.name} className={`pm-vs-step${s.bottleneck ? " bottleneck" : ""}`} data-step={s.name}>
            {prev && arrow(`M${prev.x + prev.w},${mid} L${s.x - 2},${mid}`)}
            {s.queue && (
              <g className="pm-vs-queue" data-queue={s.name}>
                <title>{`Waiting before ${s.name}: ${s.queue.now}${s.queue.oldest != null ? `, the oldest for ${stay(s.queue.oldest)}` : ""} (${s.queue.states.join(", ")})`}</title>
                <path d={`M${qx},${mid - 40} l13,22 l-26,0 Z`} fill="var(--bg)" stroke="var(--ink)" strokeWidth={1.2} />
                <text x={qx} y={mid - 21} textAnchor="middle" className="pm-vs-i">I</text>
                <text x={qx} y={mid + 14} textAnchor="middle" className="pm-grid-count">{s.queue.now}</text>
                {s.queue.oldest != null && s.queue.now > 0 && (
                  <text x={qx} y={mid + 27} textAnchor="middle" className={`pm-grid-time${s.bottleneck ? " warn" : ""}`}>{stay(s.queue.oldest)}</text>
                )}
              </g>
            )}
            <g className={`pm-grid-state${acts.pick ? " pickable" : ""}`} transform={`translate(${s.x},${s.y})`}
              onClick={acts.pick && s.states[0] ? () => acts.pick!(s.states[0]) : undefined}>
              <title>{`${s.name}: ${s.states.join(", ")}${s.materialization ? ` of ${s.materialization}` : ""}; in work ${s.inWork}, done ${s.done}${s.cycle != null ? `, cycle p50 ${stay(s.cycle)}` : ""}`}</title>
              <rect width={s.w} height={s.h} fill="var(--bg)" stroke="var(--ink)" strokeWidth={s.bottleneck ? 2.5 : 1} />
              <line x1={0} x2={s.w} y1={22} y2={22} stroke="var(--line-strong)" />
              <text x={8} y={16} className="pm-grid-name">{s.name}</text>
              <text x={8} y={37} className="pm-grid-sub">{s.who || "who fills it: not said"}</text>
              <text x={8} y={51} className="pm-grid-sub">{s.rung}</text>
              <text x={8} y={66} className="pm-grid-sub">{`in work ${s.inWork}`}</text>
              <text x={8} y={79} className="pm-grid-sub">{`done ${s.done}`}</text>
              <text x={8} y={92} className="pm-grid-sub">{s.cycle != null ? `cycle p50 ${stay(s.cycle)}` : "cycle p50: none yet"}</text>
            </g>
            {s.bottleneck && <text x={s.x} y={s.y - 6} className="pm-vs-bottleneck">bottleneck: work waits here</text>}
          </g>
        );
      })}
      {v.returns.map((r) => {
        const a = v.steps[r.from], b = v.steps[r.to];
        const y = v.rowY + 96 + 22 + r.lane * STRIP, xa = a.x + a.w * 0.6, xb = b.x + b.w * 0.4;
        return (
          <g key={`${r.from}>${r.to}`} className="pm-grid-move pm-grid-return" data-return={`${a.name}>${b.name}`}>
            <title>{`${a.name} back to ${b.name}: ${r.count} (into ${r.label})`}</title>
            {arrow(`M${xa},${a.y + a.h} L${xa},${y} L${xb},${y} L${xb},${b.y + b.h + 2}`)}
            <text x={(xa + xb) / 2} y={y + 12} textAnchor="middle" className="pm-grid-count">{`↺ ${r.label} ${r.count}`}</text>
          </g>
        );
      })}
      {v.owner && (() => {
        const o = v.owner, a = v.steps[o.after], b = v.steps[o.before];
        const dash = o.used ? undefined : "6 5";
        return (
          <g className="pm-vs-owner" data-owner="">
            <rect x={o.x} y={o.y} width={o.w} height={o.h} fill="var(--bg)" stroke="var(--ink)" strokeDasharray={dash} />
            <text x={o.x + 8} y={o.y + 17} className="pm-grid-name">You</text>
            <text x={o.x + 8} y={o.y + 32} className="pm-grid-sub">owner · person</text>
            <title>{`${o.now} of this process's items wait for you in its step; the Inbox lists every decision waiting`}</title>
            <text x={o.x + 8} y={o.y + 46} className="pm-grid-sub">{`${o.now} to decide here`}</text>
            {a && arrow(`M${cx(o.after)},${a.y + a.h} L${cx(o.after)},${o.y + o.h / 2} L${o.x - 2},${o.y + o.h / 2}`, dash)}
            {b && arrow(`M${o.x + o.w},${o.y + o.h / 2} L${cx(o.before)},${o.y + o.h / 2} L${cx(o.before)},${b.y + b.h + 2}`, dash)}
          </g>
        );
      })()}
      {v.ladder.length > 0 && (
        <g className="pm-vs-ladder">
          <text x={0} y={v.ladder[0].y - 24} className="pm-grid-caption">Lead time, step by step</text>
          <text x={0} y={v.ladder[0].y - 10} className="pm-grid-said">upper line waiting, lower line in work</text>
          {v.ladder.map((r) => {
            // the full ladder: across every step it reached, the wait before each step on the upper line and its work
            // on the lower (a step it passed in no time says 0s); an open item's steps still ahead dashed on the upper
            const up = r.y + 16, low = r.y + 36;
            const pts: string[] = [];
            const said: { x: number; y: number; t: string; key: string }[] = [];
            r.cells.forEach((c, i) => {
              if (i > r.reach) return;
              const s = v.steps[i];
              pts.push(`${s.x - v.gap},${up}`, `${s.x},${up}`);
              said.push({ x: s.x - v.gap / 2, y: up - 4, t: stay(c.wait), key: `w${i}` });
              if (i === r.reach && r.now === "wait") return;
              pts.push(`${s.x},${low}`, `${s.x + s.w},${low}`);
              said.push({ x: s.x + s.w / 2, y: low + 13, t: stay(c.work), key: `k${i}` });
            });
            const end = v.steps[v.steps.length - 1];
            const lastX = pts.length ? Number(pts[pts.length - 1].split(",")[0]) : 0;
            const ahead = r.open && lastX < end.x + end.w ? `M${lastX},${up} L${end.x + end.w},${up}` : "";
            const endX = v.written ? v.written.x : end.x + end.w + 10;
            const lx = v.sources ? v.sources.x : 0;
            // (its words end before the first step's wait: cut to the room there, whole on hover; about 6 px a letter)
            const room = Math.max(8, Math.floor(((v.steps[0]?.x ?? 200) - v.gap - lx - 8) / 6));
            const cut = (t: string) => (t.length > room ? `${t.slice(0, room - 1)}…` : t);
            const sub = r.open ? `${r.sub}, not finished` : r.sub;
            return (
              <g key={r.id} className="pm-vs-rung" data-ladder={r.id} data-reach={r.reach} data-open={r.open ? "" : undefined}>
                <title>{`${r.label}: ${sub}`}</title>
                <a href={itemHref(r.id)} onClick={tokenClick(acts, r.id)}>
                  <text x={lx} y={v.sources ? up : r.y} className="pm-grid-sub" data-ladder-label>{cut(r.label)}</text>
                </a>
                <text x={lx} y={v.sources ? up + 14 : r.y + 12} className="pm-grid-said">{cut(sub)}</text>
                {pts.length > 1 && <polyline points={pts.join(" ")} fill="none" stroke="var(--ink)" strokeWidth={1.5} />}
                {ahead && <path d={ahead} fill="none" stroke="var(--ink-2)" strokeWidth={1.2} strokeDasharray="5 4" data-ahead />}
                {said.map((x) => <text key={x.key} x={x.x} y={x.y} textAnchor="middle" className="pm-grid-time">{x.t || "0s"}</text>)}
                <text x={endX} y={up} className="pm-grid-sub">{r.open ? `${r.now === "wait" ? "waiting" : "in work"}: ${stay(r.lead)} so far, and counting` : `lead ${stay(r.lead)}`}</text>
                {r.lead > 0 && <text x={endX} y={low} className="pm-grid-sub">{`in work ${stay(r.work)} (${Math.round((100 * r.work) / r.lead)}%)`}</text>}
              </g>
            );
          })}
        </g>
      )}
    </svg>
  );
}

import type React from "react";
import { useNavigate } from "react-router-dom";
import { failingOf, unmeasurableOf, useStatus } from "../../state/status";
import { itemHref } from "../../lib/hrefs";
import { measuredItemsHref, measuredWords } from "../../lib/stocks";
import { arrowHead, curve, edgePoints, pipeHead, roundedPath, shortened, textWidth } from "./geom";
import { fmt } from "../../lib/format";
import { levelSpark, loopMarks, SPARK, type DynamicsDraw, type LoopMark } from "./dynamicsDraw";
import { loopSpots } from "./chain";
import { nameOf, portSide, SD_STOCK, SD_STUB, sdAuxLines, sdLabelLines, sdLevel, sdNoUnit, sdStockLines, sdValue, SYS_LINE, SYS_ROW, SYS_SPARK, SYS_TOP, sysLines, sysLinesTop, systemDescLines, UPKEEP, type Layout, type SdLine } from "./layout";

/* The Dynamics view: stocks, flows (pipes with their valves), clouds, auxiliaries, connectors, and closed systems as
   modules with their connection points (dynamics.js's SD_DRAW and sdEdgeContent). Class names are the old page's. */

const MINUS = "−";
const sign = (p: string | null) => (p === "+" ? "+" : p === "-" ? MINUS : null);
/* heavy outline: a goal inside it that the view depends on is stuck (the server's status: hierarchical views 3.4);
   the rest of its goals are its quiet "inside" line, never the parent failing */
const goalsOff = (n: any) => n.status === "stuck";
/* nothing moved in the window (the server's `active`, activity.py): drawn in the muted grey, in place, while the
   drawing shows its numbers (the Dynamics drawing always does: its levels and rates); pointed at or chosen, in ink */
export const idle = (x: any) => x?.active === false;

export interface Acts {
  pick: (n: any) => void;
  pickEdge?: (e: any) => void;
  toggleSystem: (name: string) => void;
  drill: (name: string) => void;
  sel: string | null;
}

/** A stock's mark for what it is measured from (SPEC §6): a materialization's items (a little list, its items one click
 *  away), or read from outside the model (an arrow in from its edge: unmodelled). None without a sensor. */
function MeasuredMark({ n }: { n: any }) {
  const navigate = useNavigate();
  const m = n.measured;
  if (!m || m.from === "none") return null;
  const href = measuredItemsHref(m);
  const title = `${n.label}: ${measuredWords(m)}${href ? " (click: its items)" : ""}`;
  const go = href ? (ev: React.MouseEvent) => { ev.stopPropagation(); navigate(href); } : undefined;
  return (
    <g className={`sd-measured sd-measured-${m.from}${href ? " linked" : ""}`} data-measured={m.from} transform="translate(5,5)" onClick={go}>
      <title>{title}</title>
      <rect width={12} height={10} fill="transparent" stroke="none" />
      {m.from === "materialization"
        ? <path d="M1,1.5 H11 M1,5 H11 M1,8.5 H11" />
        : <path d="M0,5 H8 M5,2 L8.5,5 L5,8" />}
    </g>
  );
}

/** A stock as v1's proposal 9 draws it: a rectangle, its name (13, 600), its level (22) with its unit muted, and at
 *  most two short lines under it. */
function Stock({ n, w, h }: { n: any; w: number; h: number }) {
  const bare = !sdValue(n);
  const { v, unit } = sdLevel(n);
  return (
    <g>
      <rect className="hit sd-stock" width={w} height={h} strokeDasharray={n.outside ? "5 4" : undefined} />
      <MeasuredMark n={n} />
      <text x={w / 2} y={bare ? h / 2 + 4 : SD_STOCK.NAME} textAnchor="middle" className="t-label sd-name sd-stock-name">{nameOf(n)}</text>
      {!bare && (
        <text x={w / 2} y={SD_STOCK.LEVEL} textAnchor="middle" className="sd-value live">
          {/* no level read: said in words, never a dash beside a unit (– 1 would read as minus one) */}
          {v === "–" ? <tspan className="sd-unit">not read</tspan> : <>
            <tspan className="sd-level">{v}</tspan>
            {unit && unit !== "1" ? <tspan className="sd-unit" dx={5}>{unit}</tspan> : !unit && sdNoUnit(n) && <tspan className="sd-nounit" dx={5}>unit ?</tspan>}
          </>}
        </text>
      )}
      {sdStockLines(n).map((t, i) => (
        <text key={i} x={w / 2} y={SD_STOCK.LEVEL + 16 + i * SD_STOCK.LINE} textAnchor="middle" className="t-sub sd-stock-line">{t}</text>
      ))}
    </g>
  );
}

/** A materialization that counts no stock or flow yet: a dashed frame with words, never drawn as failing. */
function Pending({ n, w, h }: { n: any; w: number; h: number }) {
  return (
    <g className="sd-pending" data-pending={n.label}>
      <rect className="hit sd-pending-frame" width={w} height={h} rx={2} />
      {n.item ? (
        <a href={itemHref(String(n.item))} onClick={(e) => e.stopPropagation()}>
          <text x={12} y={22} className="sd-pending-name" data-pending-item={n.item}>{n.label}<tspan className="t-sub" dx={8}>no stocks yet</tspan></text>
        </a>
      ) : <text x={12} y={22} className="sd-pending-name">{n.label}<tspan className="t-sub" dx={8}>no stocks yet</tspan></text>}
      {n.source && <text x={12} y={40} className="t-sub sd-pending-source">{n.source}</text>}
      <text x={12} y={n.source ? 56 : 40} className="t-sub sd-pending-says">{n.says}</text>
    </g>
  );
}

function Aux({ n, w, h }: { n: any; w: number; h: number }) {
  // (a gap nothing acts on: its connector out, up from its name, ending open; no loop closes, so no B is drawn)
  const top = n.noFeedback ? SD_STUB : 0;
  return (
    <g>
      {top > 0 && (
        <g className="sd-open-stub" data-open-loop={n.goal || n.id}>
          <path className="sd-stub-line" d={`M${w / 2},${top} V5`} />
          <circle className="sd-stub-end" cx={w / 2} cy={3} r={2.6} />
        </g>
      )}
      <rect className="hit sd-aux" y={top} width={w} height={h - top} rx={3} />
      {sdAuxLines(n).map((t, i) => (
        <text key={i} x={w / 2} y={top + 14 + i * 14} textAnchor="middle"
          className={i === 0 ? "t-label sd-name" : t === "(exogenous)" ? "t-sub sd-exo" : "t-sub sd-value" + (n.role === "desired" ? "" : " live")}>
          {t}
        </text>
      ))}
    </g>
  );
}

/** A valve: a filled bowtie on its pipe, 18 by 14 (turned for a pipe that runs down). */
function Valve({ n, w, h, vertical }: { n: any; w: number; h: number; vertical?: boolean }) {
  const pipe = `M0,${h / 2} H${w}`, cx = w / 2, cy = h / 2;
  return (
    <g transform={vertical ? `rotate(90 ${cx} ${cy})` : undefined}>
      <rect className="hit" x={-2} y={-2} width={w + 4} height={h + 4} rx={6} fill="transparent" stroke="transparent" />
      <path d={pipe} className="sd-pipe-out" />
      <path d={pipe} className="sd-pipe-in" />
      <path className="sd-valve" d={`M${cx - 9},${cy - 7} L${cx},${cy} L${cx - 9},${cy + 7} Z M${cx + 9},${cy - 7} L${cx},${cy} L${cx + 9},${cy + 7} Z`} />
    </g>
  );
}

/** A line of a part's label: a flow's name (600), its rung word and block (the rung word muted), or its rate. */
/** A hairline from a label placed away from its valve to the valve (chain.ts: `leader`), from the label's nearest edge. */
function LabelLeader({ lb }: { lb: any }) {
  const h = lb.height || 16, { x, y } = lb.leader;
  const ex = Math.min(Math.max(x, lb.x), lb.x + lb.width), ey = Math.min(Math.max(y, lb.y), lb.y + h);
  const len = Math.hypot(x - ex, y - ey) || 1, cut = Math.min(14, len / 2);
  return <line className="sd-leader" x1={ex} y1={ey} x2={x - ((x - ex) / len) * cut} y2={y - ((y - ey) / len) * cut} />;
}

function LabelLine({ l, x, y, anchor, cloud }: { l: SdLine; x: number; y: number; anchor: "start" | "middle" | "end"; cloud: boolean }) {
  if (l.kind === "block") {
    return (
      <text x={x} y={y} textAnchor={anchor} className="t-sub sd-flow-block">
        <tspan className="sd-rung">{l.rung} block </tspan><tspan className="sd-block-name">{l.block}</tspan>
      </text>
    );
  }
  const cls = cloud || l.kind === "muted" ? "t-sub sd-shadow" : l.kind === "name" ? "t-label sd-name sd-flow-name" : "t-sub sd-value live";
  return <text x={x} y={y} textAnchor={anchor} className={cls}>{l.text}</text>;
}

/** A feedback loop's mark (↻, its tag, then its name muted): its width, for finding it room. */
const markWidth = (m: LoopMark) => textWidth(m.tag) * 1.1 + textWidth(m.name) + 28;

/** A feedback loop marked inside the loop it names (chain.ts loopSpots: clear of every part, label and line). */
function LoopMarkAt({ m, at }: { m: LoopMark; at?: { x: number; y: number } }) {
  if (!at) return null;
  const x = at.x, y = at.y + 5;
  return (
    <text x={x} y={y} textAnchor="middle" className="sd-loop-mark" data-loop={m.id}>
      <tspan className="sd-loop-sym">↻</tspan><tspan className="sd-loop-tag" dx={4}>{m.tag}</tspan><tspan className="sd-loop-name" dx={5}>{m.name}</tspan>
    </text>
  );
}

function Cloud({ w, h }: { w: number; h: number }) {
  const d = `M${w * 0.22},${h * 0.82} C${w * 0.02},${h * 0.82} ${w * 0.02},${h * 0.42} ${w * 0.22},${h * 0.45}
             C${w * 0.22},${h * 0.12} ${w * 0.55},${h * 0.08} ${w * 0.6},${h * 0.32}
             C${w * 0.7},${h * 0.12} ${w * 0.95},${h * 0.22} ${w * 0.86},${h * 0.5}
             C${w * 1.02},${h * 0.56} ${w * 0.98},${h * 0.84} ${w * 0.8},${h * 0.82} Z`;
  return <g><path className="hit sd-cloud" d={d} /></g>;
}

function Terminal({ n, w, h }: { n: any; w: number; h: number }) {
  const stub = n.role === "stub";
  return (
    <g>
      <rect className="hit" width={w} height={h} rx={4} fill="transparent" stroke="transparent" />
      {stub && n.names?.length > 1 && <title>{n.names.join(", ")}</title>}
      {n.of === "stock" && !stub && <rect className="sd-shadow-stock" x={1} y={2} width={w - 2} height={h - 4} />}
      <text x={stub ? 2 : w / 2} y={h / 2 + 4} textAnchor={stub ? "start" : "middle"} className="t-sub sd-shadow">{stub ? n.label : `<${n.label}>`}</text>
    </g>
  );
}

function SysBtn({ x, label, title, onClick }: { x: number; label: string; title: string; onClick: () => void }) {
  return (
    <g className="sys-btn" transform={`translate(${x},10)`} onClick={(ev) => { ev.stopPropagation(); onClick(); }}>
      <title>{title}</title>
      <rect width={textWidth(label) + 14} height={20} rx={4} />
      <text x={7} y={14}>{label}</text>
    </g>
  );
}

function System({ n, w, h, acts }: { n: any; w: number; h: number; acts: Acts }) {
  const said = systemDescLines(n, w);
  const at = { west: 0, east: 0 };
  const into = "Into", open = "Open";
  return (
    <g className={n.remote ? `sys-remote remote-${n.remote.state}` : undefined}>
      <rect className={"hit sd-module" + (goalsOff(n) ? " sys-off" : "")} width={w} height={h} rx={8}
        strokeDasharray={n.upkeep ? "6 4" : n.remote ? "9 5" : undefined} />
      <text x={16} y={24} className="t-label sys-title">{nameOf(n)}</text>
      {said.map((t, i) => <text key={i} x={16} y={42 + i * 14} className={"t-sub sys-desc" + (n.remote ? " live" : "")}>{t}</text>)}
      {n.upkeep && <text x={16} y={44 + said.length * 14} className="t-sub sys-upkeep">{UPKEEP}</text>}
      <SysBtn x={w - textWidth(into) - 24} label={into} title="Draw this system alone, with what it reaches outside at its edge" onClick={() => acts.drill(n.label)} />
      <SysBtn x={w - textWidth(into) - textWidth(open) - 46} label={open} title="Open it here: its parts in place of the box" onClick={() => acts.toggleSystem(n.label)} />
      {sysLines(n).map((l, i) => {
        const y = sysLinesTop(n) + i * SYS_LINE + 10;
        const sp = l.points ? levelSpark(l.points, SYS_SPARK, 12) : null;
        return (
          <g key={`line-${i}`} className={l.quiet ? "sys-inside" : "sys-measure"} data-measure={l.measure?.part}>
            <text x={16} y={y} className={"t-sub" + (l.quiet ? " sys-desc" : " live")}>{l.text}</text>
            {sp && <path d={sp.d} transform={`translate(${w - SYS_SPARK - 16},${y - 10})`} className="sys-spark" fill="none" />}
          </g>
        );
      })}
      {(n.ports || []).map((p: any) => {
        const side = portSide(p), left = side === "west";
        const y = SYS_TOP + at[side]++ * SYS_ROW;
        return (
          <text key={p.id} x={left ? 8 : w - 8} y={y + 4} className="t-sub sd-port-name" textAnchor={left ? "start" : "end"} data-part={p.part} data-side={side}>
            <title>{p.label}</title>
            {nameOf(p)}
            {p.value && <tspan className="live" dx={6} opacity={0.75}>{p.value}</tspan>}
          </text>
        );
      })}
    </g>
  );
}

function Part({ n, w, h, acts, vertical }: { n: any; w: number; h: number; acts: Acts; vertical?: boolean }) {
  switch (n.kind) {
    case "stock": return <Stock n={n} w={w} h={h} />;
    case "auxiliary": return <Aux n={n} w={w} h={h} />;
    case "valve": case "disturbance": return <Valve n={n} w={w} h={h} vertical={vertical} />;
    case "pending": return <Pending n={n} w={w} h={h} />;
    case "cloud": return <Cloud w={w} h={h} />;
    case "system": return <System n={n} w={w} h={h} acts={acts} />;
    case "terminal": return <Terminal n={n} w={w} h={h} />;
    default: return <rect className="hit" width={w} height={h} rx={4} />;
  }
}

function Edge({ e, le, g }: { e: any; le: any; g: any }) {
  const pts = edgePoints(le);
  if (pts.length < 2) return null;
  const loopSt = (e.loops || []).map((k: string) => g.loops?.[k]?.status).find(Boolean);
  const cls = ["edge", e.kind, loopSt ? "loop-" + loopSt : "", e.inferred ? "inferred" : "", idle(e) ? "idle" : ""].filter(Boolean).join(" ");
  if (e.kind === "pipe") {
    const two = e.twoWay && !e.arrow;
    let body = e.arrow ? shortened(pts, 14) : pts;
    if (two) body = shortened(body.slice().reverse(), 14).reverse();
    const bd = roundedPath(body, 10);
    // a filled head (v1's proposal 9); an idle pipe's from the stylesheet: grey unless pointed at
    const head = idle(e) ? { stroke: "none" } : { fill: "var(--sd-ink)", stroke: "none" };
    return (
      <g className={cls} data-id={e.id} data-nodes={`${e.source} ${e.target}`}>
        <path d={bd} className="pipe-out" />
        <path d={bd} className="pipe-in" />
        {e.arrow && <path className="pipe-head" d={pipeHead(pts)} style={head} />}
        {two && <path className="pipe-tail" d={pipeHead(pts.slice().reverse())} style={head} />}
        <path d={roundedPath(pts, 10)} className="edge-hit" />
      </g>
    );
  }
  // a link the chain layout routed (orthogonal, outside the chain) is drawn on its route; one ELK laid, as a curve
  const c = le.ortho ? { d: roundedPath(pts, 6), tail: pts[pts.length - 2], tip: pts[pts.length - 1] } : curve(pts);
  const s = sign(e.polarity);
  const ang = Math.atan2(c.tip.y - c.tail.y, c.tip.x - c.tail.x);
  // its sign beside its head: back along the line and to its left (sdPlaceSigns searches; this only steps aside)
  const sx = c.tip.x - 14 * Math.cos(ang) + 9 * Math.sin(ang), sy = c.tip.y - 14 * Math.sin(ang) - 9 * Math.cos(ang) + 4;
  return (
    <g className={cls} data-id={e.id} data-nodes={`${e.source} ${e.target}`}>
      <path d={c.d} className={"info sd-connector" + (e.drivenBy ? " driven-by" : "")} />
      <path d={arrowHead([c.tail, c.tip], 7)} className="head sd-head" />
      {!e.cut && <text x={sx} y={sy} textAnchor="middle" className={"polarity" + (s ? "" : " unknown")} paintOrder="stroke" data-edge={e.id}>{s || "?"}</text>}
      <path d={roundedPath(pts, 7)} className="edge-hit" />
    </g>
  );
}

export function DynamicsDrawing({ g, lay, acts, draw }: { g: any; lay: Layout; acts: Acts; draw?: DynamicsDraw }) {
  const marks = loopMarks(g, draw?.loops);
  const spots = marks.length ? loopSpots(g, lay, marks, (id) => markWidth(marks.find((m) => m.id === id)!)) : {};
  const byId: Record<string, any> = Object.fromEntries(g.nodes.map((n: any) => [n.id, n]));
  const { status } = useStatus();   // a part whose sensor's newest read failed is drawn unmeasured
  const failing = (n: any) => { const xs = failingOf(status, n.kind === "valve" || n.kind === "disturbance" ? `flow:${n.flow || n.label}` : n.id);
    return xs.length ? xs.map((x) => `sensor ${x.sensor} failing: ${x.why}`).join("; ") : ""; };
  // a part whose measure has nothing to measure yet: drawn unmeasured in grey, not as a fault
  const notYet = (n: any) => unmeasurableOf(status, n.kind === "valve" || n.kind === "disturbance" ? `flow:${n.flow || n.label}` : n.id)
    .map((x) => `not measurable yet: ${x.why}`).join("; ");
  const edgeById: Record<string, any> = Object.fromEntries(g.edges.map((e: any) => [e.id, e]));
  return (
    <>
      <g className="hulls">
        {lay.hulls.map((h) => (
          <g key={h.name} className="hull">
            <rect x={h.x} y={h.y} width={h.width} height={h.height} rx={6} fill="none" stroke="var(--frame, #bbb)" strokeDasharray="4 3" />
            <text x={h.x + 12} y={h.y + 4} className="sys-hull-label" onClick={(ev) => { ev.stopPropagation(); acts.toggleSystem(h.name); }}>{h.name} ▾</text>
          </g>
        ))}
      </g>
      <g>{lay.edges.map((le) => edgeById[le.id] && <Edge key={le.id} e={edgeById[le.id]} le={le} g={g} />)}</g>
      <g>
        {lay.children.map((ln) => {
          const n = byId[ln.id];
          if (!n) return null;
          const lb = ln.labels?.[0];
          const lines = lb ? sdLabelLines(n) : [];
          return (
            <g key={n.id} className={`node k-${n.kind}${n.inferred ? " inferred" : ""}${acts.sel === n.id ? " sel" : ""}${failing(n) ? " unmeasured" : notYet(n) ? " unmeasurable" : ""}${idle(n) ? " idle" : ""}`} transform={`translate(${ln.x},${ln.y})`} data-id={n.id}
              onClick={() => acts.pick(n)} onDoubleClick={(ev) => { if (n.kind === "system") { ev.stopPropagation(); acts.toggleSystem(n.label); } }}>
              <title>{n.label}{failing(n) ? `: unmeasured, ${failing(n)}` : notYet(n) ? `: unmeasured, ${notYet(n)}` : ""}</title>
              <Part n={n} w={ln.width} h={ln.height} acts={acts} vertical={(ln as any).vertical} />
              {/* its label's whole box takes the click, not only the strokes of its letters */}
              {lb?.leader && lines.length > 0 && <LabelLeader lb={lb} />}
              {lb && lines.length > 0 && <rect className="label-hit" x={lb.x} y={lb.y} width={lb.width} height={lb.height || lines.length * 16 + 4} fill="transparent" />}
              {lb && lines.map((l, i) => (
                <LabelLine key={i} l={l} x={lb.align === "start" ? lb.x : lb.align === "end" ? lb.x + lb.width : lb.x + lb.width / 2} y={lb.y + 13 + i * 16}
                  anchor={lb.align === "start" || lb.align === "end" ? lb.align : "middle"} cloud={n.kind === "cloud"} />
              ))}
            </g>
          );
        })}
      </g>
      {marks.length > 0 && <g className="sd-loop-marks">{marks.map((m) => <LoopMarkAt key={m.id} m={m} at={spots[m.id]} />)}</g>}
      {draw?.spark === "level" && <LevelSparks lay={lay} byId={byId} />}
    </>
  );
}

/** spark: level: under each stock its level over the window (dynamicsDraw.ts sparkPlaces: the strip laid under the
 *  drawing), stepped in ink at the stock's width, its range at the left and its value now at the right in 11 px; a
 *  stock with nothing read says so, muted. The strip's head, at its left, says what it is. */
function LevelSparks({ lay, byId }: { lay: Layout; byId: Record<string, any> }) {
  const places = lay.children.filter((c) => c.id.startsWith("spark:"));
  if (!places.length) return null;
  const first = places.reduce((a, b) => (b.y < a.y || (b.y === a.y && b.x < a.x) ? b : a));
  return (
    <g className="sd-level-sparks">
      {first.x >= 110 && (
        <text x={first.x - 14} y={first.y + 10} textAnchor="end" className="sd-spark-head">
          <tspan x={first.x - 14}>each stock's level</tspan><tspan x={first.x - 14} dy={13}>over the window</tspan>
        </text>
      )}
      {places.map((p) => {
        const n = byId[p.id.slice("spark:".length)];
        if (!n) return null;
        const s = levelSpark(n.points, p.width, SPARK.H);
        const unit = (n.unit || "").trim();
        const said = s ? `${n.label}: its level from ${fmt(s.lo)} to ${fmt(s.hi)} over the window, ${fmt(s.last)}${unit ? ` ${unit}` : ""} now` : `${n.label}: no level read in the window`;
        return (
          <g key={p.id} className="sd-level-spark" data-spark={n.id} transform={`translate(${p.x},${p.y})`} role="img" aria-label={said}>
            <title>{said}</title>
            {s ? (
              <>
                <line className="sd-spark-base" x1={0} x2={p.width} y1={SPARK.H} y2={SPARK.H} />
                <path className="sd-spark-line" d={s.d} />
                <text x={0} y={SPARK.H + 12} className="sd-spark-scale">{s.lo === s.hi ? fmt(s.lo) : `${fmt(s.lo)}–${fmt(s.hi)}`}</text>
                <text x={p.width} y={SPARK.H + 12} textAnchor="end" className="sd-spark-scale">{fmt(s.last)} now</text>
              </>
            ) : <text x={0} y={SPARK.H / 2 + 4} className="sd-spark-scale">no level read yet</text>}
          </g>
        );
      })}
    </g>
  );
}

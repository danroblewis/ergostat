import type { ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { dur } from "../../lib/format";
import { agentHref, goalHref, itemHref } from "../../lib/hrefs";
import { arrowHead, edgePoints, roundedPath } from "./geom";
import { bdCaption, endValue, rowNum, sensorLines, sigValue, UPKEEP, type Layout } from "./layout";
import { idle, type Acts } from "./Dynamics";

/* The Blocks view: the control system as a block diagram (blocks.js's bdNode, simplified: no fractions, sketches,
   mux bars' counts or frames around each system). */

function Sym({ fn, x, y, anchor = "middle", size = 13 }: { fn: any; x: number; y: number; anchor?: "start" | "middle" | "end"; size?: number }) {
  return (
    <text x={x} y={y} className="bd-sym" textAnchor={anchor} fontSize={size}>
      {fn?.sym && <tspan className={(fn.named ? "bd-sysname" : "bd-mi") + (fn.bold ? " bd-bold" : "")}>{fn.sym}</tspan>}
      {fn?.sub && <tspan className="bd-subs" baselineShift="sub" fontSize={size * 0.74}>{fn.sub}</tspan>}
      {fn?.arg && <>(<tspan className="bd-mi">{fn.arg}</tspan>)</>}
    </text>
  );
}

/** An alarm raised: its mark, linked to its raising's object (ergostat.alarm/BLOCK/ID) when the snapshot names it. */
function AlarmMark({ n }: { n: any }) {
  const navigate = useNavigate();
  const mark = <text x={0} y={-5} className="bd-note bd-alarm s-off">alarm {n.alarm}</text>;
  if (!n.alarm_item) return mark;
  const to = itemHref(n.alarm_item);
  return (
    <a href={to} data-alarm-item={n.alarm_item} onClick={(e) => { e.preventDefault(); e.stopPropagation(); navigate(to); }}
       onMouseDown={(e) => e.stopPropagation()}>{mark}</a>
  );
}

function BlockBody({ n, w, h, val }: { n: any; w: number; h: number; val?: { text: string; title: string } | null }) {
  const fn = n.fn || {};
  if (n.role === "sensor" || n.role === "collector") {
    const reads = sensorLines(n);    // wrapped as bdSize sized it: a box near a golden rectangle
    return (
      <g>
        <rect className="hit bd-line bd-fill" width={w} height={h} />
        <text x={w / 2} y={20} className={n.role === "collector" ? "bd-name" : "bd-expr"} textAnchor="middle">{fn.head || fn.sym || n.label}</text>
        {reads.map((l, i) => <text key={i} x={w / 2} y={36 + i * 13} className="bd-note" textAnchor="middle">{l}</text>)}
      </g>
    );
  }
  if (n.kind === "sum") return <circle className="hit bd-line bd-fill" cx={w / 2} cy={h / 2} r={w / 2} />;
  if (n.kind === "mux" || n.kind === "demux") return <rect className="hit bd-bar" width={w} height={h} />;
  if (n.kind === "input" || n.kind === "output") {
    const inp = n.kind === "input";
    // (with values: a disturbance's input or an output its wire's value under its symbol, its room laid: n.valued)
    const value = fn.value || (val ? val.text : null);
    return (
      <g>
        <rect className="hit bd-ghost" width={w} height={h} />
        {/* with its value: the name above the wire (at the middle), the value under it */}
        <Sym fn={fn} x={inp ? w - 4 : 4} y={fn.value || n.valued ? h / 2 - 7 : h / 2 + 4} anchor={inp ? "end" : "start"} />
        {value && <text x={inp ? w - 4 : 4} y={h / 2 + 15} className={`bd-note${fn.value ? "" : " bd-val"}`} data-sig-value={fn.value ? undefined : symOf(fn)}
          textAnchor={inp ? "end" : "start"}>{!fn.value && val && <title>{val.title}</title>}{value}</text>}
      </g>
    );
  }
  if (n.kind === "port") {
    return <g><rect className="hit bd-line bd-fill" width={w} height={h} rx={h / 2} /><Sym fn={fn} x={w / 2} y={h / 2 + 4} size={12} /></g>;
  }
  const said = n.role === "subsystem" && n.inside ? 16 : 0;
  const cap = bdCaption(n), band = cap ? 12 : 0, bh = h - band - (n.upkeep ? 16 : 0) - said;
  return (
    <g>
      <rect className="hit bd-line bd-fill" width={w} height={h} strokeDasharray={n.upkeep ? "6 4" : undefined} />
      {cap && <text x={5} y={13} className="bd-note bd-tier" data-tier={n.tier || ""}>{cap}</text>}
      <g transform={band ? `translate(0,${band})` : undefined}>
        {fn.name
          ? <text x={w / 2} y={bh / 2 + 4} className="bd-name bd-main" textAnchor="middle">{fn.name}</text>
          : <>
              <Sym fn={fn} x={w / 2} y={fn.expr ? bh / 2 - 4 : bh / 2 + 5} />
              {fn.expr && <text x={w / 2} y={bh / 2 + 16} className="bd-note" textAnchor="middle">{fn.expr}</text>}
              {n.role === "subsystem" && n.size && <text x={w / 2} y={bh / 2 + 18} className="bd-note" textAnchor="middle">{n.size}</text>}
            </>}
      </g>
      {said > 0 && <text x={w / 2} y={h - 8 - (n.upkeep ? 16 : 0)} className="bd-note sys-inside" textAnchor="middle">{n.inside}</text>}
      {n.upkeep && <text x={w / 2} y={h - 8} className="bd-note sys-upkeep" textAnchor="middle">{UPKEEP}</text>}
      {(n.identified || n.declared) && <text x={w} y={-5} className="bd-note bd-ident" textAnchor="end">{n.identified ? "identified" : n.declared}</text>}
      {n.alarm && <AlarmMark n={n} />}
    </g>
  );
}

/** A summing junction's sign on a wire into it (+ or −), as a textbook draws it: beside the arrow head, on the side
 *  away from the wire's turn. */
function SumSign({ pts, sign }: { pts: { x: number; y: number }[]; sign: string }) {
  const b = pts[pts.length - 1], a = pts[pts.length - 2];
  const len = Math.hypot(b.x - a.x, b.y - a.y) || 1, dx = (b.x - a.x) / len, dy = (b.y - a.y) / len;
  const c = pts[pts.length - 3];                 // where the wire came from before its last turn: the sign on the other side
  const side = c && ((c.x - a.x) * -dy + (c.y - a.y) * dx) > 0 ? -1 : 1;
  const x = b.x - dx * 14 - dy * 9 * side, y = b.y - dy * 14 + dx * 9 * side + 4;
  return <text x={x} y={y} textAnchor="middle" className="lr-sign bd-sum-sign" data-sign={sign}>{sign === "-" ? "−" : sign}</text>;
}

const symOf = (s: any) => `${s?.sym || ""}${s?.sub ? `_${s.sub}` : ""}`;

/** With values on, a part where nothing moved in the window (the server's `active`) is drawn in the muted grey, in
 *  place (`idle`); off, the drawing is the textbook one alone. */
export function BlocksDrawing({ g, lay, acts, values = false, mark }: { g: any; lay: Layout; acts: Acts; values?: boolean;
  /** the panel's `mark` (RowDraw): each loop's step drawn on its block, as a loop row draws it (stopsOf) */
  mark?: RowDraw["mark"] }) {
  const byId: Record<string, any> = Object.fromEntries(g.nodes.map((n: any) => [n.id, n]));
  const stops = stopsOf(g.rows, mark);
  const edgeById: Record<string, any> = Object.fromEntries(g.edges.map((e: any) => [e.id, e]));
  return (
    <>
      <g>
        {lay.edges.map((le) => {
          const e = edgeById[le.id], pts = edgePoints(le);
          if (!e || pts.length < 2) return null;
          const sig = e.signal || {}, lb = le.labels?.[0];
          // its signal named once, where the layout made room for it (bdNamedWires: not on a branch named elsewhere);
          // with values, its value now under the symbol, in the room the layout left for it
          const at = lb ? { x: lb.x + lb.width / 2, y: lb.y + (values ? 12 : lb.height - 4) } : null;
          const val = values && at ? sigValue(sig) : null;
          return (
            <g key={le.id} className={`edge bd-edge${values && idle(e) ? " idle" : ""}`} data-id={e.id} data-nodes={`${e.source} ${e.target}`}>
              <path d={roundedPath(pts, 4)} className="bd-wire" />
              <path d={arrowHead(pts, 8)} className="bd-head" />
              {e.sign && byId[e.target]?.kind === "sum" && <SumSign pts={pts} sign={e.sign} />}
              {at && (
                <text x={at.x} y={at.y} textAnchor="middle" className="bd-sym bd-signal" fontSize={12}>
                  <tspan className="bd-mi">{sig.sym}</tspan>
                  {sig.sub && <tspan className="bd-subs" baselineShift="sub" fontSize={9}>{sig.sub}</tspan>}
                </text>
              )}
              {val && at && <text x={at.x} y={at.y + 19} textAnchor="middle" className="bd-note bd-val" data-sig-value={symOf(sig)}>
                <title>{val.title}</title>{val.text}</text>}
              <path d={roundedPath(pts, 4)} className="edge-hit" />
            </g>
          );
        })}
      </g>
      <g>
        {lay.children.map((c) => {
          const n = byId[c.id];
          if (!n) return null;
          return (
            <g key={n.id} className={`node bd-node bd-${n.kind} bd-${n.role || n.kind}${acts.sel === n.id ? " sel" : ""}${values && idle(n) ? " idle" : ""}`}
              transform={`translate(${c.x},${c.y})`} data-id={n.id} onClick={() => acts.pick(n)}
              onDoubleClick={() => { if (n.role === "subsystem") acts.toggleSystem(n.system || n.label); }}>
              <title>{n.says || n.label}</title>
              <BlockBody n={values ? { ...n, valued: (n.kind === "input" && n.role !== "reference") || n.kind === "output" } : n}
                w={c.width} h={c.height} val={values ? endValue(g, n) : null} />
              {stops[n.id] && <text x={c.width / 2} y={c.height + 14} textAnchor="middle" data-stop={stops[n.id].tone || "step"}
                className={`bd-note bd-stop${stops[n.id].tone === "off" ? " s-off" : stops[n.id].tone === "warn" ? " s-warn" : ""}`}>{stops[n.id].says}</text>}
            </g>
          );
        })}
      </g>
    </>
  );
}

/** Each loop's step on the block it is at, for the whole diagram (several loops at once: `goals stuck | as control`,
 *  `loops through (…)`), as a loop row marks it: with `mark: {stops: off}` a stuck loop's stop in red with its word
 *  ("stops here: failed"), a quiet one's in amber, else the step with its word; `mark: true` the step alone. By the
 *  block's node (`blk:NAME`); a step at the sensor or the process is said in the loop's note (`notes: stuck`). */
export function stopsOf(rows: any[] | undefined, mark: RowDraw["mark"]): Record<string, { says: string; tone?: string | null }> {
  const out: Record<string, { says: string; tone?: string | null }> = {};
  if (!mark || !Array.isArray(rows)) return out;
  const stops = typeof mark === "object" && "stops" in mark;
  for (const r of rows) {
    const st = r?.step;
    if (!st?.part) continue;
    const id = `blk:${st.part}`;
    const said = stops && st.stuck ? { says: `stops here: ${st.word || "stops"}`, tone: st.tone || "off" }
      : st.says ? { says: String(st.says), tone: null } : null;
    if (said && (!out[id] || said.tone === "off")) out[id] = said;
  }
  return out;
}

/* ---- the Blocks diagram's `layout: row` (the component sheet K-Blocks; v2's Proposal 1): each goal's loop as one
   textbook row, r → Σ → controller → actuators → Σ ← d → process → y, the sensor H on the one return path below,
   drawn from the answer's `rows` (modelquery/control.py). Blocks are 56 × 44 with the function inside; the name and
   rung in a caption under the block, never inside it; signals short italic symbols with their values under the wire;
   the disturbance from above in the lighter line; every loop the same geometry. Status is weight and words, never
   colour: a block working now (`live`) or the loop's current step (`mark`) is drawn heavier, the step with its word.
   `compact`: the sums, the actuators and the stock, with r and y alone (no captions, no sensor box, no inner values). */

export type RowDraw = { values?: "live" | "none"; live?: boolean; mark?: boolean | { part: string; says?: string } | { stops: "off" };
  notes?: "stuck" | boolean };

const RB = { W: 56, H: 44, SLOT: 104, SUM: 24, Y: 96, LOW: 206 };
const RUNG: Record<string, string> = { ai: "AI", "narrow-ai": "narrow AI", person: "person", decision: "decision", program: "program", rule: "rule" };
const PER: Record<string, string> = { hour: "/h", minute: "/min", second: "/s", day: "/d" };

function rungWords(c: any): string {
  const r = RUNG[c.rung] || c.rung || "";
  const said = c.model ? `${r} (${c.model})` : c.implied ? `${r} (implied)` : r;
  const also = (c.also || []).map((x: any) => `${x.block} (${RUNG[x.rung] || x.rung})`);
  // actuators side by side, each moving its own valve (in parallel, not in series): said beside the one drawn
  const beside = (c.beside || []).map((x: any) => `${x.block} (${RUNG[x.rung] || x.rung})`);
  const with_ = beside.length ? `${said} ‖ ${beside.join(" ‖ ")}` : said;
  return also.length ? `${with_}, then ${also.join(", ")}` : with_;
}

export { rowNum };
const clock = (t: unknown) => (typeof t === "number" ? new Date(t * 1000).toTimeString().slice(0, 5) : "");

function Go({ to, children, className }: { to: string; children: ReactNode; className?: string }) {
  const navigate = useNavigate();
  return <a href={to} className={className} onClick={(e) => { e.preventDefault(); navigate(to); }}>{children}</a>;
}

function Wire({ pts, light, dashed, head = true }: { pts: [number, number][]; light?: boolean; dashed?: boolean; head?: boolean }) {
  const d = pts.map(([x, y], i) => `${i ? "L" : "M"} ${x} ${y}`).join(" ");
  const [x1, y1] = pts[pts.length - 2], [x2, y2] = pts[pts.length - 1];
  const a = Math.atan2(y2 - y1, x2 - x1), L = 7, s = 3.5;
  const p = (dx: number, dy: number) => `${x2 - L * Math.cos(a) + dx} ${y2 - L * Math.sin(a) + dy}`;
  const hd = `M ${x2} ${y2} L ${p(s * Math.sin(a), -s * Math.cos(a))} L ${p(-s * Math.sin(a), s * Math.cos(a))} Z`;
  return (
    <g className={`lr-wire${light ? " lr-light" : ""}`}>
      <path d={d} strokeDasharray={dashed ? "5 4" : undefined} />
      {head && <path d={hd} className="lr-head" />}
    </g>
  );
}

function Sig({ x, y, sym, sub, value, title, show }: { x: number; y: number; sym: string; sub?: string; value?: string; title?: string; show: boolean }) {
  return (
    <g className="lr-sig" data-sig={sym + (sub || "")}>
      {title && <title>{title}</title>}
      <text x={x} y={y} textAnchor="middle" className="lr-sym">{sym}{sub && <tspan baselineShift="sub" className="lr-subs">{sub}</tspan>}</text>
      {show && value != null && <text x={x} y={y + 34} textAnchor="middle" className="lr-val">{value}</text>}
    </g>
  );
}

function Box({ x, y, fn, heavy, dashed, part, cap, sub, word, tone, to, compact }: {
  x: number; y: number; fn: string; heavy?: boolean; dashed?: boolean; part: string; cap?: string; sub?: string;
  word?: string; tone?: string | null; to?: string | null; compact?: boolean }) {
  const cx = x + RB.W / 2;
  const f = fn === "1/s" ? <>1/<tspan className="lr-mi">s</tspan></> : fn;
  return (
    <g className={`lr-block${heavy ? " lr-heavy" : ""}${dashed ? " lr-open" : ""}`} data-part={part}>
      <rect x={x} y={y} width={RB.W} height={RB.H} strokeDasharray={dashed ? "5 4" : undefined} />
      {fn && <text x={cx} y={y + RB.H / 2 + 4} textAnchor="middle" className="lr-fn">{f}</text>}
      {!compact && cap && <text x={cx} y={y + RB.H + 18} textAnchor="middle" className="lr-cap">
        {to ? <Go to={to}><tspan className="lr-name">{cap}</tspan></Go> : <tspan className="lr-name">{cap}</tspan>}</text>}
      {!compact && sub && <text x={cx} y={y + RB.H + 32} textAnchor="middle" className="lr-cap">{sub}</text>}
      {word && <text x={cx} y={y + RB.H + (compact ? 18 : 48)} textAnchor="middle"
        className={`lr-word${tone === "off" ? " lr-off" : tone === "warn" ? " lr-warn" : ""}`} data-tone={tone || undefined}>{word}</text>}
    </g>
  );
}

/** One goal's loop, drawn as the row it is. */
export function LoopRow({ row, draw = {}, compact = false }: { row: any; draw?: RowDraw; compact?: boolean }) {
  const values = !compact && draw.values === "live";
  // `mark: {stops: off}` (the owner, 2026-11-30): the step where a stuck loop stops, its word for what stopped in red
  // ("failed"), a quiet step's in amber ("waiting for you"); only that one part, everything else ink (invariant 13)
  const stops = !!draw.mark && typeof draw.mark === "object" && "stops" in draw.mark;
  const mark: { part: string; says: string; tone?: string | null } | null = stops
    ? (row.step?.stuck ? { part: row.step.part, says: `stops here: ${row.step.word || "stops"}`, tone: row.step.tone || "off" } : row.step)
    : draw.mark === true ? row.step : draw.mark && typeof draw.mark === "object" ? { says: "", ...(draw.mark as { part: string; says?: string }) } : null;
  const marked = (part: string) => !!mark && mark.part === part;
  const tone = mark?.tone ?? null;
  const ctl = row.controller;
  const blocks: any[] = [ctl ? { ...ctl, kind: "block" } : { kind: "none" }, ...(row.chain || []).map((c: any) => ({ ...c, kind: "block" }))];
  if (row.valve?.drawn) blocks.push({ ...row.valve, kind: "valve" });
  const cx1 = 68, x0 = 144, n = blocks.length;
  const xl = x0 + (n - 1) * RB.SLOT + RB.W;           // the last actuator's right edge
  const cx2 = xl + 56 + RB.SUM / 2, xp = cx2 + RB.SUM / 2 + 48, xb = xp + RB.W + 40, xe = xp + RB.W + 100;
  const W = xe + 8, top = RB.Y - RB.H / 2, H = compact ? 168 : 272, low = compact ? 150 : RB.LOW;
  const xs = Math.round((cx1 + xb) / 2 - RB.W / 2);
  const y = row.y || {}, sen = row.sensor;
  const per = (p: string) => PER[p] || `/${p}`;
  // a time kept in hours said as the duration it is (38m beside r's ≤ 45m), y, yₘ and e alike; else its unit after it
  const timed = ["h", "hour", "hours", "hr", "hrs"].includes(String(y.unit || "").trim().toLowerCase());
  const unit = y.unit && y.unit !== "1" && !timed ? ` ${y.unit}` : "";
  const num = (v: unknown, signed = false) => (timed && typeof v === "number"
    ? (Math.abs(v) * 3600 < 0.5 ? "0" : `${v < 0 ? "−" : signed && v > 0 ? "+" : ""}${dur(Math.abs(v) * 3600)}`) : rowNum(v, signed));
  const dv = row.d ? (row.d.value == null ? "none yet" : `${rowNum(row.d.value, true)} ${per(row.d.per)}`) : "";
  const vv = row.v ? (row.v.value == null ? "none yet" : `${rowNum(row.v.value)} ${per(row.v.per)}`) : "";
  const sign = (s: number) => (s > 0 ? "+" : "−");
  // one sign convention (e = r − y, the feedback's minus on the first sum): a valve that lowers the stock enters the
  // stock's sum with −, so the controller that opens it as e falls below 0 is a negative gain, drawn −K (its function
  // with the sign before it); the loop's signs then multiply to −, balancing, as it is
  const negGain = !!row.v && row.v.sign < 0;
  const oneIn = !row.v && !row.d;                     // nothing but the controller's line into the stock: no sum there
  return (
    <svg className={`lr${compact ? " lr-compact" : ""}`} width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" data-goal={row.goal}
      aria-label={`The loop of ${row.goal}: ${row.keeps}${row.word && row.word !== "met" ? `, ${row.word}` : ""}`}>
      {/* r into the first sum, e to the controller */}
      <Wire pts={[[16, RB.Y], [cx1 - RB.SUM / 2, RB.Y]]} />
      <Sig x={24} y={RB.Y - 10} sym="r" value={row.r?.value} show title={`r, the setpoint: ${row.r?.value} (from the model)`} />
      <circle cx={cx1} cy={RB.Y} r={RB.SUM / 2} className="lr-sum" />
      {!compact && <text x={cx1 - 22} y={RB.Y - 8} className="lr-sign">+</text>}
      {!compact && <text x={cx1 + 7} y={RB.Y + 28} className="lr-sign">−</text>}
      <Wire pts={[[cx1 + RB.SUM / 2, RB.Y], [x0, RB.Y]]} />
      {!compact && <Sig x={112} y={RB.Y - 10} sym="e" value={num(row.e?.value)} show={values} title={`e = r − y: ${num(row.e?.value)}${unit}`} />}
      {/* the controller and the actuators, a slot each */}
      {blocks.map((b, i) => {
        const x = x0 + i * RB.SLOT, last = i === n - 1;
        const next = last ? cx2 - RB.SUM / 2 : x0 + (i + 1) * RB.SLOT;
        const wire = <Wire pts={[[x + RB.W, RB.Y], [next, RB.Y]]} dashed={b.kind === "none"} />;
        const after = (sym: string, value: string, title: string) =>
          !compact && <Sig x={x + RB.W + (last ? 28 : 24)} y={RB.Y - 10} sym={sym} value={value} show={values} title={title} />;
        if (b.kind === "none") return (
          <g key={i}>
            <Box x={x} y={top} fn="" dashed part="controller" cap="nothing acts for it" compact={compact} />
            {wire}
            {after("u", "none", "u: nothing acts for it, so nothing is moved")}
          </g>
        );
        const part = b.kind === "valve" ? "valve" : b.block;
        const word = marked(part) ? mark!.says : b.role === "valve" && marked("valve") ? mark!.says : undefined;
        return (
          <g key={i}>
            <Box x={x} y={top} fn={negGain && i === 0 && b.kind !== "valve" && b.fn ? `−${b.fn}` : b.fn} heavy={marked(part) || !!word || (!!draw.live && b.running)} part={part}
              cap={b.kind === "valve" ? b.flow : b.block} sub={b.kind === "valve" ? (b.block ? `valve, by ${b.block}` : "valve") : rungWords(b)}
              word={word} tone={word ? tone : null} to={b.kind === "valve" ? null : agentHref(b.block)} compact={compact} />
            {wire}
            {i === 0 && !last && after("u", row.u?.value, `u, the controller's output: ${row.u?.value}`)}
            {last && row.v && after("v", vv, `v, ${row.valve?.flow}: ${vv}`)}
          </g>
        );
      })}
      {/* the stock's sum: v from the left, d from above in the lighter line */}
      {oneIn ? <Wire pts={[[cx2 - RB.SUM / 2, RB.Y], [cx2 + RB.SUM / 2, RB.Y]]} head={false} />
        : <circle cx={cx2} cy={RB.Y} r={RB.SUM / 2} className="lr-sum" />}
      {!compact && row.v && <text x={cx2 - 24} y={RB.Y - 8} className="lr-sign">{sign(row.v.sign)}</text>}
      {!compact && row.d && (
        <g className="lr-dist" data-sig="d">
          <title>{`d, what no valve controls (${row.d.names.join(", ")}): ${dv}`}</title>
          <Wire pts={[[cx2, 26], [cx2, RB.Y - RB.SUM / 2]]} light />
          <text x={cx2 + 8} y={RB.Y - 20} className="lr-sign">{row.d.signs.every((x: number) => x < 0) ? "−" : row.d.signs.every((x: number) => x > 0) ? "+" : "±"}</text>
          <text x={cx2 - 12} y={48} textAnchor="middle" className="lr-sym lr-light">d</text>
          <text x={cx2 + 12} y={14} className="lr-val">{row.d.names.join(", ")}</text>
          {values && <text x={cx2 + 12} y={30} className="lr-val">{dv}</text>}
        </g>
      )}
      <Wire pts={[[cx2 + RB.SUM / 2, RB.Y], [xp, RB.Y]]} />
      <Box x={xp} y={top} fn={row.process?.fn || "P"} part="process" heavy={marked("process")} word={marked("process") ? mark!.says : undefined}
        tone={marked("process") ? tone : null}
        cap={row.process?.name} sub={row.process?.fn === "P" && !row.process?.identified ? "P, not identified" : row.process?.says}
        to={null} compact={compact} />
      {/* y out, and back along the one return path through the sensor */}
      <Wire pts={[[xp + RB.W, RB.Y], [xe, RB.Y]]} />
      <Sig x={xb + 30} y={RB.Y - 10} sym="y" value={`${num(y.value)}${y.value != null ? unit : ""}`} show={values || compact}
        title={`y, ${y.part}: ${num(y.value)}${unit}`} />
      <circle cx={xb} cy={RB.Y} r={3} className="lr-dot" />
      {compact || !sen ? (
        <Wire pts={[[xb, RB.Y], [xb, low], [cx1, low], [cx1, RB.Y + RB.SUM / 2]]} />
      ) : (
        <>
          <Wire pts={[[xb, RB.Y], [xb, low], [xs + RB.W, low]]} />
          <Box x={xs} y={low - RB.H / 2} fn={sen.fn} part="sensor" heavy={marked("sensor")} word={marked("sensor") ? mark!.says : undefined}
            tone={marked("sensor") ? tone : null}
            cap={sen.name} sub={[sen.rung, sen.every].filter(Boolean).join(", ")} to={null} />
          <Wire pts={[[xs, low], [cx1, low], [cx1, RB.Y + RB.SUM / 2]]} />
          <Sig x={Math.round((cx1 + xs) / 2)} y={low - 8} sym="y" sub="m" show={values}
            value={row.ym?.value == null ? "none yet" : `${num(row.ym.value)} at ${clock(row.ym.at)}`}
            title={`yₘ, the sensor's reading: ${num(row.ym?.value)}${unit}${row.ym?.at ? `, read ${clock(row.ym.at)}` : ""}`} />
        </>
      )}
    </svg>
  );
}

/** Each loop not met, a line: where it is stuck or what it is doing (a row's `notes`, under the whole diagram). */
export function LoopNotes({ rows }: { rows: any[] }) {
  const said = rows.filter((r) => r.word && r.word !== "met" && (r.step?.line || r.why));
  if (!said.length) return null;
  return (
    <div className="lr-notes">
      {said.map((r) => (
        <p key={r.goal} className="lr-note" data-goal={r.goal}><Go to={goalHref(r.goal)}>{r.goal}</Go>{" "}
          {r.word === "stuck" ? <span className="s-stuck">Stuck</span> : r.word === "correcting" ? "Correcting" : "Not measurable yet"}: {r.step?.line || r.why}</p>))}
    </div>
  );
}

/** Every loop of the answer, one row each, with its head line (its name, its word unless met, what it keeps) and,
 *  with `notes`, one line under it: where it is stuck, or what it is doing. */
export function LoopRows({ rows, draw = {}, compact = false, system = "" }: { rows: any[]; draw?: RowDraw; compact?: boolean; system?: string }) {
  if (!rows.length) return <p className="muted small lr-empty">No loop yet: {system || "this system"} has no goal written.</p>;
  return (
    <div className="lr-rows">
      {rows.map((r) => (
        <figure key={r.goal} className="lr-loop" data-goal={r.goal} data-word={r.word}>
          {!compact && (
            <figcaption className="lr-headline">
              <Go to={goalHref(r.goal)}>{r.goal}</Go>
              {r.word && r.word !== "met" && <span className={r.word === "stuck" ? "s-stuck" : undefined}>{r.word}</span>}
              <span className="muted">{r.keeps}</span>
            </figcaption>
          )}
          <div className="lr-scroll"><LoopRow row={r} draw={draw} compact={compact} /></div>
          {!compact && draw.notes && r.word !== "met" && (r.step?.line || r.why) &&
            <p className="lr-note">{r.word === "stuck" ? <span className="s-stuck">Stuck</span> : r.word === "correcting" ? "Correcting" : "Not measurable yet"}: {r.step?.line || r.why}</p>}
        </figure>
      ))}
    </div>
  );
}

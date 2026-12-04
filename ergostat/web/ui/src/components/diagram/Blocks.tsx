import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { dur } from "../../lib/format";
import { agentHref, goalHref, itemHref } from "../../lib/hrefs";
import { arrowHead, edgePoints, roundedPath, textWidth } from "./geom";
import { bdBlockMark, bdCaption, endValue, markLines, markRuns, markWidth, rowNum, runsWidth, sensorLines, sensorTW, sigValue, UPKEEP,
  type Layout } from "./layout";
import { idle, type Acts } from "./Dynamics";

/* The Blocks view: the control system as a block diagram (blocks.js's bdNode; its sketches, the samplers' switches and
   raised sub- and superscripts ported back, drawn from each part's mark: docs/bible/proposals/block-symbols.md). */

/* ---- a mark (marks.py), drawn: its maths tree as tspans, each run shifted by dy to its level (a saved SVG keeps dy in
   any viewer, where baseline-shift is not drawn by all), a hat as a path over its letter; its sketch on the lighter
   axes. One renderer for the whole view's boxes, the loop row's and Export SVG. */

/** One line of a maths tree, as one <text>. */
export function MathText({ math, x, y, size = 13, anchor = "middle", className = "bd-math" }: {
  math: any; x: number; y: number; size?: number; anchor?: "start" | "middle" | "end"; className?: string }) {
  const runs = markRuns(math);
  const ref = useRef<SVGTextElement>(null);
  const [hats, setHats] = useState<{ x: number; y: number; w: number }[]>([]);
  const hatted = runs.some((r) => r.hat);
  const key = JSON.stringify(math);
  useLayoutEffect(() => {                  // each hat over its letter, where the browser put the letter
    if (!hatted || !ref.current) { setHats([]); return; }
    const out: { x: number; y: number; w: number }[] = [];
    ref.current.querySelectorAll<SVGTSpanElement>("tspan[data-hat]").forEach((t) => {
      try {
        const b = t.getExtentOfChar(0);
        out.push({ x: b.x + b.width * 0.95, y: b.y + b.height * 0.1, w: Math.max(3.5, b.width * 0.8) });
      } catch { /* not laid out yet */ }
    });
    setHats(out);
  }, [key, x, y, size, hatted]);
  let at = 0;
  return (
    <g className="bd-mathg">
      <text ref={ref} x={x} y={y} fontSize={size} textAnchor={anchor} className={className} data-math={runs.map((r) => r.t).join("")}>
        {runs.map((r, i) => {
          const dy = (r.lvl - at) * size;
          at = r.lvl;
          return <tspan key={i} dy={dy ? +dy.toFixed(2) : undefined} fontSize={r.sc !== 1 ? +(size * r.sc).toFixed(2) : undefined}
            fontStyle={r.it ? "italic" : undefined} data-hat={r.hat ? "" : undefined}>{r.t}</tspan>;
        })}
      </text>
      {hats.map((h, i) => <path key={i} className="bd-hat" d={`M${h.x - h.w / 2},${h.y + h.w * 0.45} L${h.x},${h.y} L${h.x + h.w / 2},${h.y + h.w * 0.45}`} />)}
    </g>
  );
}

const SKETCH: Record<string, string> = {
  relay: "M2,18 H16 V5 H26 M8,18 V5 H16",                 // with hysteresis: the loop, up its right edge, down its left
  "ideal-relay": "M2,18 H14 V5 H26",                     // on and off at one threshold
  "ideal-relay-mirror": "M2,5 H14 V18 H26",              // on when met
  saturation: "M2,20 H8 L20,4 H26",
  zoh: "M2,20 H8 V15 H14 V9 H20 V5 H26",
  deadzone: "M2,22 L9,12 H19 L26,2",
};
/** A static nonlinearity as the textbooks sketch it (Å&M §3.1, Khalil §1.2), 28 × 24 at (x, y), scaled by ``k``. */
export function Sketch({ sketch, x, y, k = 1 }: { sketch: any; x: number; y: number; k?: number }) {
  const t = `translate(${x},${y})${k !== 1 ? ` scale(${k})` : ""}`;
  if (sketch === "impulses") return (     // an event rule: an impulse at each event, Σ δ(t − t_k)
    <g className="bd-sketch" transform={t} data-sketch="impulses">
      <path d="M0,22 H28" className="bd-axis" />
      {[5, 13, 23].map((a) => <g key={a}><path d={`M${a},22 V6`} className="bd-curve" /><path d={`M${a - 2.5},8 L${a},3 L${a + 2.5},8 Z`} className="bd-head-s" /></g>)}
    </g>);
  if (sketch === "cusum") return (        // a sum floored at 0, the threshold h dashed
    <g className="bd-sketch" transform={t} data-sketch="cusum">
      <path d="M0,22 H28 M2,0 V24" className="bd-axis" />
      <path d="M2,22 H8 L13,14 L15,19 L26,4" className="bd-curve" />
      <path d="M2,7 H28" className="bd-curve bd-dash" strokeDasharray="2 2" />
    </g>);
  const pts: number[][] | null = sketch && typeof sketch === "object" && Array.isArray(sketch.points) ? sketch.points : null;
  if (pts) {                              // a table: a polyline through its points, scaled to the box
    const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
    const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    const px = (v: number) => 3 + ((v - x0) / (x1 - x0 || 1)) * 22, py = (v: number) => 21 - ((v - y0) / (y1 - y0 || 1)) * 18;
    return (
      <g className="bd-sketch" transform={t} data-sketch="table">
        <path d="M0,22 H28 M2,0 V24" className="bd-axis" />
        <path d={pts.map((p, i) => `${i ? "L" : "M"}${px(p[0]).toFixed(1)},${py(p[1]).toFixed(1)}`).join(" ")} className="bd-curve" />
        {pts.length <= 8 && pts.map((p, i) => <circle key={i} cx={px(p[0])} cy={py(p[1])} r={1.3} className="bd-dot" />)}
      </g>);
  }
  return (
    <g className="bd-sketch" transform={t} data-sketch={String(sketch)}>
      <path d="M0,12 H28 M14,0 V24" className="bd-axis" />
      <path d={SKETCH[sketch] || "M2,20 C8,20 10,6 16,8 S22,4 26,3"} className="bd-curve" />
      {sketch === "relay" && <path d="M14.5,12 l1.5,-2.5 l1.5,2.5 M6.5,11 l1.5,2.5 l1.5,-2.5" className="bd-curve bd-arrow" />}
    </g>);
}

/** A sampler's switch (A/D), closed once every T: its blade, its two contacts, and under it T, an impulse train (on
 *  events), or its level (Δ = 2, ↑ 12). */
export function Switch({ x, y, label, impulses }: { x: number; y: number; label?: string | null; impulses?: boolean }) {
  return (
    <g className="bd-switch" transform={`translate(${x},${y})`} data-sketch="switch">
      <path className="bd-line" d="M0,0 H9 M27,0 H36 M9,0 L25,-9" />
      <circle className="bd-dot" cx={9} cy={0} r={1.8} /><circle className="bd-dot" cx={27} cy={0} r={1.8} />
      {impulses ? <path className="bd-line" d="M11,12 V6 M18,12 V6 M25,12 V6" />
        : label ? <text x={18} y={12} className="bd-note" textAnchor="middle">{label}</text> : null}
    </g>
  );
}

/** A block's mark in its box: the sketch or the maths (a fraction stacked, a two-line law on two lines), centred on
 *  (cx, cy); a mark wider than ``room`` falls back to f(·), its law on hover. Its height. */
export function Mark({ m, cx, cy, room, size = 13 }: { m: any; cx: number; cy: number; room: number; size?: number }) {
  if (!m) return null;
  if (!m.math && m.sketch) return <Sketch sketch={m.sketch} x={cx - 14} y={cy - 12} />;
  let { lines, bar } = markLines(m.math);
  let sz = size;
  while (sz > 10 && markWidth(m, sz) > room) sz -= 1;
  if (markWidth(m, sz) > room) { lines = [["mrow", ["mi", "f"], ["mo", "("], ["mo", "·"], ["mo", ")"]]]; bar = false; sz = size; }
  const lh = sz * 1.25, top = cy - ((lines.length - 1) * lh) / 2 + sz * 0.35;
  const bw = Math.max(...lines.map((l) => runsWidth(markRuns(l), sz))) + 4;
  return (
    <g className="bd-mark-math">
      {lines.map((l, i) => <MathText key={i} math={l} x={cx} y={top + i * lh + (bar ? (i ? 3 : -3) : 0)} size={sz} />)}
      {bar && <path className="bd-line" d={`M${cx - bw / 2},${cy} H${cx + bw / 2}`} />}
    </g>
  );
}

/** A resident's reset: an arrow up through its box's bottom edge (at its left, clear of the word and the caption), and
 *  x₀ at its top right (block-symbols 3.6). */
function Reset({ w, h, top = 0 }: { w: number; h: number; top?: number }) {
  return (
    <g className="bd-reset" data-reset="">
      <path className="bd-line" d={`M8,${h + 6} V${h - 4} M5,${h - 1} L8,${h - 4} L11,${h - 1}`} />
      <MathText math={["msub", ["mi", "x"], ["mn", "0"]]} x={w - 5} y={top + 13} size={11} anchor="end" />
    </g>
  );
}

/** The event a Blocks drawing says the marks it drew with (their keys, space-separated). */
export const MARKS_DRAWN = "ergostat:blocks-marks";

/** Where a mark came from and what it says, for its hover (invariant 11). */
export const markTitle = (m: any): string => m ? `${m.text}: ${m.said} (${m.source}${m.alt_text ? `; ${m.alt_text} in continuous time` : ""})` : "";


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

/** The name drawn in the box at small zoom, in place of the mark (identity before law: block-symbols section 4), as
 *  large as the box lets it be read: about 10 px on the screen, on two lines where it breaks. */
function ZoomName({ n, w, h, top, zoom }: { n: any; w: number; h: number; top: number; zoom: number }) {
  const name = String(n.label || "");
  const cut = name.length > 10 ? Math.max(name.lastIndexOf("-", Math.ceil(name.length / 2) + 2), 0) : 0;
  const lines = cut > 0 ? [name.slice(0, cut + 1), name.slice(cut + 1)] : [name];
  const long = Math.max(...lines.map((l) => l.length));
  const room = h - top - 6;
  const size = Math.max(9, Math.min(10 / Math.max(zoom, 0.05), (w - 10) / (long * 0.6), room / (lines.length * 1.15)));
  const y0 = top + room / 2 - ((lines.length - 1) * size * 1.15) / 2 + size * 0.35 + 3;
  return (
    <text className="bd-zname" x={w / 2} y={y0} fontSize={+size.toFixed(1)} textAnchor="middle">
      {lines.map((l, i) => <tspan key={i} x={w / 2} dy={i ? +(size * 1.15).toFixed(1) : undefined}>{l}</tspan>)}
    </text>
  );
}

function BlockBody({ n, w, h, val, zoom = 1 }: { n: any; w: number; h: number; val?: { text: string; title: string } | null; zoom?: number }) {
  const fn = n.fn || {};
  if (n.role === "sensor" || n.role === "collector") {
    const reads = sensorLines(n);    // wrapped as bdSize sized it: a box near a golden rectangle
    const m = n.role === "sensor" ? n.mark : null;
    // Franklin–Powell's sensor: H = 1; H(s) = e^(−sT) with a sampler's switch (muted when T is slight); H(s): avg τ;
    // a collector a sensor's instrument, drawn as one with its name (its mark a sensor's, never a controller's)
    return (
      <g data-mark={n.role === "collector" ? n.mark?.key : undefined} data-source={n.role === "collector" ? n.mark?.source : undefined}>
        <rect className="hit bd-line bd-fill" width={w} height={h} />
        {m?.math ? <>
            {m.sampled && <g className={m.slight ? "bd-slight" : undefined}><Switch x={6} y={16} /></g>}
            <g data-mark={m.key} data-source={m.source}><title>{markTitle(m)}</title>
              <MathText math={m.math} x={m.sampled ? (40 + w - sensorTW(m)) / 2 : w / 2} y={20} size={13} /></g>
            {m.sampled && m.T && <text x={w - 5} y={11} className="bd-note" textAnchor="end">T = {m.T}</text>}
          </>
          : <text x={w / 2} y={20} className={n.role === "collector" ? "bd-name" : "bd-expr"} textAnchor="middle">{fn.head || fn.sym || n.label}</text>}
        {reads.map((l, i) => <text key={i} x={w / 2} y={36 + i * 13} className="bd-note" textAnchor="middle">{l}</text>)}
      </g>
    );
  }
  if (n.role === "sampler" && n.mark?.sketch === "switch") {      // an event-based sampler: its switch, and on what
    return (
      <g data-mark={n.mark.key} data-source={n.mark.source}>
        <rect className="hit bd-line bd-fill" width={w} height={h} />
        <Switch x={w / 2 - 18} y={h / 2 - 2} label={n.mark.T} impulses={n.mark.impulses} />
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
  if (n.kind === "sampler") {                      // the sampler: a switch closed once every T (A/D), T under it
    return <g data-mark="sampler" data-source="structural"><rect className="hit bd-ghost" width={w} height={h} />
      <path className="bd-line" d={`M0,${h / 2} H9 M27,${h / 2} H${w}`} /><Switch x={0} y={h / 2} label="T" /></g>;
  }
  const said = n.role === "subsystem" && n.inside ? 16 : 0;
  const cap = bdCaption(n), band = cap ? 12 : 0, bh = h - band - (n.upkeep ? 16 : 0) - said;
  if (bdBlockMark(n)) {         // the mark on top, the function: word small beneath it; name · rung in the band above
    const m = n.mark, word = n.word as string | undefined;
    const mh = bh - (word ? 12 : 0) - (m.sketch === "cusum" ? 10 : 0);
    return (
      <g data-mark={m.key} data-mark-text={m.text} data-source={m.source}>
        <title>{`${n.says || n.label}\n${markTitle(m)}`}</title>
        <rect className="hit bd-line bd-fill" width={w} height={h} />
        {cap && <text x={5} y={13} className="bd-note bd-tier" data-tier={n.tier || ""}>{cap}</text>}
        <g className="bd-markg" transform={band ? `translate(0,${band})` : undefined}>
          <Mark m={m} cx={w / 2} cy={mh / 2 + 2} room={w - 12} />
          {m.sketch === "cusum" && <text x={w / 2} y={mh / 2 + 24} className="bd-note" textAnchor="middle">CUSUM</text>}
          {word && <text x={w / 2} y={bh - 6} className="bd-note bd-word" textAnchor="middle">{word}</text>}
        </g>
        {m.reset && <g className="bd-markg"><Reset w={w} h={h} top={band} /></g>}
        <ZoomName n={n} w={w} h={h} top={band} zoom={zoom} />
        {(m.above || n.identified || n.declared) && <text x={w} y={-5} className="bd-note bd-ident" textAnchor="end">
          <title>{m.said}</title>{m.above || (n.identified ? "identified" : n.declared)}</text>}
        {n.alarm && <AlarmMark n={n} />}
      </g>
    );
  }
  return (
    <g>
      <rect className="hit bd-line bd-fill" width={w} height={h} strokeDasharray={n.upkeep ? "6 4" : undefined} />
      {cap && <text x={5} y={13} className="bd-note bd-tier" data-tier={n.tier || ""}>{cap}</text>}
      <g transform={band ? `translate(0,${band})` : undefined}>
        {n.mark && n.role === "process"
          ? <g data-mark={n.mark.key} data-source={n.mark.source}><title>{markTitle(n.mark)}</title>
              <Sym fn={fn} x={w / 2} y={16} />
              <Mark m={n.mark} cx={w / 2} cy={bh / 2 + 10} room={w - 12} />
            </g>
          : fn.name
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
export function BlocksDrawing({ g, lay, acts, values = false, mark, zoom = 1 }: { g: any; lay: Layout; acts: Acts; values?: boolean;
  /** the canvas's scale: at small zoom a block's name is drawn in its box in place of its mark, sized to be read */
  zoom?: number;
  /** the panel's `mark` (RowDraw): each loop's step drawn on its block, as a loop row draws it (stopsOf) */
  mark?: RowDraw["mark"] }) {
  const byId: Record<string, any> = Object.fromEntries(g.nodes.map((n: any) => [n.id, n]));
  const stops = stopsOf(g.rows, mark);
  const keys = [...new Set<string>(g.nodes.map((n: any) => n.mark?.key).filter(Boolean))].sort().join(" ");
  useEffect(() => {          // the marks drawn, for a legend beside a drawing whose answer it does not hold (Attention.tsx)
    window.dispatchEvent(new CustomEvent(MARKS_DRAWN, { detail: keys }));
  }, [keys]);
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
                w={c.width} h={c.height} val={values ? endValue(g, n) : null} zoom={zoom} />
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

/** A click on a part of a loop design's row: the part chosen (a block's name, sensor, the stock). */
export type Pick = (part: string) => void;

export type RowDraw = { values?: "live" | "none"; live?: boolean; mark?: boolean | { part: string; says?: string } | { stops: "off" };
  notes?: "stuck" | boolean; empty?: string };

const RB = { W: 56, H: 44, SLOT: 104, SUM: 24, Y: 96, LOW: 206 };
const RUNG: Record<string, string> = { ai: "AI", "narrow-ai": "narrow AI", person: "person", decision: "decision", program: "program", rule: "rule" };
const PER: Record<string, string> = { hour: "/h", minute: "/min", second: "/s", day: "/d" };

function rungWords(c: any): string {
  const r = (RUNG[c.rung] || c.rung || "") + (c.mark?.key === "resident" ? ", resident" : "")
    + (c.mark?.key === "resident" && c.mark?.sessions ? `, ${c.mark.sessions}` : "");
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

/** A block's width in the row: 56, or as wide as its mark needs (up to 96: a law on one line, Kᵢz/(z − 1)). */
const boxW = (m: any, sign = false): number =>
  m?.math ? Math.min(96, Math.max(RB.W, Math.ceil(markWidth(m, 13) + (sign ? 10 : 0) + 12))) : RB.W;

function Box({ x, y, fn, mark: m, fword, sign, w = RB.W, heavy, dashed, part, cap, sub, word, tone, to, compact, pick, chosen }: {
  x: number; y: number; fn: string; heavy?: boolean; dashed?: boolean; part: string; cap?: string; sub?: string;
  /** a click on it (a loop design's: its part chosen, the next moves narrowed to it); chosen: drawn in the accent */
  pick?: Pick; chosen?: string | null;
  /** its mark (marks.py), on top; its function: word small beneath it; − before a linear mark (the row's sign) */
  mark?: any; fword?: string | null; sign?: boolean; w?: number;
  word?: string; tone?: string | null; to?: string | null; compact?: boolean }) {
  const cx = x + w / 2;
  const f = fn === "1/s" ? <>1/<tspan className="lr-mi">s</tspan></> : fn;
  const two = m?.math && markLines(m.math).lines.length > 1;
  const mh = fword ? RB.H - 12 : RB.H;
  const signed = sign && m?.linear && m.math && !two ? ["mrow", ["mo", "−"], m.math] : null;
  return (
    <g className={`lr-block${heavy ? " lr-heavy" : ""}${dashed ? " lr-open" : ""}${pick ? " lr-pickable" : ""}${chosen === part ? " lr-chosen" : ""}`} data-part={part}
      data-mark={m?.key} data-mark-text={m?.text} data-source={m?.source}
      onClick={pick ? () => pick(part) : undefined} role={pick ? "button" : undefined}
      aria-label={pick ? `${chosen === part ? "Let go of" : "Narrow the next moves to"} ${part}` : undefined}>
      {m && <title>{markTitle(m)}</title>}
      <rect x={x} y={y} width={w} height={RB.H} strokeDasharray={dashed ? "5 4" : undefined} />
      {m ? <>
          <g transform={m.sketch && !m.math && fword ? `translate(${cx},${y + mh / 2 + 2}) scale(0.8) translate(${-cx},${-(y + mh / 2 + 2)})` : undefined}>
            <Mark m={signed ? { ...m, math: signed } : m} cx={cx} cy={y + mh / 2 + (fword ? 2 : 0)} room={w - 6} size={two ? 11 : 13} />
          </g>
          {fword && <text x={cx} y={y + RB.H - 5} textAnchor="middle" className="lr-fword">{fword}</text>}
          {m.reset && <g transform={`translate(${x},${y})`}><Reset w={w} h={RB.H} /></g>}
        </>
        : fn && <text x={cx} y={y + RB.H / 2 + 4} textAnchor="middle" className="lr-fn">{f}</text>}
      {!compact && cap && <text x={cx} y={y + RB.H + 18} textAnchor="middle" className="lr-cap">
        {to ? <Go to={to}><tspan className="lr-name">{cap}</tspan></Go> : <tspan className="lr-name">{cap}</tspan>}</text>}
      {!compact && sub && <text x={cx} y={y + RB.H + 32} textAnchor="middle" className="lr-cap">{sub}</text>}
      {word && <text x={cx} y={y + RB.H + (compact ? 18 : 48)} textAnchor="middle"
        className={`lr-word${tone === "off" ? " lr-off" : tone === "warn" ? " lr-warn" : ""}`} data-tone={tone || undefined}>{word}</text>}
    </g>
  );
}

/** One goal's loop, drawn as the row it is. */
export function LoopRow({ row, draw = {}, compact = false, pick, chosen }: { row: any; draw?: RowDraw; compact?: boolean; pick?: Pick; chosen?: string | null }) {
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
  const blocks: any[] = [ctl ? { ...ctl, kind: "block" } : { kind: "none" }, ...(row.chain || []).map((c: any) => ({ ...c, kind: c.kind || "block" }))];
  if (row.valve?.drawn) blocks.push({ ...row.valve, kind: "valve" });
  const negGain = !!row.v && row.v.sign < 0;
  const cx1 = 68, x0 = 144, n = blocks.length;
  // each block as wide as its mark needs, a slot's gap (48) after it; − only before a linear gain (block-symbols 4)
  const ws = blocks.map((b, i) => (b.kind === "block" ? boxW(b.mark, negGain && i === 0) : b.kind === "sum" ? RB.SUM
    : b.kind === "inner" ? innerLayout(b).w : RB.W));
  // a loop design's row (loopdesign/drawing.py): a feedforward's block above its summer, the integral under the
  // controller, a second sensor's summer under the return path: room made for each
  const ffAt = blocks.findIndex((b) => b.kind === "sum" && b.ff);
  const intAt = row.integral ? blocks.findIndex((b) => b.kind === "sum" && b.below === "integral") : -1;
  const lift = !compact && ffAt >= 0 ? 76 : 0;
  const innerB = blocks.find((b) => b.kind === "inner");
  const under = compact ? 0 : Math.max(intAt >= 0 || innerB ? 88 : 0, innerB ? innerLayout(innerB).bottom + 40 + RB.H / 2 - RB.LOW : 0);
  const mixRoom = !compact && row.sensor?.mix ? 120 : 0;
  const xsAt = ws.map((_, i) => x0 + ws.slice(0, i).reduce((a, w) => a + w + RB.SLOT - RB.W, 0));
  const xl = xsAt[n - 1] + ws[n - 1];                 // the last actuator's right edge
  const pw = boxW(row.process?.mark);
  // other loops' valves are said left of the stock's sum, under the last actuator's caption's line: the sum moved right
  // as far as both need, so neither is drawn over the other or cut at the left edge
  const others: any[] = row.others || [];             // other loops' valves into the stock: inputs a valve controls, not d
  const lb = blocks[n - 1];
  const lastSub = lb.kind === "valve" ? (lb.block ? `valve, by ${lb.block}` : "valve") : lb.kind === "none" ? "nothing acts for it"
    : (lb.role === "valve" ? "valve, " : "") + rungWords(lb);
  const capRight = xsAt[n - 1] + ws[n - 1] / 2 + Math.max(textWidth(lastSub), textWidth(lb.kind === "valve" ? lb.flow : lb.block)) / 2;
  const othersW = others.length ? Math.max(textWidth(others.map((o) => o.flow).join(", ")),
    textWidth(`valves, by ${[...new Set(others.map((o) => o.block).filter(Boolean))].join(", ")}`)) : 0;
  const room = !compact && others.length ? Math.max(0, Math.ceil(capRight + 16 + othersW + 8 - (xl + 56 + RB.SUM / 2))) : 0;
  const cx2 = xl + 56 + room + RB.SUM / 2, xp = cx2 + RB.SUM / 2 + 48, xb = xp + pw + 40, xe = xp + pw + 100;
  const y = row.y || {}, sen = row.sensor;
  // (no sensor drawn on the return path, as an outer loop's after its frame: no box or caption under the line to room)
  const W = xe + 8, top = RB.Y - RB.H / 2, H = (compact ? 168 : 272) + lift + under + mixRoom - (!compact && !sen ? 48 : 0),
    low = (compact ? 150 : RB.LOW) + under;
  const xs = Math.round((cx1 + xb) / 2 - RB.W / 2);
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
  const oneIn = !row.v && !row.d && !others.length;                     // nothing but the controller's line into the stock: no sum there
  return (
    <svg className={`lr${compact ? " lr-compact" : ""}${row.design ? " lr-fit" : ""}`} width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" data-goal={row.goal}
      aria-label={`The loop of ${row.goal}: ${row.keeps}${row.word && row.word !== "met" ? `, ${row.word}` : ""}`}>
      <g transform={lift ? `translate(0,${lift})` : undefined}>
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
        const x = xsAt[i], bw = ws[i], last = i === n - 1;
        const next = last ? cx2 - RB.SUM / 2 : xsAt[i + 1];
        const wire = <Wire pts={[[x + bw, RB.Y], [next, RB.Y]]} dashed={b.kind === "none"} head={!(last && oneIn)} />;
        const after = (sym: string, value: string, title: string) =>
          !compact && <Sig x={x + bw + (last ? 28 : 24)} y={RB.Y - 10} sym={sym} value={value} show={values} title={title} />;
        if (b.kind === "none") return (
          <g key={i}>
            <Box x={x} y={top} fn="" dashed part="controller" cap="nothing acts for it" compact={compact} />
            {wire}
            {after("u", "none", "u: nothing acts for it, so nothing is moved")}
          </g>
        );
        if (b.kind === "sum") return (
          // a summer of the design (its integral's, its feedforward's): a circle with its signs, never a box
          <g key={i} data-part={b.block} className="lr-dsum">
            <title>{`${b.block}: a summer`}</title>
            <circle cx={x + RB.SUM / 2} cy={RB.Y} r={RB.SUM / 2} className="lr-sum" />
            {!compact && <text x={x - 10} y={RB.Y - 8} className="lr-sign">{b.signs?.[0] || "+"}</text>}
            {wire}
          </g>
        );
        if (b.kind === "inner") return (
          <g key={i}>
            <InnerLoop b={b} x={x} compact={compact} pick={pick} chosen={chosen} />
            {wire}
            {last && row.v && after("v", vv, `v, ${row.valve?.flow}: ${vv}`)}
          </g>
        );
        const part = b.kind === "valve" ? "valve" : b.block;
        const word = marked(part) ? mark!.says : b.role === "valve" && marked("valve") ? mark!.says : undefined;
        return (
          <g key={i}>
            <Box x={x} y={top} w={bw} mark={b.kind === "valve" ? undefined : b.mark} fword={b.kind === "valve" ? undefined : b.word}
              sign={negGain && i === 0 && b.kind !== "valve"}
              fn={b.mark && b.kind !== "valve" ? "" : negGain && i === 0 && b.kind !== "valve" && b.fn ? `−${b.fn}` : b.fn} heavy={marked(part) || !!word || (!!draw.live && b.running)} part={part}
              cap={b.kind === "valve" ? b.flow : b.block} sub={b.kind === "valve" ? (b.block ? `valve, by ${b.block}` : "valve") : (b.role === "valve" ? "valve, " : "") + rungWords(b)}
              word={word} tone={word ? tone : null} to={b.kind === "valve" || pick ? null : agentHref(b.block)} compact={compact}
              pick={b.kind === "valve" ? undefined : pick} chosen={chosen} />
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
        <g className={`lr-dist${pick ? " lr-pickable" : ""}${chosen === row.d.names[0] ? " lr-chosen" : ""}`} data-sig="d"
          data-part={row.d.names[0]} onClick={pick ? () => pick(row.d.names[0]) : undefined} role={pick ? "button" : undefined}
          aria-label={pick ? `Narrow the next moves to ${row.d.names[0]}` : undefined}>
          <title>{`d, what no valve controls (${row.d.names.join(", ")}): ${dv}`}</title>
          <Wire pts={[[cx2, 26], [cx2, RB.Y - RB.SUM / 2]]} light />
          <text x={cx2 + 8} y={RB.Y - 20} className="lr-sign">{row.d.signs.every((x: number) => x < 0) ? "−" : row.d.signs.every((x: number) => x > 0) ? "+" : "±"}</text>
          <text x={cx2 - 12} y={48} textAnchor="middle" className="lr-sym lr-light">d</text>
          <text x={cx2 + 12} y={14} className="lr-val">{row.d.names.join(", ")}</text>
          {values && <text x={cx2 + 12} y={30} className="lr-val">{dv}</text>}
        </g>
      )}
      {!compact && others.length > 0 && (
        // (from below, in full ink: what another loop's valve moves into this stock, each with its sign; never d,
        //  which is what no valve controls: invariant 7)
        <g className="lr-others" data-sig="v-others">
          <title>{`other loops' valves into ${row.process?.name}: ${others.map((o) => `${o.flow}${o.block ? ` (by ${o.block})` : ""}`).join(", ")}`}</title>
          <Wire pts={[[cx2, 150], [cx2, RB.Y + RB.SUM / 2]]} />
          <text x={cx2 + 8} y={RB.Y + 26} className="lr-sign">{others.every((o) => o.sign < 0) ? "−" : others.every((o) => o.sign > 0) ? "+" : "±"}</text>
          <text x={cx2 - 8} y={150} textAnchor="end" className="lr-val">{others.map((o) => o.flow).join(", ")}</text>
          <text x={cx2 - 8} y={164} textAnchor="end" className="lr-val">{`valve${others.length > 1 ? "s" : ""}, by ${[...new Set(others.map((o) => o.block).filter(Boolean))].join(", ") || "another loop"}`}</text>
        </g>
      )}
      <Wire pts={[[cx2 + RB.SUM / 2, RB.Y], [xp, RB.Y]]} />
      <Box x={xp} y={top} w={pw} mark={row.process?.mark} fn={row.process?.fn || "P"} part="process" heavy={marked("process")} word={marked("process") ? mark!.says : undefined}
        tone={marked("process") ? tone : null}
        cap={row.process?.name} sub={row.process?.fn === "P" && !row.process?.identified ? "P, not identified" : row.process?.says}
        to={null} compact={compact} pick={pick ? () => pick(row.process?.name || "process") : undefined}
        chosen={chosen === row.process?.name ? "process" : null} />
      {/* y out, and back along the one return path through the sensor */}
      <Wire pts={[[xp + pw, RB.Y], [xe, RB.Y]]} />
      <Sig x={xb + 30} y={RB.Y - 10} sym="y" value={`${num(y.value)}${y.value != null ? unit : ""}`} show={values || compact}
        title={`y, ${y.part}: ${num(y.value)}${unit}`} />
      <circle cx={xb} cy={RB.Y} r={3} className="lr-dot" />
      {compact || !sen ? (
        <Wire pts={[[xb, RB.Y], [xb, low], [cx1, low], [cx1, RB.Y + RB.SUM / 2]]} />
      ) : (
        <>
          <Wire pts={[[xb, RB.Y], [xb, low], [xs + boxW(sen.mark), low]]} />
          <Box x={xs} y={low - RB.H / 2} w={boxW(sen.mark)} mark={sen.mark} fn={sen.fn} part="sensor" heavy={marked("sensor")} word={marked("sensor") ? mark!.says : undefined}
            tone={marked("sensor") ? tone : null}
            cap={sen.name} sub={[sen.rung, sen.every].filter(Boolean).join(", ")} to={null} pick={pick} chosen={chosen} />
          {sen.mix ? <MixedChain mixes={sen.mixes?.length ? sen.mixes : [sen.mix]} low={low} from={xs} to={cx1} up={RB.Y + RB.SUM / 2}
            pick={pick} chosen={chosen} />
            : <Wire pts={[[xs, low], [cx1, low], [cx1, RB.Y + RB.SUM / 2]]} />}
          <Sig x={sen.mix ? Math.round(cx1 + (xs - cx1) / (2 * ((sen.mixes?.length || 1) + 1))) : Math.round((cx1 + xs) / 2)} y={low - 8} sym="y" sub="m" show={values}
            value={row.ym?.value == null ? "none yet" : `${num(row.ym.value)} at ${clock(row.ym.at)}`}
            title={`yₘ, the sensor's reading: ${num(row.ym?.value)}${unit}${row.ym?.at ? `, read ${clock(row.ym.at)}` : ""}`} />
        </>
      )}
      {intAt >= 0 && (() => {
        // the integral as its own block: the error picked off before the controller, its output added by the summer
        const it = row.integral, wi = boxW(it.mark), iy = top + RB.H + 48, cy = iy + RB.H / 2, px = x0 - 16;
        const sx = xsAt[intAt] + RB.SUM / 2;
        return (
          <g className="lr-integral" data-part={it.block}>
            <circle cx={px} cy={RB.Y} r={3} className="lr-dot" />
            <Wire pts={[[px, RB.Y], [px, cy], [x0, cy]]} />
            <Box x={x0} y={iy} w={wi} mark={it.mark} fn="" part={it.block} cap={it.block} sub="integral action, rule" to={null}
              compact={compact} pick={pick} chosen={chosen} />
            <Wire pts={[[x0 + wi, cy], [sx, cy], [sx, RB.Y + RB.SUM / 2]]} />
            <text x={sx + 6} y={RB.Y + 28} className="lr-sign">+</text>
          </g>
        );
      })()}
      {ffAt >= 0 && (() => {
        // the feedforward: the measured disturbance through its gain, into the summer before the valve
        const ff = blocks[ffAt].ff, wf = boxW(ff.mark), sx = xsAt[ffAt] + RB.SUM / 2, fy = RB.Y - RB.SUM / 2 - 30 - RB.H, fx = sx - wf / 2;
        return (
          <g className="lr-ff" data-part={ff.block}>
            <Wire pts={[[fx - 120, fy + RB.H / 2], [fx, fy + RB.H / 2]]} light />
            <text x={fx - 120} y={fy + RB.H / 2 - 8} className="lr-val">{`${ff.from}, measured`}</text>
            <Box x={fx} y={fy} w={wf} mark={ff.mark} fn="" part={ff.block} to={null} compact pick={pick} chosen={chosen} />
            <text x={fx + wf + 8} y={fy + 16} className="lr-cap"><tspan className="lr-name">{ff.block}</tspan></text>
            <text x={fx + wf + 8} y={fy + 30} className="lr-cap">feedforward, rule</text>
            <Wire pts={[[sx, fy + RB.H], [sx, RB.Y - RB.SUM / 2]]} />
            <text x={sx + 6} y={RB.Y - 18} className="lr-sign">{blocks[ffAt].signs?.[1] || "+"}</text>
          </g>
        );
      })()}
      </g>
    </svg>
  );
}

/** Second sensors mixed on the return path, the first mixed (onto the stock's reading) nearest the sensor and the
 *  last nearest the first summer, each drawn by `Mixed`; the line from the last one up into the summer (`up`). */
function MixedChain({ mixes, low, from, to, up, pick, chosen }: { mixes: any[]; low: number; from: number; to: number; up: number;
  pick?: Pick; chosen?: string | null }) {
  const k = mixes.length;
  const at = mixes.map((_, i) => Math.round(to + ((from - to) * (k - i)) / (k + 1)));   // (mixes: outermost first)
  return (
    <g className="lr-mixes" data-mixes={k}>
      {[...mixes].reverse().map((m, j) => {
        const i = k - 1 - j;
        return <Mixed key={m.name} mix={m} x={at[i]} low={low} from={j === 0 ? from : at[i + 1] - hwOf(mixes[i + 1])}
          to={i === 0 ? to : null} up={up} pick={pick} chosen={chosen} />;
      })}
    </g>
  );
}

const hwOf = (mix: any) => (mix.fn === "sum" ? RB.SUM / 2 : 22);

/** A second sensor mixed on the return path: a summer with its signs (sum), else a small block saying how (mean, max,
 *  min); the second measurement from below. `to`: the first summer's x, the line turning up into it (null: the next
 *  mix's line goes on from here). */
function Mixed({ mix, x, low, from, to, up = RB.Y + RB.SUM / 2, pick, chosen }: { mix: any; x: number; low: number; from: number;
  to: number | null; up?: number; pick?: Pick; chosen?: string | null }) {
  const sum = mix.fn === "sum", hw = hwOf(mix);
  const k = mix.weight === 1 ? "1" : `${mix.weight} h`, sy = low + 44;
  return (
    <g className="lr-mix" data-part={mix.name}>
      <title>{`${mix.name}: ${mix.fn === "sum" ? `a summer, ${mix.sign === "-" ? "−" : "+"}${mix.weight} × ${mix.with}` : `the ${mix.fn} of the two`}`}</title>
      <Wire pts={[[from, low], [x + hw, low]]} />
      {sum ? <circle cx={x} cy={low} r={RB.SUM / 2} className="lr-sum" />
        : <g className="lr-block"><rect x={x - hw} y={low - 14} width={hw * 2} height={28} /><text x={x} y={low + 4} textAnchor="middle" className="lr-fn">{mix.fn}</text></g>}
      {sum && <text x={x + 14} y={low - 8} className="lr-sign">+</text>}
      {sum && <text x={x + 7} y={low + 28} className="lr-sign">{mix.sign === "-" ? "−" : "+"}</text>}
      {/* the second sensor: its own block (it reads the disturbance and weights it), from below */}
      <Box x={x - RB.W / 2} y={sy} fn={`× ${k}`} part={mix.with} cap={`${mix.with}, measured`} sub="second sensor" to={null}
        pick={pick} chosen={chosen} />
      <Wire pts={[[x, sy], [x, low + (sum ? RB.SUM / 2 : 14)]]} />
      {to != null && <Wire pts={[[x - hw, low], [to, low], [to, up]]} />}
    </g>
  );
}

/** A cascade's inner loop, where it sits in the outer row: its summer, its controller (its integral its own block
 *  under it, its Σ a circle), the blocks after it, its valve (and, when it keeps the stock, the stock's summer with d
 *  from above and the process 1/s), its own return through its sensor, in a dashed frame named by its goal. */
function innerLayout(b: any): any {
  const wc = boxW(b.controller?.mark), items = (b.between || []).map((x: any) => (x.kind === "sum" ? RB.SUM
    : x.kind === "inner" ? innerLayout(x).w : boxW(x.mark)));
  const nested = (b.between || []).filter((x: any) => x.kind === "inner").map((x: any) => innerLayout(x).bottom);
  const sumC = 52;
  let at = sumC + RB.SUM / 2 + 28;
  const ctl = at; at += wc + 28;
  const mids = items.map((w: number) => { const x = at; at += w + 28; return x; });
  const wv = b.through ? 0 : boxW(b.valve_mark);    // (through: its valve is the nested loop's, drawn there)
  const valve = at; at += wv;
  let dsC = 0, proc = 0;
  if (b.process) { at += 40; dsC = at + RB.SUM / 2; at += RB.SUM + 32; proc = at; at += boxW(b.process.mark); }
  const pick = at + 16;
  const top = RB.Y - RB.H / 2;
  const iy = b.integral ? top + RB.H + 44 : 0;
  const back = Math.max((b.integral ? iy + RB.H : top + RB.H) + 44, ...nested.map((n: number) => n + 34)) + RB.H / 2;
  const mixes = b.sensor?.mixes?.length || 0;       // (second sensors mixed inside the frame: their blocks under it)
  const bottom = back + RB.H / 2 + 40 + (mixes ? 92 : 0);
  return { w: Math.max(pick + 14, mixes ? sumC + (mixes + 1) * (RB.W + 36) + RB.W + 40 : 0), sumC, ctl, wc, mids, items, valve, wv, dsC, proc, pick, iy, back, bottom };
}

function InnerLoop({ b, x, compact, pick, chosen, depth = 0 }: { b: any; x: number; compact?: boolean; pick?: Pick; chosen?: string | null; depth?: number }) {
  const L = innerLayout(b), top = RB.Y - RB.H / 2, back = L.back, cs = x + L.sumC;
  const ctl = b.controller || {};
  const ends = [L.ctl + L.wc, ...L.mids.map((m: number, k: number) => m + L.items[k])];
  const intAt = (b.between || []).findIndex((it: any) => it.kind === "sum" && it.below === "integral");
  const sx = x + (L.mids.length ? L.mids[L.mids.length - 1] : 0);
  const mid = Math.round((cs + x + L.pick) / 2), sen = b.sensor || { name: b.measures, fn: "read" };
  const pr = b.process;
  return (
    <g className="lr-inner" data-goal={b.goal}>
      <rect x={x} y={top - 26 + 8 * depth} width={L.w} height={L.bottom - (top - 26 + 8 * depth)} className="lr-frame" />
      {!compact && <text x={x + 6} y={L.bottom + 16} className="lr-cap">inner loop: <tspan className="lr-name">{b.goal}</tspan></text>}
      <Wire pts={[[x, RB.Y], [cs - RB.SUM / 2, RB.Y]]} />
      {!compact && <text x={x + 8} y={RB.Y - 10} className="lr-sym">r<tspan baselineShift="sub" className="lr-subs">i</tspan></text>}
      {!compact && <text x={cs - 22} y={RB.Y - 14} className="lr-sign">+</text>}
      <circle cx={cs} cy={RB.Y} r={RB.SUM / 2} className="lr-sum" />
      {!compact && <text x={cs + 7} y={RB.Y + 28} className="lr-sign">−</text>}
      <Wire pts={[[cs + RB.SUM / 2, RB.Y], [x + L.ctl, RB.Y]]} />
      <Box x={x + L.ctl} y={top} w={L.wc} mark={ctl.mark} fn={ctl.fn || ""} part={ctl.block || "inner"} cap={ctl.block}
        sub={rungWords(ctl)} to={null} compact={compact} pick={pick} chosen={chosen} />
      {(b.between || []).map((blk: any, k: number) => {
        const m = x + L.mids[k], w = L.items[k];
        const wire = <Wire pts={[[x + ends[k], RB.Y], [m, RB.Y]]} />;
        if (blk.kind === "inner") return (
          <g key={k}>
            {wire}
            <InnerLoop b={blk} x={m} compact={compact} pick={pick} chosen={chosen} depth={depth + 1} />
          </g>
        );
        if (blk.kind === "sum") return (
          <g key={k} data-part={blk.block} className="lr-dsum">
            <title>{`${blk.block}: a summer`}</title>
            {wire}
            <circle cx={m + RB.SUM / 2} cy={RB.Y} r={RB.SUM / 2} className="lr-sum" />
            {!compact && <text x={m - 10} y={RB.Y - 8} className="lr-sign">+</text>}
            {blk.ff && <>
              <Wire pts={[[m + RB.SUM / 2, top - 40], [m + RB.SUM / 2, RB.Y - RB.SUM / 2]]} light />
              <text x={m + RB.SUM / 2 + 6} y={top - 30} className="lr-val">{`${blk.ff}, measured`}</text>
            </>}
          </g>
        );
        return (
          <g key={k}>
            {wire}
            <Box x={m} y={top} w={w} mark={blk.mark} fn={blk.fn || ""} part={blk.block} cap={blk.block} sub={rungWords(blk)}
              to={null} compact={compact} pick={pick} chosen={chosen} />
          </g>
        );
      })}
      {intAt >= 0 && b.integral && (() => {
        const it = b.integral, wi = boxW(it.mark), cy = L.iy + RB.H / 2, px = x + L.ctl - 14;
        const tx = x + L.mids[intAt] + RB.SUM / 2;
        return (
          <g className="lr-integral" data-part={it.block}>
            <circle cx={px} cy={RB.Y} r={3} className="lr-dot" />
            <Wire pts={[[px, RB.Y], [px, cy], [x + L.ctl, cy]]} />
            <Box x={x + L.ctl} y={L.iy} w={wi} mark={it.mark} fn="" part={it.block} cap={it.block} sub="integral action, rule"
              to={null} compact={compact} pick={pick} chosen={chosen} />
            <Wire pts={[[x + L.ctl + wi, cy], [tx, cy], [tx, RB.Y + RB.SUM / 2]]} />
            <text x={tx + 6} y={RB.Y + 28} className="lr-sign">+</text>
          </g>
        );
      })()}
      <Wire pts={[[x + ends[ends.length - 1], RB.Y], [x + L.valve, RB.Y]]} head={!b.through} />
      {!b.through && <Box x={x + L.valve} y={top} w={L.wv} mark={b.valve_mark} fword={b.valve_word} fn={b.valve_mark ? "" : b.valve_fn || "act"}
        part={b.valve || "valve"} cap={b.valve} sub={`valve, ${RUNG[b.valve_rung] || b.valve_rung || ""}`}
        to={null} compact={compact} pick={pick} chosen={chosen} />}
      {pr ? <>
        <Wire pts={[[x + L.valve + L.wv, RB.Y], [x + L.dsC - RB.SUM / 2, RB.Y]]} head={pr.d?.length > 0} />
        {!compact && pr.d?.length > 0 && <text x={x + L.dsC - 24} y={RB.Y - 8} className="lr-sign">{pr.v_sign > 0 ? "+" : "−"}</text>}
        {pr.d?.length > 0 ? <circle cx={x + L.dsC} cy={RB.Y} r={RB.SUM / 2} className="lr-sum" />
          : <Wire pts={[[x + L.dsC - RB.SUM / 2, RB.Y], [x + L.dsC + RB.SUM / 2, RB.Y]]} head={false} />}
        {!compact && pr.d?.length > 0 && (
          <g className={`lr-dist${pick ? " lr-pickable" : ""}${chosen === pr.d[0] ? " lr-chosen" : ""}`} data-sig="d" data-part={pr.d[0]}
            onClick={pick ? () => pick(pr.d[0]) : undefined} role={pick ? "button" : undefined}>
            <title>{`d, what no valve controls: ${pr.d.join(", ")}`}</title>
            <Wire pts={[[x + L.dsC, top - 56], [x + L.dsC, RB.Y - RB.SUM / 2]]} light />
            <text x={x + L.dsC + 8} y={RB.Y - 20} className="lr-sign">{pr.d_signs.every((v: number) => v < 0) ? "−" : "+"}</text>
            <text x={x + L.dsC - 12} y={top - 34} textAnchor="middle" className="lr-sym lr-light">d</text>
            <text x={x + L.dsC + 8} y={top - 50} className="lr-val">{pr.d.join(", ")}</text>
          </g>
        )}
        <Wire pts={[[x + L.dsC + RB.SUM / 2, RB.Y], [x + L.proc, RB.Y]]} />
        <Box x={x + L.proc} y={top} w={boxW(pr.mark)} mark={pr.mark} fn="1/s" part="process" cap={pr.name} sub={pr.says} to={null} compact={compact}
          pick={pick ? () => pick(pr.name) : undefined} chosen={chosen === pr.name ? "process" : null} />
        <Wire pts={[[x + L.proc + boxW(pr.mark), RB.Y], [x + L.w, RB.Y]]} head={false} />
      </> : <Wire pts={[[x + L.valve + L.wv, RB.Y], [x + L.w, RB.Y]]} head={false} />}
      <circle cx={x + L.pick} cy={RB.Y} r={3} className="lr-dot" />
      {sen.mixes?.length && !compact ? (() => {
        // its own second sensors, mixed on its return path inside the frame: the sensor near the pick-off, the
        // summers between it and the frame's first summer
        const sx = x + L.pick - 24 - RB.W;
        return <>
          <Wire pts={[[x + L.pick, RB.Y], [x + L.pick, back], [sx + RB.W, back]]} />
          <Box x={sx} y={back - RB.H / 2} fn={sen.fn || "read"} part={`sensor:${sen.name}`} cap={sen.name} sub="sensor"
            to={null} compact={compact} />
          <MixedChain mixes={sen.mixes} low={back} from={sx} to={cs} up={RB.Y + RB.SUM / 2} pick={pick} chosen={chosen} />
        </>;
      })() : <>
        <Wire pts={[[x + L.pick, RB.Y], [x + L.pick, back], [mid + RB.W / 2, back]]} />
        <Box x={mid - RB.W / 2} y={back - RB.H / 2} fn={sen.fn || "read"} part={`sensor:${sen.name}`} cap={sen.name} sub="sensor"
          to={null} compact={compact} />
        <Wire pts={[[mid - RB.W / 2, back], [cs, back], [cs, RB.Y + RB.SUM / 2]]} />
      </>}
    </g>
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
export function LoopRows({ rows, draw = {}, compact = false, system = "", pick, chosen }: { rows: any[]; draw?: RowDraw; compact?: boolean;
  system?: string; pick?: Pick; chosen?: string | null }) {
  if (!rows.length) return <p className="muted small lr-empty">{draw.empty || `No loop yet: ${system || "this system"} has no goal written.`}</p>;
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
          <div className="lr-scroll"><LoopRow row={r} draw={draw} compact={compact} pick={pick} chosen={chosen} /></div>
          {!compact && draw.notes && r.word !== "met" && (r.step?.line || r.why) &&
            <p className="lr-note">{r.word === "stuck" ? <span className="s-stuck">Stuck</span> : r.word === "correcting" ? "Correcting" : "Not measurable yet"}: {r.step?.line || r.why}</p>}
        </figure>
      ))}
    </div>
  );
}

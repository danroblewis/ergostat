import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useScheme } from "../theme";
import * as F from "./frame";
import { recording } from "../../../lib/layout/elements/canvas";
import type { Build, Built, Mark, Merged, Opts } from "./frame";

/* A drawn chart family on the page (ported from the 2026-11-22 page: plots-frame.js `create`, `view` and `legend`):
   a canvas that follows its box and a second canvas holding only the cursor, what the cursor is on read in the
   panel's head, and a legend beside the plot (each series a button that turns it off, and what each mark means).
   The family's build says how to paint and what the cursor reads; turning a series off rebuilds from the same
   answer. What was drawn, in numbers, is on the figure as data-model (tests/test_plot_forms.py reads it). */

function MarkSvg({ mark, colour }: { mark?: Mark; colour?: string }) {
  if (!mark) return null;
  const style = colour ? { color: colour } : undefined;
  let body: ReactNode = null;
  if ("line" in mark) body = <line x1={1} y1={5} x2={15} y2={5} stroke="currentColor" strokeWidth={mark.line.width ?? 1.5}
    strokeDasharray={mark.line.dash} opacity={mark.line.opacity} />;
  else if ("dot" in mark) body = <circle cx={8} cy={5} r={mark.dot.r ?? 3.5} stroke="currentColor" strokeWidth={1.5} fill={mark.dot.fill === false ? "none" : "currentColor"} />;
  else if ("path" in mark) body = <path d={mark.path} fill={mark.fill ? "currentColor" : "none"} stroke={mark.stroke || "currentColor"} strokeWidth={mark.width ?? 1.5} />;
  else if ("rect" in mark) body = <rect x={2} y={1} width={12} height={8} fill="none" stroke="currentColor" />;
  else if ("swatch" in mark) body = <rect x={4} y={1} width={8} height={8} fill={mark.swatch} />;
  return <svg className="plot-legend-mark" viewBox="0 0 16 10" aria-hidden="true" style={style}>{body}</svg>;
}

export function Legend({ built, onToggle }: { built: Built; onToggle?: (key: string) => void }) {
  const entries = built.entries || [], notes = built.notes || [];
  if (!entries.length && !notes.length) return null;
  const toggles = entries.length > 1 && onToggle;
  return (
    <div className="plot-legend">
      {entries.map((e) => {
        // its ink, never a hue: a band or bar its grey edged in a hairline, a line a sample in its tone and dash
        const swatch = e.area ? <i className="panel-swatch is-band" style={{ ["--swatch" as any]: e.area }} />
          : <svg className="plot-legend-mark" viewBox="0 0 16 10" aria-hidden="true"><line x1={1} y1={5} x2={15} y2={5} stroke={e.colour}
            strokeWidth={1.5} strokeDasharray={e.dash?.length ? e.dash.join(" ") : undefined} /></svg>;
        const body = <>{swatch}<span className="panel-series-name">{e.name}</span>{e.value && <span className="plot-legend-value">{e.value}</span>}</>;
        return toggles ? (
          <button key={e.key} type="button" className={`panel-series plot-legend-row${e.off ? " off" : ""}`} aria-pressed={!e.off}
            title={`${e.off ? "Show" : "Hide"} ${e.name}`} onClick={() => onToggle!(e.key)}>{body}</button>
        ) : <div key={e.key} className="plot-legend-row">{body}</div>;
      })}
      {notes.map((n, i) => (
        <div key={i} className="plot-legend-note"><MarkSvg mark={n.mark} colour={n.colour} /><span>{n.text}</span></div>
      ))}
    </div>
  );
}

const crisp = (v: number) => Math.round(v) + 0.5;

/** One family drawn from one answer: `build` (a family's), the merged answer and the panel's options and unit. */
export function FormView({ form, label, build, result, opts }: { form: string; label: string; build: Build; result: Merged; opts: Opts }) {
  const [off, setOff] = useState<Set<string>>(() => new Set());
  const [readout, setReadout] = useState("");
  const scheme = useScheme();
  const optsKey = JSON.stringify([opts.options, opts.config, opts.unit]);
  const built = useMemo(() => build(result, opts, off), [build, result, optsKey, off]); // eslint-disable-line react-hooks/exhaustive-deps
  const root = useRef<HTMLDivElement>(null), base = useRef<HTMLCanvasElement>(null), over = useRef<HTMLCanvasElement>(null);
  const size = useRef({ w: 0, h: 0 });
  const [paints, setPaints] = useState(0);
  const [model, setModel] = useState("{}");

  const redraw = () => {
    const { w, h } = size.current, c = base.current, o = over.current;
    if (!c || !o || !w || !h) return;
    const d = devicePixelRatio || 1;
    for (const x of [c, o]) { x.width = Math.round(w * d); x.height = Math.round(h * d); x.getContext("2d")!.setTransform(d, 0, 0, d, 0, 0); }
    // (painted through a recorder: each mark's box reported for the eye models, lib/layout/elements)
    built.paint(recording(c.getContext("2d")!, c, d), w, h);
    setPaints((n) => n + 1);
    try { setModel(JSON.stringify(built.model ?? {})); } catch { setModel("{}"); }
  };
  useEffect(redraw, [built, scheme]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const el = root.current;
    if (!el) return;
    const ro = new ResizeObserver(() => {
      const w = Math.floor(el.clientWidth), h = Math.floor(el.clientHeight);
      if (w === size.current.w && h === size.current.h) return;
      size.current = { w, h };
      redraw();
    });
    ro.observe(el);
    return () => ro.disconnect();
  }); // (each render: the observer reads the latest built)

  const clear = () => { const o = over.current; if (o) o.getContext("2d")!.clearRect(0, 0, size.current.w, size.current.h); };
  const move = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const o = over.current!;
    const r = o.getBoundingClientRect(), hit = built.pick?.(e.clientX - r.left, e.clientY - r.top);
    clear();
    if (!hit) { setReadout(""); return; }
    const ctx = o.getContext("2d")!;
    ctx.save();
    ctx.strokeStyle = F.ink("--muted"); ctx.lineWidth = 1; ctx.setLineDash([3, 3]);
    for (const [x0, y0, x1, y1] of hit.lines || []) F.line(ctx, crisp(x0), crisp(y0), crisp(x1), crisp(y1));
    ctx.setLineDash([]);
    for (const m of hit.marks || []) {
      ctx.beginPath(); ctx.arc(m.x, m.y, 4, 0, Math.PI * 2);
      ctx.fillStyle = F.ink("--bg"); ctx.fill();
      ctx.strokeStyle = m.colour || F.ink("--ink"); ctx.lineWidth = 2; ctx.stroke();
    }
    ctx.restore();
    setReadout(hit.text || "");
  };
  const toggle = (key: string) => setOff((s) => { const n = new Set(s); if (n.has(key)) n.delete(key); else n.add(key); return n; });

  return (
    <figure className={`plot-fig plot-form plot-${form}`} data-form={form} data-paints={paints} data-model={model} aria-label={label}>
      <p className="plot-readout muted small" aria-live="polite">{readout || " "}</p>
      <div className="plot-form-body">
        <div className="panel-plot"><div ref={root} className="plot-frame">
          <canvas ref={base} className="plot-base" role="img" aria-label={label} />
          <canvas ref={over} className="plot-cursor" aria-hidden="true" onPointerMove={move} onPointerLeave={() => { clear(); setReadout(""); }} />
        </div></div>
        <Legend built={built} onToggle={toggle} />
      </div>
    </figure>
  );
}

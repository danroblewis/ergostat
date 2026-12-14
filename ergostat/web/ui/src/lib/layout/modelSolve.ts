/* The page laid out by the constraint model on the server (ergostat/layout/z3page.py; POST /api/layout/solve), behind
   the switch `localStorage ergostat.solver.backend = "model"` (docs/solver/MODEL.md; the owner, 2026-12-06: a real
   constraint solver, not summed demerits).

   A solve may take minutes (the owner: up to 5 minutes is fine): the page asks once, draws the previous layout solved
   here (else today's quick one) and says so quietly, and draws the solved one when it arrives (the job asked again
   every two seconds). The server keeps what it solved for the same facts, so a second visit is at once.

   The model's placement becomes the page's Layout: each section's span and height class, its order (rows, then left to
   right; placed masonry by useMasonry from the drawn heights), the component that draws it
   (the solver's choice among the components that draw its answer) and that component's options; the sections it left
   out are left out (a count on the page); the why-not cores are the trace's conflicts. */

import { useEffect, useRef, useState } from "react";
import { apiGet, apiSend } from "../api";
import { GAPS, type Band, type Gap } from "./description";
import { familyOf } from "../pivot";
import type { Conflict, SolveTrace } from "./trace";

/** The constraint model lays the page out by default (the owner, 2026-12-07: "It still only shows me 2 panels", seeing
 *  the old solver's page); `ergostat.solver.backend` = "search" (or a prototype's "clingo", "z3") is the way back. */
export const modelBackend = (): boolean => {
  try { const v = localStorage.getItem("ergostat.solver.backend"); return !(v === "search" || v === "clingo" || v === "z3"); }
  catch { return true; }
};

/** How the model places the page: masonry (the default) or a stack of bands (ergostat/layout/bands.py;
 *  docs/solver/proposals/bands.md), switched by `localStorage ergostat.solver.layout = "bands"`, off until the owner
 *  decides. */
export const layoutSetting = (): "bands" | "masonry" => {
  try { return localStorage.getItem("ergostat.solver.layout") === "bands" ? "bands" : "masonry"; }
  catch { return "masonry"; }
};

/** The last layout the model solved for a page and band, fetched at once (stale while revalidating): drawn with the
 *  current answers until the page's own solve lands. */
export function useLastLayout(page: string | null, band: string | null): ModelResult | null {
  const [got, setGot] = useState<ModelResult | null>(null);
  useEffect(() => {
    if (!page || !band) return;
    let live = true;
    apiGet<{ status: string; layout?: ModelResult | null }>("layout/solve", { page, band, layout: layoutSetting() })
      .then((r) => { if (live && r.layout) setGot(r.layout); }).catch(() => undefined);
    return () => { live = false; };
  }, [page, band]);
  return got;
}

export interface ModelSection { key: string; title: string; kind: string; query: string; ask?: string; params?: Record<string, string>; section?: string; label?: string; materialization?: string;
  /** its configuration's draw options (a slice's events: compact, changes), as the page draws it: the vocabulary reads them */
  draw?: Record<string, unknown> }
export interface ModelInput { page: string; chrome?: number; layout?: "bands" | "masonry"; answers?: Record<string, unknown>; drew_nothing?: string[]; sections: ModelSection[]; params: Record<string, string>; band: Band; width: number; fold: number;
  drawn: Record<string, { w: number; h: number; rw: number; rh: number }> }

/** `height`: "fit" (as tall as it draws), the box or tall box, or a height in px within its rendering's range (a step
 *  the model chose, or grown by its packer into the space under it: z3page.py pack), the panel's height with its
 *  caption line */
export interface ModelPlaced { candidate: string; component: string; rid: string; form: string; height: string | number; x: number; y: number; w: number; h: number;
  grew?: number; grows_to?: number;
  span: number; top: boolean; data_ink: number; load: number; looks: number; conveys: string[]; options?: Record<string, unknown>;
  importance?: number; takeaways?: [string, number][]; about?: string[];
  /** its takeaway worth a caption: the most important it conveys of importance imp_page or more that a caption may
   *  say (takeaways.py captionable), none else */
  caption?: string | null }
export interface ModelResult {
  ok: boolean; why?: string; placed: Record<string, ModelPlaced>; order: string[]; left: string[]; load_first: number;
  conveyed: string[]; conveyed_first: string[]; aspiration: { page: number; first: number }; relaxed: string[];
  conflicts: Conflict[]; unconveyable: { takeaway: string; says: string; imp: number }[]; top_takeaway: string | null;
  families: Record<string, { on: boolean; says: string }>; thresholds: Record<string, number>; preferences_given_up?: string[];
  profile: { total: number; instance: number; why_not: number; preferences?: number; asked?: number; size: Record<string, number>;
    grounding: Record<string, number>; checks: { what: string; result: string; seconds: number }[] };
  hash: string;
  /** the first screen's holes as the packer measured them (columns x px; share: % of 12 x H1) and the level held */
  holes?: { holes?: number; share?: number; H1?: number; level?: number };
  /** how it was placed, and in bands its bands top to bottom: each band's type and sides, each side its columns (x, w)
   *  and its panels stacked (ergostat/layout/bands.py) */
  layout?: "bands" | "masonry";
  bands?: ModelBand[];
  /** the page review's findings (ergostat/layout/review.py) */
  review?: { check: string; severity: string; panel?: string; takeaway?: string; finding: string; because?: string }[];
}

export interface ModelBand { type: string; top: boolean; y: number; h: number; sides: { x: number; w: number; keys: string[] }[] }

type Reply = { status: "solved" | "solving" | "failed" | "unknown" | "superseded" | "unavailable"; job?: string; layout?: ModelResult; previous?: ModelResult | null; error?: string; seconds?: number };

/** The model's layout of `input` (null: not asked yet): the solved one, the previous one meanwhile, and whether it is
 *  being laid out. */
const sectionsOf = (x: ModelInput) => x.sections.map((s) => s.key).join("|");

export function useModelSolve(input: ModelInput | null): { result: ModelResult | null; previous: ModelResult | null; solving: boolean; error: string | null; since: number } {
  const [got, setGot] = useState<{ result: ModelResult | null; previous: ModelResult | null; solving: boolean; error: string | null; since: number }>(
    { result: null, previous: null, solving: false, error: null, since: 0 });
  const asked = useRef("");
  const sections = useRef("");
  // (what it is asked for, without the answers: their size is MBs, their keys and the sections say which they are)
  const sig = input ? JSON.stringify({ ...input, answers: Object.keys(input.answers || {}).length }) : "";
  useEffect(() => {
    if (!input || sig === asked.current) return;
    asked.current = sig;
    let live = true, timer = 0;
    const t0 = performance.now();
    // (the same sections asked again with a new fact, a rendering drawn with nothing: the layout drawn stays until
    // the new one comes; other sections: it goes)
    const same = sections.current === sectionsOf(input);
    sections.current = sectionsOf(input);
    setGot((g) => ({ ...g, result: same ? g.result : null, solving: true, error: null, since: t0 }));
    const settle = (r: Reply) => {
      if (!live) return;
      if (r.status === "solved" && r.layout) setGot((g) => ({ ...g, result: r.layout!, solving: false }));
      else if (r.status === "solving" && r.job) {
        if (r.previous) setGot((g) => ({ ...g, previous: r.previous! }));
        const job = r.job;
        timer = window.setTimeout(() => apiGet<Reply>("layout/solve", { job }).then(settle).catch(() => { timer = window.setTimeout(ask, 3000); }), 2000);
      } else if (r.status === "superseded" || r.status === "unknown") {
        timer = window.setTimeout(ask, 1000);   // (a newer solve of this page was asked, or the server restarted: ask again)
      } else setGot((g) => ({ ...g, solving: false, error: r.error || r.layout?.why || `the model's solve ${r.status}` }));
    };
    // (a server restarting a moment: asked again, the layout drawn kept, a few times before it is said)
    let tries = 0;
    const ask = () => apiSend<Reply>("layout/solve", input).then(settle).catch(fail);
    const fail = (e: unknown) => {
      if (!live) return;
      if (++tries < 6) { timer = window.setTimeout(ask, 3000); return; }
      setGot((g) => ({ ...g, solving: false, error: String((e as Error)?.message || e) }));
    };
    ask();
    return () => { live = false; window.clearTimeout(timer); };
  }, [sig]); // eslint-disable-line react-hooks/exhaustive-deps
  return got;
}

/** The model's placement as the page's Layout (what the slice view reads of it), with its why-nots as the trace's
 *  conflicts. */
export function layoutOf(r: ModelResult, keys: string[], band: Band, width: number, fold: number, titles: Record<string, string>) {
  const placed: Record<string, any> = {};
  r.order.forEach((k, i) => {
    const p = r.placed[k];
    // (a strip is the form the page draws when told so (fit "strip": a spans panel given a short height); the model's
    // strip of runs by block was drawn whole, 314 px where 55 were laid out)
    placed[k] = { id: k, row: i, col: p.x, span: p.span, px: 0, fit: p.form === "strip" ? "strip" : "whole", height: p.h, y: p.y,
      form: { id: p.form, heightClass: typeof p.height === "number" ? "px" : p.height === "fit" ? "fit" : p.height === "tall" ? "tall" : "box" },
      // (a chart family's canvas follows its box (charts/forms: xy, distribution, heatmap ...): on the slice's grid,
      // where a box is as tall as what is in it, it is the model's height, else it is drawn 16 px tall)
      modelH: typeof p.height === "number" ? p.height : familyOf(p.component) ? p.h : undefined,
      contribution: { value: 0 }, reason: p.conveys.join("; "), component: p.component,
      options: p.options ? Object.fromEntries(Object.entries(p.options).map(([o, v]) => [o, v ?? undefined])) : optionsOf(p.rid) };
  });
  // (what the model left out is left out: its why-not in the explain view, a count on the page; none folded)
  const folded: string[] = [];
  const gap: Gap = GAPS[band];
  const panels: SolveTrace["panels"] = {};
  r.order.forEach((k, i) => {
    const p = r.placed[k];
    panels[k] = { id: k, title: titles[k] || k, covers: (p.takeaways || p.conveys.map((w) => [w, 0] as [string, number])).map(([w, imp]) => `${w} (${imp})`),
      rank: i, row: i, col: p.x, span: p.span, fit: p.form,
      // (its worth in the explain view: the importance of the takeaways it conveys, never "required")
      without: null, value: p.importance ?? 0, low: false, later: null, earlier: null, resized: null,
      placedBy: [`${p.component} (${p.rid}), ${p.w}/12 x ${p.h} px${p.top ? ", on the first screen" : ""}`, `data-ink ${Math.round(p.data_ink * 100)}%`],
      note: p.conveys.slice(0, 4) };
  });
  // (what the page conveys, as the explain view's questions: each takeaway a placed panel conveys)
  const questions = r.order.flatMap((k) => r.placed[k].conveys.map((w) => ({ id: `${k}:${w}`, weight: 1, answering: [k], folded: [], words: w })));
  const conflicts: Conflict[] = [...r.conflicts, ...(r.review || []).map((f) => ({ ...(f.panel ? { panel: f.panel } : {}),
    what: `page review (${f.check}): ${f.finding}`, constraints: f.because ? [{ id: "because", says: f.because, kind: "fact" as const }] : [] }))];
  const trace: SolveTrace = { version: 1, account: "model", mode: "weighted", unit: "demerits", total: 0, terms: [], questions,
    candidates: keys.filter((k) => !placed[k]).map((k) => ({ id: k, title: titles[k] || k, kind: "", origin: "candidate", importance: 0, why: "",
      empty: false, decision: "folded", because: (r.conflicts.find((c) => c.panel === k)?.constraints || []).map((c) => c.id).join(", ") || "left out" })),
    panels, runnersUp: [], conflicts, rescored: true,
    search: { evaluated: 0, work: 0, ms: r.profile.total * 1000, winner: "model", exact: "finished", ended: "model", budget: 0, traceMs: 0 } } as unknown as SolveTrace;
  return { band, width, fold, order: r.order, rows: [], placed, links: [], gap, folded, terms: {}, said: {}, total: 0, satisfied: true,
    search: { evaluated: 0, work: Object.values(r.profile.size || {}).reduce((a, b) => a + (b || 0), 0), ms: r.profile.total * 1000, winner: "exact", exact: "finished", ended: "converged" },
    log: [], trace, ms: r.profile.total * 1000, model: r } as any;
}

/** A rendering id's options (generator.py `_rid`: `component[k=v,...]:form`), the height aside: the draw options the
 *  component is drawn with. */
export function optionsOf(rid: string): Record<string, unknown> {
  const m = /^[^[:]+\[([^\]]*)\]/.exec(rid);
  const out: Record<string, unknown> = {};
  for (const kv of (m?.[1] || "").split(",").filter(Boolean)) {
    const [k, v] = kv.split("=");
    if (k === "height") continue;
    out[k] = v === "true" ? true : v === "false" ? false : v === "none" ? undefined : /^\d+$/.test(v) ? Number(v) : v;
  }
  return out;
}

/** The model's places drawn (masonry: its x, its span, and what each panel rests on), in px from the drawn heights: a
 *  panel's top is under the drawn bottoms of the panels above it that it overlaps in x (the model's own stacking), so a
 *  panel drawn taller or shorter than its fact said never overlaps another (the difference is a residual, kept in
 *  `window.__ergostatLayout.residuals`). Imperative: the grid's children (`[data-key]`) are placed in its box. */
export function useMasonry(host: { current: HTMLElement | null }, placed: Record<string, ModelPlaced> | null, gap: Gap,
  drewNothing?: (keys: string[]) => void, bands: ModelBand[] | null = null) {
  useEffect(() => {
    const el = host.current;
    if (!el || !placed || typeof ResizeObserver === "undefined") return;
    const keys = Object.keys(placed).sort((a, b) => placed[a].y - placed[b].y || placed[a].x - placed[b].x);
    const child = (k: string) => el.querySelector<HTMLElement>(`:scope > [data-key="${CSS.escape(k)}"]`);
    const place = () => {
      const W = el.clientWidth;
      const col = (W + gap.column) / 12;
      const top: Record<string, number> = {}, drawnH: Record<string, number> = {};
      const residuals: Record<string, number> = {};
      let bottom = 0;
      // (in bands (ergostat/layout/bands.py): each band a row of the 12 columns, as tall as its taller side drawn; each
      // side's panels stacked in its columns; the next band under it. On a screen under 640 px a band's sides are
      // stacked too, its sidebar in the stack. The sections stay the grid's own children, placed here as masonry's
      // are: moved into a band's own element, React would make each anew and every panel ask its answer again)
      if (bands) {
        const one = W < 640;
        let y = 0;
        bands.forEach((b, n) => {
          let H = 0, yy = y;
          b.sides.forEach((sd, j) => {
            if (!one) yy = y;
            for (const k of sd.keys) {
              const s = child(k);
              if (!s || !placed[k]) continue;
              s.style.position = "absolute";
              s.style.left = one ? "0px" : `${Math.round(sd.x * col)}px`;
              s.style.width = one ? `${W}px` : `${Math.round(sd.w * col - gap.column)}px`;
              s.style.top = `${Math.round(yy)}px`;
              s.dataset.band = String(n);
              s.dataset.side = String(j);
              drawnH[k] = s.offsetHeight;
              residuals[k] = Math.round(drawnH[k] - placed[k].h);
              yy += drawnH[k] + gap.row;
            }
            H = Math.max(H, yy - y);
          });
          if (H > 0) { y += H; bottom = y - gap.row; }
        });
      }
      for (const k of bands ? [] : keys) {
        const s = child(k);
        if (!s) continue;
        const p = placed[k];
        let y = 0;
        for (const q of keys) {
          if (!(q in top)) continue;
          const o = placed[q];
          if (o.y + o.h <= p.y && o.x < p.x + p.w && p.x < o.x + o.w) y = Math.max(y, top[q] + drawnH[q] + gap.row);
        }
        s.style.position = "absolute";
        s.style.left = `${Math.round(p.x * col)}px`;
        s.style.width = `${Math.round(p.w * col - gap.column)}px`;
        s.style.top = `${Math.round(y)}px`;
        top[k] = y;
        drawnH[k] = s.offsetHeight;
        residuals[k] = Math.round(drawnH[k] - p.h);
        bottom = Math.max(bottom, y + drawnH[k]);
      }
      el.style.position = "relative";
      el.style.height = `${Math.ceil(bottom)}px`;
      const g = window as unknown as { __ergostatLayout?: Record<string, unknown> };
      if (g.__ergostatLayout) {
        g.__ergostatLayout.residuals = residuals;
        // (the page review's drawn checks: a panel drawn far from its height fact, or drawn with almost nothing in it,
        // is a fact that does not match its drawing: ergostat/layout/review.py's h, said here where it is measured)
        // (a section whose answer or drawing is still coming (its panel says Loading…, aria-busy; its section Asking…)
        // is not yet drawn: its height says nothing of its rendering, so neither a finding nor told back. On a busy
        // engine an answer takes longer than the 5 s below: c32 told the model two loading panels "drew nothing")
        const loading = new Set(keys.filter((k) => { const s = child(k); return !!s && !!s.querySelector("[aria-busy=true], .slice-asking"); }));
        g.__ergostatLayout.loading = [...loading];
        g.__ergostatLayout.drawnFindings = keys.filter((k) => k in residuals && drawnH[k] > 0 && !loading.has(k)).flatMap((k) => {
          const p = placed[k], r = residuals[k], d = drawnH[k];
          const out: { check: string; severity: string; panel: string; finding: string }[] = [];
          if (Math.abs(r) > Math.max(80, 0.4 * p.h)) out.push({ check: "h", severity: "medium", panel: k,
            finding: `${k} is drawn ${Math.round(d)} px tall where its facts said ${p.h} px (${r > 0 ? "+" : ""}${r})` });
          if (d < 0.5 * p.h && d < 120) out.push({ check: "c", severity: "high", panel: k,
            finding: `${k} is drawn ${Math.round(d)} px tall: almost nothing of its data is drawn` });
          return out;
        });
        // (a rendering drawn with almost nothing in it is a fact the model must have: told back, `KEY|RID`, and the
        // page solved again without it: the review's check c blocks it, it does not only say it)
        // (a section not drawn at all, 0 px (hidden, or not yet there), is not one drawn with nothing in it)
        const none = keys.filter((k) => k in residuals && drawnH[k] > 0 && !loading.has(k) && drawnH[k] < 0.5 * placed[k].h && drawnH[k] < 120);
        // (only once the page has settled: a drawing still being laid out is short for a moment)
        if (none.length && drewNothing && performance.now() - t0 > 5000) drewNothing(none.map((k) => `${k}|${placed[k].rid}`));
      }
    };
    const t0 = performance.now();
    const late = window.setTimeout(() => place(), 6000);
    const ro = new ResizeObserver(() => place());
    ro.observe(el);
    el.querySelectorAll(":scope > [data-key]").forEach((c) => ro.observe(c));
    place();
    return () => {
      ro.disconnect();
      window.clearTimeout(late);
      el.style.position = ""; el.style.height = "";
      el.querySelectorAll<HTMLElement>(":scope > [data-key]").forEach((c) => { c.style.position = ""; c.style.left = ""; c.style.width = ""; c.style.top = ""; delete c.dataset.band; delete c.dataset.side; });
    };
  }, [host, placed, gap, bands]); // eslint-disable-line react-hooks/exhaustive-deps
}

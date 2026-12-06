/* M4, reading and typography (ARCHITECTURE §4.3 M4 L1 and H2; reading.md §1–2; the proposal:
   docs/solver/proposals/m4-reading.md). Three terms over the words a page asks to be read:

   - m4.legibility (hard, cell): every run of text is big enough to read at the reader's distance. Its x-height in
     degrees gives a reading speed (MNREAD's shape: full speed above the critical print size, falling to nothing at
     the acuity limit), fitted on normal readers; a run read word by word (prose, a title, a note) is illegible below
     0.8 of full speed, a glanced label below half; prose wrapped to under 25 or over 100 characters a line is
     illegible too (reading.md L1).
   - m4.measure (C, cell): prose wrapped outside the comfortable 45–75 characters a line (Bringhurst; readers prefer it,
     though speed peaks near 95): a quadratic excess. Declared; no data ties it to understanding.
   - m4.text (F, page, per question): the fixations it takes to read the words of the panel that answers each
     question: its title as a scanning reader takes it (first pass), and the prose it shows as a reader who means to
     understand it (regressions included), each word by its length and whether it is a function word, a line's first
     word costing the return sweep's corrective look, all slowed by the run's speed factor. Fitted on the Provo Corpus
     (CC BY 4.0), checked on GECO.

   Pure, deterministic; the parameters are m4-params.json (with their datasets and licences). All ship `proposed`;
   the status files say which passed their component gate. */

import type { GeoPart, PageGeometry } from "../geometry";
import type { Term, TermInput } from "../registry";
import P from "./m4-params.json";

const FUNCTION = new Set<string>(P.words.function);
const LEG = P.legibility, MEAS = P.measure;
type WordParams = { a: number; b: number; f: number; c: number; d: number; cap: number; s: number };

/** Reading speed as a share of full speed (0..1) for text of `fontPx` at `degPerPx` (MNREAD-shaped, fitted). */
const SPEEDS = new Map<string, number>();
export function speedFactor(fontPx: number, degPerPx = 0.0213, readerScale = LEG.readerScale): number {
  const k = `${fontPx}|${degPerPx}|${readerScale}`;
  let v = SPEEDS.get(k);
  if (v === undefined) { v = speedOf(fontPx, degPerPx, readerScale); if (SPEEDS.size < 4096) SPEEDS.set(k, v); }
  return v;
}
function speedOf(fontPx: number, degPerPx: number, readerScale: number): number {
  const xh = fontPx * LEG.xHeightEm * degPerPx;
  if (!(xh > 0)) return 0;
  const lx = Math.log10(xh), cps = Math.log10(LEG.cpsDeg * readerScale), ac = Math.log10(LEG.acuityDeg * readerScale);
  if (lx >= cps) return 1;
  if (lx <= ac) return 0;
  return ((lx - ac) / (cps - ac)) ** LEG.gamma;
}

/** The words of a text: (letters and digits, a function word?) per whitespace token; punctuation alone is no word. */
export function wordsOf(text: string): [number, boolean][] {
  const out: [number, boolean][] = [];
  for (const t of text.split(/\s+/)) {
    const core = t.replace(/[^A-Za-z0-9]/g, "");
    if (core) out.push([core.length, FUNCTION.has(core.toLowerCase())]);
  }
  return out;
}

const sig = (x: number) => 1 / (1 + Math.exp(-x));
/** Expected fixations on one word (the fitted model; the same arithmetic as the fit's Python). */
export function wordFixations(L: number, fn: boolean, p: WordParams, lineStart = false): number {
  const l = Math.min(L, p.cap);
  return sig(p.a + p.b * l + (fn ? p.f : 0)) * (1 + Math.max(0, p.c + p.d * l)) + (lineStart ? p.s : 0);
}

/** Expected fixations to read a short text on one line (a title): `glance` as a scanning reader, `read` to understand. */
export function textFixations(text: string, how: "read" | "glance" = "glance"): number {
  const p = P.words[how] as WordParams;
  return wordsOf(text).reduce((a, [L, fn], i) => a + wordFixations(L, fn, p, i === 0), 0);
}

/** Expected fixations to read `chars` characters of prose wrapped over `lines` lines, its words unknown. */
export function proseFixations(chars: number, lines: number, how: "read" | "glance" = "read"): number {
  return chars * P.words.perChar[how] + Math.max(0, lines) * (P.words[how] as WordParams).s;
}

/** A run of text on the page, as the skeleton gives it: read (prose, a note, a title) or glanced (a label, a tick, a
 *  number), its lines and the characters a line holds. */
export interface Run { part: GeoPart; read: boolean; font: number; lines: number; cpl: number }
const READ_ROLES = new Set(["text", "title"]);
const runsCache = new WeakMap<PageGeometry, Run[]>();
export function runsOf(g: PageGeometry): Run[] {
  const hit = runsCache.get(g);
  if (hit) return hit;
  const out: Run[] = [];
  for (const q of g.parts) {
    if (!q.font) continue;
    const read = READ_ROLES.has(q.role) && q.fg !== "muted";
    const lines = Math.max(1, Math.round(q.box[3] / (q.font * MEAS.leading)));
    out.push({ part: q, read, font: q.font, lines, cpl: q.box[2] / (q.font * MEAS.charEm) });
  }
  runsCache.set(g, out);
  return out;
}
/** Prose: a read run that wraps (a title or a one-line note has no measure). */
const isProse = (r: Run) => r.read && r.part.role === "text" && r.lines >= 2;

export const legibility: Term = {
  id: "m4.legibility",
  module: "M4", currency: "hard", level: "cell", status: "proposed",
  says: "Every run of text is big enough to read: prose and titles at 0.8 of full reading speed or better, labels at half, and prose wraps to 25-100 characters a line.",
  provenance: {
    kind: "inferred",
    sources: ["Legge & Bigelow 2011 (critical print size, the fluent range)", "mnreadR data_normal_vision (Calabrèse et al.)", "reading.md §1.2 L1"],
    dataset: "mnreadR data_normal_vision (18 young adults × 2 polarities)", licence: "GPL-2", shippable: true,
    fitted: "2026-12-06 readers/m4-reading/py/fit_mnread.py (leave one reader out); status/m4.legibility.json has the gate",
  },
  eval(x: TermInput) {
    const g = x.geometry();
    let v = 0;
    const panels = new Set<string>(), why: string[] = [];
    for (const r of runsOf(g)) {
      const s = speedFactor(r.font, g.degPerPx);
      const floor = r.read ? LEG.readFloor : LEG.glanceFloor;
      if (s < floor) { v++; panels.add(r.part.panel); if (why.length < 4) why.push(`${r.part.id} at ${r.font} px reads at ${Math.round(100 * s)}% of full speed`); }
      if (isProse(r) && (r.cpl < MEAS.hard[0] || r.cpl > MEAS.hard[1])) {
        v++; panels.add(r.part.panel);
        if (why.length < 4) why.push(`${r.part.id} wraps at ${Math.round(r.cpl)} characters a line`);
      }
    }
    return { value: v * 1000, panels: [...panels].sort(), why: v ? why.join("; ") : "every run of text is legible at its size and measure" };
  },
};

export const measure: Term = {
  id: "m4.measure",
  module: "M4", currency: "C", level: "cell", status: "proposed",
  says: "Prose wraps at a comfortable 45-75 characters a line.",
  provenance: { kind: "declared", sources: ["Bringhurst 1992 (45-75, 66 ideal)", "Dyson 2004 (preference 45-72; speed best near 95-100)", "reading.md §1.2 L1"] },
  eval(x: TermInput) {
    const g = x.geometry();
    let v = 0;
    const panels = new Set<string>(), why: string[] = [];
    const [lo, hi] = MEAS.comfort;
    for (const r of runsOf(g)) {
      if (!isProse(r)) continue;
      const ex = r.cpl < lo ? ((lo - r.cpl) / MEAS.scale) ** 2 : r.cpl > hi ? ((r.cpl - hi) / MEAS.scale) ** 2 : 0;
      if (!ex) continue;
      v += ex; panels.add(r.part.panel);
      if (why.length < 4) why.push(`${r.part.panel} wraps at ${Math.round(r.cpl)} characters a line (${ex.toFixed(2)})`);
    }
    return { value: Math.round(v * 1000), raw: v, panels: [...panels].sort(), why: v ? why.join("; ") : "prose wraps within 45-75 characters a line" };
  },
};

export const text: Term = {
  id: "m4.text",
  module: "M4", currency: "F", level: "page", status: "proposed",
  says: "The fixations it takes to read the words of the panel answering each question: its title in passing, its prose to understand it.",
  provenance: {
    kind: "inferred",
    sources: ["Luke & Christianson 2018, the Provo Corpus", "Cop et al. 2017, GECO (transfer only)", "Rayner 1998 (word length, skipping, refixations, return sweeps)",
      "reading.md §1-2, ARCHITECTURE §4.3 M4 H2"],
    dataset: "Provo Corpus", licence: "CC BY 4.0", shippable: true,
    fitted: "2026-12-06 readers/m4-reading/py/fit_provo.py, gate_m4.py; status/m4.text.json has the gate",
  },
  eval(x: TermInput) {
    const g = x.geometry();
    const runs = runsOf(g);
    const byPanel = new Map<string, Run[]>();
    for (const r of runs) if (r.read) byPanel.set(r.part.panel, [...(byPanel.get(r.part.panel) || []), r]);
    const byQuestion: Record<string, number> = {};
    const panels = new Set<string>(), said: [string, number, string][] = [];
    for (const q of x.questions()) {
      const id = q.answering[0];
      const gp = id ? g.byId.get(id) : undefined;
      if (!gp) continue;
      const f = x.ctx.byId.get(gp.id);
      let fix = 0, prose = 0;
      for (const r of byPanel.get(gp.id) || []) {
        const s = Math.max(0.05, speedFactor(r.font, g.degPerPx));
        if (r.part.role === "title") fix += textFixations(f?.title || "", "glance") / s;
        else if (gp.kind === "document" && r.part.fg !== "muted") {
          // (a document says `chars` characters; the run shows as many as its lines hold)
          const total = Math.max(0, Number(f?.stats?.chars ?? f?.text ?? 0));
          const shown = Math.min(total - prose, r.lines * r.cpl);
          if (shown > 0) { fix += proseFixations(shown, Math.min(r.lines, Math.ceil(shown / Math.max(1, r.cpl))), "read") / s; prose += shown; }
        }
      }
      byQuestion[q.id] = fix;
      if (fix > 0) { panels.add(gp.id); said.push([gp.id, fix, prose ? `${Math.round(prose)} characters of prose` : "its title"]); }
    }
    said.sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1));
    const why = said.length ? said.slice(0, 4).map(([p, v, w]) => `${p}: ${v.toFixed(1)} fixations (${w})`).join("; ") : "no words to read";
    return { value: 0, byQuestion, panels: [...panels].sort(), why };
  },
};

export const M4_TERMS: Term[] = [legibility, measure, text];

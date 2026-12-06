/* M6, motor, interaction and foraging (ARCHITECTURE §4.3 M6; motor-interaction.md; the proposal:
   docs/solver/proposals/m6-motor.md). Three terms, all over the page's filters (the query hierarchy's links: a
   writer's gesture sets a name its readers' queries read):

   - m6.targets (hard): every filter's gesture target is big enough to hit: 24 CSS px for a mouse, 44 in the narrow
     band (touch is likely there; the owner's decision 10). Below the floor the misses climb (Yamanaka et al. 2023,
     mouse at neutral speed: 8 px 15.7%, 24 px 4.8%; touch: 44 CSS px about 1%, 24 CSS px 12-25%).
   - m6.reach (A, per question): the actions it takes to use a filter, in KLM steps: the decision to act (M),
     pointing at the target from the readers (Fitts), the button (B B, or a drag), the choice among its values
     (Hick-Hyman, a click over n values). Seconds turn into actions at λ_A's own rate (one action = λ_A fixations of
     0.25 s = 1.25 s), so λ_A × A is exactly the KLM time in fixation-equivalents.
   - m6.scroll (A, per question): a scroll and re-find, there and back, for each screenful of a filter's readers off
     the writer's screen (Plumlee & Ware 2006: a visit by navigation costs seconds, a visit by eye a fraction). Kept
     apart from m6.reach because it has no held-out data: its gate cannot pass yet.
   - m6.forage (A, per question): what a filter saves (information foraging; what it removes, Hick-Hyman): a reader
     that splits on a dimension nothing narrows makes its reader find one value's rows among n by eye, in every such
     panel, each time; a filter replaces that by one choice. Together with m6.reach this is the diet rule: a filter
     earns its place when the searches it removes cost more than using it.

   The laws and their constants are lib/layout/motor.ts. All four ship `proposed` (the status files say which passed
   their component gate). */

import type { GeoPanel, PageGeometry } from "../geometry";
import type { Term, TermInput } from "../registry";
import type { Link } from "../description";
import { fitts, gestureCost, hick, MOTOR, scrollCost } from "../motor";

/** One action, in seconds: λ_A fixation-equivalents of 0.25 s (registry EXCHANGE.lambdaA = 5). Kept here as a number
 *  so the module needs no value import from the registry. */
export const ACTION_S = 5 * MOTOR.fixS;
const act = (s: number) => s / ACTION_S;

/** The target a link's writer offers for its gesture on this layout, in page px: the skeleton's (geometry), else the
 *  form's declared gesture (its box at the panel's top-left), else none. */
export function targetOf(l: Link, g: PageGeometry, x: TermInput): { box: [number, number, number, number]; pitch: number; est: boolean } | null {
  const gp = g.byId.get(l.writer);
  if (!gp) return null;
  const want = l.gesture === "drag" ? "drag" : "click";
  const t = gp.targets.find((q) => q.gesture === want);
  if (t) return { box: t.box, pitch: t.pitch || Math.min(t.box[2], t.box[3]), est: false };
  const fg = x.d.placed[l.writer]?.form.gestures.find((q) => q.kind === l.gesture);
  if (!fg) return null;
  const box: [number, number, number, number] = [gp.box[0], gp.box[1] + 28, Math.min(gp.box[2], fg.target.w), fg.target.h];
  return { box, pitch: Math.min(fg.target.w, fg.target.h), est: true };
}

const floorOf = (band: string) => (band === "narrow" ? MOTOR.floorCoarse : MOTOR.floorFine);

export const targets: Term = {
  id: "m6.targets",
  module: "M6", currency: "hard", level: "page", status: "proposed",
  says: "Every filter's gesture target is big enough to hit: 24 px with a mouse, 44 px in the narrow band.",
  provenance: {
    kind: "declared",
    sources: ["WCAG 2.2 SC 2.5.8 (24 px) and 2.5.5 (44 px)", "Grossman & Balakrishnan 2005 (the hit area is the target's cell)",
      "checked on Yamanaka, Kinoshita, Oba, Tomihari & Miyashita CHI 2023 (mouse and touch)"],
    dataset: "Yamanaka et al. 2023 via github.com/jgori-ouistiti/pointing_models", licence: "none stated (internal validation only)", shippable: false,
    fitted: "2026-12-06 m6-motor/fit/fitts_validate.py (sd 1.13 mm; nothing fitted ships: the floors are WCAG's)",
  },
  replaces: ["motor"],
  eval(x) {
    const g = x.geometry();
    const floor = floorOf(x.d.band);
    let v = 0;
    const bad: string[] = [], why: string[] = [];
    for (const l of x.d.links) {
      const t = targetOf(l, g, x);
      if (!t) { v++; bad.push(l.writer); why.push(`${l.writer}'s form has no ${l.gesture} for its filter`); continue; }
      // (a drag starts anywhere on its plot: only its height binds; a click's target binds on its pitch and its side)
      const side = l.gesture === "drag" ? t.box[3] : Math.min(t.pitch, t.box[2], t.box[3]);
      if (side < floor) { v++; bad.push(l.writer); why.push(`${l.writer}'s ${l.gesture} target is ${Math.round(side)} px, under ${floor}`); }
    }
    return { value: v * 1000, panels: [...new Set(bad)].sort(), why: v ? why.join("; ") : x.d.links.length ? `every filter's target is at least ${floor} px` : "no filters" };
  },
};

/** The screenfuls a writer's readers need beyond the writer's own: readers that fit on one screen with the writer
 *  (its top to their first 160 px within the fold) need none; the rest are grouped greedily into screens from the
 *  writer down (or up). Returns each further screen's scroll distance and the height brought in. */
export function screensOf(w: GeoPanel, readers: GeoPanel[], fold: number): { dy: number; h: number; ids: string[] }[] {
  const top = (p: GeoPanel) => p.box[1], seen = (p: GeoPanel) => p.box[1] + Math.min(p.box[3], 160);
  const off = readers.filter((r) => Math.max(seen(w), seen(r)) - Math.min(top(w), top(r)) > fold).sort((a, b) => top(a) - top(b) || (a.id < b.id ? -1 : 1));
  const out: { dy: number; h: number; ids: string[] }[] = [];
  for (const r of off) {
    const last = out[out.length - 1];
    if (last && seen(r) - (top(w) + last.dy) <= fold && top(r) >= top(w) + last.dy) { last.ids.push(r.id); last.h = Math.max(last.h, seen(r) - (top(w) + last.dy)); continue; }
    out.push({ dy: top(r) - top(w), h: seen(r) - top(r), ids: [r.id] });
  }
  return out;
}

/** One use of a filter: KLM seconds, and its parts. */
export function useOf(l: Link, x: TermInput): { s: number; parts: { gesture: number; choice: number; scrolls: number; nScreens: number; away: string[] }; ops: string } | null {
  const g = x.geometry();
  const w = g.byId.get(l.writer);
  const rs = l.readers.map((r) => g.byId.get(r)).filter((r): r is GeoPanel => !!r);
  if (!w || !rs.length) return null;
  const t = targetOf(l, g, x);
  const tb = t ? t.box : ([w.box[0], w.box[1] + 28, w.box[2], Math.max(1, w.box[3] - 28)] as [number, number, number, number]);
  // (the pointer comes from what the reader was reading: the readers' mean centre)
  const cx = rs.reduce((a, r) => a + r.c[0], 0) / rs.length, cy = rs.reduce((a, r) => a + r.c[1], 0) / rs.length;
  const tc: [number, number] = [tb[0] + tb[2] / 2, tb[1] + tb[3] / 2];
  // (the pointer travels on the screen, never across a scroll: a reader off the writer's screen is paid for by the
  // scroll there and back (m6.scroll), so the pointing distance is at most the viewport's diagonal)
  const d = Math.min(Math.hypot(cx - tc[0], cy - tc[1]), Math.hypot(x.d.width, g.fold));
  const kind = l.gesture === "drag" ? "drag" : "click";
  // (a range's drag travels about a third of its plot; its release tolerance is one target pitch, the snap unit)
  const gc = gestureCost(kind, d, tb[2], l.gesture === "drag" ? Math.max(1, tb[2] / 24) : tb[3], tb[2] / 3, Math.max(1, t?.pitch ?? tb[2] / 24));
  const n = Math.max(1, ...x.ctx.all.filter((p) => p.id === l.writer).flatMap((p) => p.emits.filter((e) => e.dim === l.dim).map((e) => e.distinct)));
  const choice = kind === "click" ? hick(n) : 0;
  const screens = screensOf(w, rs, g.fold);
  // (there and back: the next adjustment starts at the writer again)
  const scrolls = screens.reduce((a, sc) => a + 2 * scrollCost(sc.dy, sc.h), 0);
  return { s: gc.s + choice + scrolls, parts: { gesture: gc.s, choice, scrolls, nScreens: screens.length, away: screens.flatMap((sc) => sc.ids) },
    ops: gc.ops };
}

/** The questions a panel's answer serves: those it answers on this layout (or, `any`, could answer: placed or not). */
function questionsOfPanel(x: TermInput, any = false): Map<string, string[]> {
  const m = new Map<string, string[]>();
  for (const q of x.questions()) for (const p of any ? q.panels : q.answering) m.set(p, [...(m.get(p) || []), q.id]);
  return m;
}

export const reach: Term = {
  id: "m6.reach",
  module: "M6", currency: "A", level: "page", status: "proposed",
  says: "The actions it takes to use a filter: the decision to act, pointing at its target from what was being read, the click or drag, and choosing among its values.",
  provenance: {
    kind: "declared",
    sources: ["Card, Moran & Newell 1980 (KLM: M 1.35 s, B 0.1 s)", "MacKenzie 1992 (Fitts, Shannon form; b 0.25 s/bit)",
      "Soukoreff & MacKenzie 2004 (mouse throughput 3.7-4.9 bit/s)", "Hick 1952, Hyman 1953 (0.15 s/bit)"],
    dataset: "Yamanaka et al. CHI 2023 mouse (pointing); Cho, Lee & Kim 2026, Zenodo 24586760, CC BY 4.0 (choice)",
    licence: "pointing data: none stated (internal); choice data: CC BY 4.0", shippable: true,
    fitted: "2026-12-06 m6-motor/fit (nothing fitted ships: the constants are the literature's); the gate's numbers are in status/m6.reach.json",
  },
  eval(x) {
    const qs = questionsOfPanel(x);
    const byQuestion: Record<string, number> = {};
    const panels: string[] = [], why: string[] = [];
    for (const l of x.d.links) {
      const u = useOf(l, x);
      if (!u) continue;
      const a = act(u.parts.gesture + u.parts.choice);
      // (a filter serves the questions its readers answer; each such question pays its use once)
      for (const q of new Set(l.readers.flatMap((r) => qs.get(r) || []))) byQuestion[q] = (byQuestion[q] ?? 0) + a;
      panels.push(l.writer);
      why.push(`${l.writer}: ${a.toFixed(1)} actions a use (${u.ops}; the decision, pointing and button ${act(u.parts.gesture).toFixed(1)}${u.parts.choice ? `, choosing one of its values ${act(u.parts.choice).toFixed(1)}` : ""})`);
    }
    return { value: 0, byQuestion, panels: [...new Set(panels)].sort(), questions: Object.keys(byQuestion).sort(), why: why.join("; ") || "no filters" };
  },
};

export const scroll: Term = {
  id: "m6.scroll",
  module: "M6", currency: "A", level: "page", status: "proposed",
  says: "A filter's readers off its screen cost a scroll there and back, and finding one's place, each time it is used.",
  provenance: {
    kind: "declared",
    sources: ["Plumlee & Ware 2006 (a visit by navigation costs seconds, by eye a fraction)", "Pirolli & Card 1999 (between-patch cost)",
      "Card, Moran & Newell 1980 (M)", "Hinckley et al. 2002 (scrolling follows Fitts's law; from memory)"],
    fitted: "not fitted: no open data on scrolling to a panel and finding one's place (the re-find's two fixations are a placeholder)",
  },
  eval(x) {
    const qs = questionsOfPanel(x);
    const byQuestion: Record<string, number> = {};
    const panels: string[] = [], why: string[] = [];
    for (const l of x.d.links) {
      const u = useOf(l, x);
      if (!u || !u.parts.nScreens) continue;
      const a = act(u.parts.scrolls);
      for (const q of new Set(l.readers.flatMap((r) => qs.get(r) || []))) byQuestion[q] = (byQuestion[q] ?? 0) + a;
      panels.push(l.writer, ...u.parts.away);
      why.push(`${l.writer}: ${u.parts.away.join(", ")} ${u.parts.nScreens === 1 ? "a screen" : `${u.parts.nScreens} screens`} away, ${a.toFixed(1)} actions a use`);
    }
    return { value: 0, byQuestion, panels: [...new Set(panels)].sort(), questions: Object.keys(byQuestion).sort(),
      why: why.join("; ") || (x.d.links.length ? "every filter's readers are on its screen" : "no filters") };
  },
};

/** Finding one value's rows among n by eye, in actions: a practised reader's directed search (Hick-Hyman, then a
 *  look at it) and a novice's serial search ((n + 1) / 2 items, a fixation each), mixed by expertise (Cockburn, Gutwin
 *  & Greenberg 2007's interpolation; 0.5 until the familiarity trace exists: flagged). A practised reader never does
 *  worse than searching (SUPPLE's rule: the cheaper of the methods). */
export function searchAmong(n: number, expertise = 0.5): number {
  if (n <= 1) return 0;
  const novice = ((n + 1) / 2) * MOTOR.fixS, expert = Math.min(novice, hick(n) + MOTOR.fixS);
  return act((1 - expertise) * novice + expertise * expert);
}

export const forage: Term = {
  id: "m6.forage",
  module: "M6", currency: "A", level: "page", status: "proposed",
  says: "What a missing filter costs: each panel that splits on a dimension nothing narrows makes the reader find one value's rows by eye, every time.",
  provenance: {
    kind: "declared",
    sources: ["Pirolli & Card 1999 (information foraging: enrichment, the diet model)", "Hick 1952, Hyman 1953",
      "Cockburn, Gutwin & Greenberg 2007 (novice serial search to expert Hick-Hyman)"],
    fitted: "not fitted; the 0.5 expertise is a placeholder until the familiarity trace (M5 S-1) exists",
  },
  replaces: ["adequacy"],
  eval(x) {
    // (over what the page would show, placed or folded: folding a panel never makes finding a value in it cheaper;
    // the page's given panels and the candidates it put in)
    const qs = questionsOfPanel(x, true);
    const folded = new Set(x.d.folded);
    const shown = x.ctx.all.filter((p) => !p.silent && !p.empty && !p.head && (x.d.placed[p.id] || folded.has(p.id) || p.origin === "given"));
    const byQuestion: Record<string, number> = {};
    const panels: string[] = [], why: string[] = [];
    const dims = [...new Set(shown.flatMap((p) => p.splits.map((s) => s.dim)))].sort();
    for (const dim of dims) {
      const split = shown.filter((p) => p.splits.some((s) => s.dim === dim));
      if (split.length < 2 || !x.ctx.writable.has(dim)) continue;
      const l = x.d.links.find((y) => y.dim === dim);
      const open = split.filter((p) => !l || (l.writer !== p.id && !l.readers.includes(p.id)));
      if (!open.length) continue;
      let a = 0;
      for (const p of open) {
        const n = Math.max(...p.splits.filter((s) => s.dim === dim).map((s) => s.distinct));
        const c = searchAmong(n);
        a += c;
        for (const q of qs.get(p.id) || [`panel:${p.id}`]) byQuestion[q] = (byQuestion[q] ?? 0) + c;
        panels.push(p.id);
      }
      why.push(`${dim}: ${open.length} panel${open.length === 1 ? "" : "s"} split on it, narrowed by nothing: ${a.toFixed(1)} actions to find one value's rows in them all`);
    }
    return { value: 0, byQuestion, panels: [...new Set(panels)].sort(), questions: Object.keys(byQuestion).sort(), why: why.join("; ") || "every dimension several panels split on is narrowed" };
  },
};

export const M6_TERMS: Term[] = [targets, reach, scroll, forage];

// (re-exported for tests)
export { fitts, hick };

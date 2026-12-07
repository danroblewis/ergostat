/* A page model (model.ts) as the constraint model's facts: one atom a fact, read by page.lp. Pure. */

import type { PageModel } from "../model";

/** The hard rules page.lp names (`rulename/1`): each can be left out by a fact `off(NAME).`, which is how a "why not"
 *  finds the rules that forbid something. */
export const RULES = ["grid", "scope", "head", "purpose", "purpose_first", "family", "filters", "axes", "once", "glance", "important"] as const;
export type RuleName = (typeof RULES)[number];

/** The importance (in tenths) at and above which a question is answered on the page, not folded (rule `important`). */
export const THRESHOLD = 20;

const q = (s: string) => JSON.stringify(String(s));
const dimName = (d: string) => (d === "time" ? "time" : q(d));

export function factsOf(m: PageModel, threshold = THRESHOLD): string {
  const out: string[] = [];
  const A = (s: string) => out.push(s);
  A(`most(${m.mostInRow}). fold(${m.fold}). gap_row(${m.gap.row}). gap_group(${m.gap.group}). gap_head(${m.gap.head}). glance(${m.glance}). threshold(${threshold}).`);
  for (const r of RULES) A(`rulename(${r}).`);
  const sigs = new Map<string, number>();
  for (const p of m.panels) {
    const P = q(p.id);
    A(`panel(${P}). imp(${P},${p.importance}). question(${P},${q(p.question)}). yamlpos(${P},${p.yaml}).`);
    for (const s of p.states) A(`can(${P},${s}).`);
    for (const k of ["given", "head", "lead", "silent", "empty"] as const) if (p[k]) A(`${k}(${P}).`);
    if (p.group) A(`group(${P},${q(p.group)}).`);
    if (p.family) A(`family(${P},${q(p.family)}).`);
    if (p.prefer) A(`prefer(${P},${p.prefer}).`);
    if (!sigs.has(p.sig)) sigs.set(p.sig, sigs.size);
    A(`sig(${P},${sigs.get(p.sig)}).`);
    p.forms.forEach((f, i) => {
      A(`form(${P},${i},${f.span},${f.role},${f.fit},${f.h},${f.hidden},${f.stretched ? 1 : 0}). formrole(${P},${i},${f.role}). hm(${P},${i},${Math.min(f.h, 20)}). formalt(${P},${i},${f.alt ?? 0}).${f.timed ?? p.timed ? ` formtimed(${P},${i}).` : ""}`);
      for (const g of [...new Set(f.gestures)].sort()) A(`keeps(${P},${i},${g}).`);
    });
  }
  for (const l of m.links) {
    const L = q(l.id);
    A(`link(${L},${dimName(l.dim)},${q(l.writer)},${l.gesture}).`);
    if (l.yaml) A(`yamllink(${L}).`); else A(`dim(${dimName(l.dim)}).`);
    for (const r of l.readers) A(`reads(${L},${q(r)}).`);
  }
  for (const [d, ps] of Object.entries(m.splits)) for (const p of ps) A(`splits(${dimName(d)},${q(p)}).`);
  const ids = new Set(m.panels.map((p) => p.id));
  const order = (m.last ? m.last.order : [...m.panels].sort((a, b) => a.yaml - b.yaml).filter((p) => p.given).map((p) => p.id)).filter((id) => ids.has(id));
  for (let i = 0; i + 1 < order.length; i++) A(`pairpref(${q(order[i])},${q(order[i + 1])}).`);
  return out.join("\n");
}

/** How many rows the model may use: one for each panel that can be on the page. */
export const rowsOf = (m: PageModel) => Math.max(1, m.panels.filter((p) => p.states.includes("shown")).length);

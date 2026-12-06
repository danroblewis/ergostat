/* M4 R2, reading order (ARCHITECTURE §4.3 M4, reading.md §7.4): the order a reader takes the page in, recovered from
   the boxes alone by a recursive XY-cut (cut at the widest whitespace band across the whole region, horizontal cuts
   first, top to bottom, then left to right), must equal the layout's tree order (row-major), and must be a linear
   extension of the feed DAG (every writer before each of its readers). Deterministic and needs no fitting: its gate
   is its unit test. Currency: hard (one violation per pair out of order, one per reader read before its writer).

   The scaffold's WORKED EXAMPLE of a term (readers/README in SCAFFOLD.md): it reads the page geometry, says the panels
   it counted and why, and ships `proposed` (computed and explained, never voting). The M4 module owns it from here. */

import type { Box, GeoPanel } from "../geometry";
import type { Term } from "../registry";

/** The XY-cut order of boxes (ids), deterministic: ties by y, then x, then id. */
export function xyCut(items: { id: string; box: Box }[]): string[] {
  if (items.length <= 1) return items.map((i) => i.id);
  const cut = (axis: 0 | 1): [typeof items, typeof items] | null => {
    const iv = items.map((i) => [i.box[axis], i.box[axis] + i.box[axis + 2]] as [number, number]).sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    let reach = iv[0][1], best: { at: number; gap: number } | null = null;
    for (const [s, e] of iv.slice(1)) {
      if (s >= reach && (!best || s - reach > best.gap)) best = { at: (s + reach) / 2, gap: s - reach };
      reach = Math.max(reach, e);
    }
    if (!best) return null;
    const lo = items.filter((i) => i.box[axis] + i.box[axis + 2] / 2 < best!.at), hi = items.filter((i) => i.box[axis] + i.box[axis + 2] / 2 >= best!.at);
    return lo.length && hi.length ? [lo, hi] : null;
  };
  const parts = cut(1) ?? cut(0);
  if (!parts) return [...items].sort((a, b) => a.box[1] - b.box[1] || a.box[0] - b.box[0] || (a.id < b.id ? -1 : 1)).map((i) => i.id);
  return [...xyCut(parts[0]), ...xyCut(parts[1])];
}

export const readingOrder: Term = {
  id: "m4.reading-order",
  module: "M4", currency: "hard", level: "page", status: "proposed",
  says: "The order the boxes are read in (XY-cut) is the layout's own order, and every filter is read before what it narrows.",
  provenance: { kind: "declared", sources: ["Ha, Haralick & Phillips 1995 (recursive XY-cut)", "reading.md §7.4 (slicing layouts have one reading order)", "ARCHITECTURE §3.2, §4.3 M4 R2"] },
  eval(x) {
    const g = x.geometry();
    const xy = xyCut(g.panels.map((p: GeoPanel) => ({ id: p.id, box: p.box })));
    const tree = g.panels.map((p) => p.id);
    const at = new Map(xy.map((id, i) => [id, i]));
    let v = 0;
    const bad = new Set<string>(), why: string[] = [];
    for (let i = 0; i < tree.length; i++) for (let j = i + 1; j < tree.length; j++) {
      if ((at.get(tree[i]) ?? 0) > (at.get(tree[j]) ?? 0)) { v++; bad.add(tree[i]); bad.add(tree[j]); if (why.length < 3) why.push(`${tree[j]} is read before ${tree[i]}`); }
    }
    for (const l of x.d.links) for (const r of l.readers) {
      if (at.has(l.writer) && at.has(r) && at.get(r)! < at.get(l.writer)!) { v++; bad.add(r); if (why.length < 6) why.push(`${r} is read before its filter ${l.writer}`); }
    }
    return { value: v * 1000, panels: [...bad].sort(), why: v ? why.join("; ") : "read in the layout's order; every filter before what it narrows" };
  },
};

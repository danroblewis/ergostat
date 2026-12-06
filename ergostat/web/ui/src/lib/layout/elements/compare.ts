/* The prediction held to the page: predicted elements (predict.ts) against measured ones (measure.ts), matched by id.
   For each panel: the elements each side has by role, the share matched, the boxes' overlap (IoU), and for the
   coordinates the prediction holds exactly (not in its `est`), the share within TOLERANCE px. Pure. */

import { iou, type El, type PanelElements } from "./types";

export const TOLERANCE = 3;

export interface Match {
  panel: string; kind: string; form?: string;
  predicted: number; measured: number; matched: number;
  /** by role: [predicted, measured] */
  roles: Record<string, [number, number]>;
  /** IoU of matched boxes: median and mean; and of the leaves only (containers aside) */
  iouMedian: number; iouMean: number;
  /** the coordinates predicted exactly: how many, how many within TOLERANCE px */
  held: number; heldOk: number;
  /** the worst-held elements (id, coordinate, px off), at most five */
  worst: [string, string, number][];
}

const median = (xs: number[]) => { if (!xs.length) return 0; const s = [...xs].sort((a, b) => a - b); return s[Math.floor(s.length / 2)]; };

export function compareElements(pred: PanelElements, meas: PanelElements): Match {
  const m = new Map(meas.elements.map((e) => [e.id, e]));
  const roles: Record<string, [number, number]> = {};
  for (const e of pred.elements) (roles[e.role] ||= [0, 0])[0]++;
  for (const e of meas.elements) (roles[e.role] ||= [0, 0])[1]++;
  const ious: number[] = [], off: [string, string, number][] = [];
  let matched = 0, held = 0, ok = 0;
  for (const p of pred.elements) {
    const q: El | undefined = m.get(p.id);
    if (!q || q.role !== p.role) continue;
    matched++;
    ious.push(iou(p.box, q.box));
    "xywh".split("").forEach((c, i) => {
      if ((p.est || "").includes(c)) return;
      held++;
      const d = Math.abs(p.box[i] - q.box[i]);
      if (d <= TOLERANCE) ok++; else off.push([p.id, c, Math.round(q.box[i] - p.box[i])]);
    });
  }
  off.sort((a, b) => Math.abs(b[2]) - Math.abs(a[2]));
  const r = (x: number) => Math.round(x * 1000) / 1000;
  return { panel: meas.panel, kind: meas.kind || pred.kind, form: pred.form, predicted: pred.elements.length, measured: meas.elements.length, matched,
    roles, iouMedian: r(median(ious)), iouMean: r(ious.length ? ious.reduce((a, x) => a + x, 0) / ious.length : 0), held, heldOk: ok, worst: off.slice(0, 5) };
}

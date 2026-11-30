import type uPlot from "uplot";

/* A chart's series in ink, never a hue (invariant 13; docs/DESIGN.md §8.1 "Lines in charts are ink"). Its lines are
   told apart by tone, dash and weight, and named where they end (Tufte's direct labels, endLabels below) rather than
   by a coloured key; a stack's bands are greys of stepping lightness (--area-1 to --area-5) with a hairline between
   them. Every value is read from the page's tokens at each draw, so light and dark both hold. */

const css = (name: string) =>
  (typeof document !== "undefined" ? getComputedStyle(document.documentElement).getPropertyValue(name).trim() : "") || "";

/** The n-th line's tone (a token), dash and weight: ink first, then its second tone and the muted grey, each dashed
 *  its own way, so no two of the first eight are alike. */
const LINES: [string, number[], number][] = [
  ["--ink", [], 1.75],
  ["--ink-2", [6, 3], 1.5],
  ["--muted", [2, 2], 1.5],
  ["--ink", [8, 3, 2, 3], 1.25],
  ["--ink-2", [1, 3], 1.75],
  ["--muted", [6, 3], 1.25],
  ["--ink", [3, 3], 1],
  ["--ink-2", [], 1],
];

export interface Ink { stroke: string; dash: number[]; width: number }

/** The n-th series' ink. */
export function lineInk(n: number): Ink {
  const [tone, dash, width] = LINES[((n % LINES.length) + LINES.length) % LINES.length];
  return { stroke: css(tone) || css("--ink"), dash, width };
}

/** The n-th series' ink for SVG or a style: its tone as the token it is (`var(--ink-2)`: it follows the theme by
 *  itself), its dash as SVG writes it ("6 3"; "" solid). */
export function lineVar(n: number): { stroke: string; dash: string; width: number } {
  const [tone, dash, width] = LINES[((n % LINES.length) + LINES.length) % LINES.length];
  return { stroke: `var(${tone})`, dash: dash.join(" "), width };
}

export const AREAS = 5;
/** The n-th band of a stack of `count`, as the token it is (`var(--area-3)`, for a style or an SVG fill: it follows the
 *  theme by itself): greys stepping from the paper's side (the first the lightest) to the darkest, spread over the
 *  five when there are fewer; past five they come round again. One band alone: the middle grey. */
export function areaVar(n: number, count = AREAS): string {
  const k = count <= 1 ? 3 : count > AREAS ? 1 + (((n % AREAS) + AREAS) % AREAS) : 1 + Math.round((n * (AREAS - 1)) / (count - 1));
  return `var(--area-${k})`;
}

/** The same band's grey as a colour now (for a canvas, which cannot read a token). */
export const areaTone = (n: number, count = AREAS): string => css(areaVar(n, count).slice(4, -1)) || css("--muted");

/** The hairline between a stack's bands. */
export const areaEdge = () => css("--ink-2");

/** The paper (what a band's hairline is drawn against). */
export const paper = () => css("--bg");

const short = (s: string, n = 18) => (s.length > n ? `${s.slice(0, n - 1)}…` : s);

/** The width the end labels need at the right of a plot: its longest name's, at most 18 letters. */
export function endRoom(names: string[]): number {
  const most = Math.max(0, ...names.map((s) => short(s).length));
  return most ? Math.min(150, 12 + most * 6.4) : 0;
}

/** Where a stacked band (uPlot's series i, each the running total of those under it, the next one under it) is
 *  labelled at index idx: the middle of the band. */
export const bandMiddle = (u: uPlot, i: number, idx: number): number =>
  (((u.data[i][idx] as number | null) ?? 0) + (i + 1 < u.data.length ? ((u.data[i + 1][idx] as number | null) ?? 0) : 0)) / 2;

/** Each series named at its last value, at the plot's right edge, in its own ink (labels pushed apart so none overlap).
 *  `at(i, idx)`: where series i (1-based, as uPlot counts) is labelled at index idx (a stacked band: its middle). */
export function endLabels(names: string[], at?: (u: uPlot, i: number, idx: number) => number | null): uPlot.Plugin {
  return {
    hooks: {
      draw: (u: uPlot) => {
        const ctx = u.ctx, dpr = window.devicePixelRatio || 1;
        const marks: { y: number; text: string; colour: string }[] = [];
        for (let i = 1; i < u.series.length; i++) {
          if (!u.series[i].show || !names[i - 1]) continue;
          const vals = u.data[i] as (number | null)[];
          let idx = vals.length - 1;
          while (idx >= 0 && vals[idx] == null) idx--;
          if (idx < 0) continue;
          const v = at ? at(u, i, idx) : (vals[idx] as number);
          if (v == null) continue;
          const y = u.valToPos(v, (u.series[i].scale as string) || "y", true);
          if (!Number.isFinite(y)) continue;
          const stroke = u.series[i].stroke;
          marks.push({ y, text: short(names[i - 1]), colour: typeof stroke === "function" ? css("--ink") : String(stroke || css("--ink")) });
        }
        const gap = 13 * dpr;
        marks.sort((a, b) => a.y - b.y);
        for (let k = 1; k < marks.length; k++) if (marks[k].y - marks[k - 1].y < gap) marks[k].y = marks[k - 1].y + gap;
        // kept inside the plot's height (clear of the time axis's words under it): pushed up together when they run past
        const floor = u.bbox.top + u.bbox.height - gap / 2, roof = u.bbox.top + gap / 2;
        for (let k = marks.length - 1; k >= 0; k--) {
          const most = k === marks.length - 1 ? floor : marks[k + 1].y - gap;
          if (marks[k].y > most) marks[k].y = most;
          if (marks[k].y < roof) marks[k].y = roof;
        }
        const x = u.bbox.left + u.bbox.width + 6 * dpr;
        ctx.save();
        ctx.font = `${11 * dpr}px ${css("--font") || "system-ui"}`;
        ctx.textBaseline = "middle";
        for (const m of marks) { ctx.fillStyle = m.colour; ctx.fillText(m.text, x, m.y); }
        ctx.restore();
      },
    },
  };
}

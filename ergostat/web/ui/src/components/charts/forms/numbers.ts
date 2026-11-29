/* Units and numbers as the chart families say them (ported from the 2026-11-22 page: panels.js `panelNumbers`): a
   unit read from its words (money, percent, bytes, a duration, a rate per a period), a value in full, and an axis's
   labels in one scale. Pure: no React, no DOM. */

export interface Unit { raw: string; per: string | null; kind: "plain" | "money" | "percent" | "bytes" | "dur"; mult: number; label: string }

const PER_WORD: Record<string, string> = { s: "second", sec: "second", second: "second", m: "minute", min: "minute", minute: "minute",
  h: "hour", hr: "hour", hour: "hour", d: "day", day: "day", w: "week", wk: "week", week: "week" };
const PER_SUFFIX: Record<string, string> = { second: "/s", minute: "/min", hour: "/h", day: "/day", week: "/week" };
const DURATION: Record<string, number> = { ms: 0.001, millisecond: 0.001, milliseconds: 0.001, s: 1, sec: 1, secs: 1, second: 1, seconds: 1,
  min: 60, mins: 60, minute: 60, minutes: 60, h: 3600, hr: 3600, hrs: 3600, hour: 3600, hours: 3600, d: 86400, day: 86400, days: 86400 };
const MONEY = new Set(["usd", "$", "dollar", "dollars"]);
const PERCENT = new Set(["%", "percent", "pct"]);
const BYTES = new Set(["b", "byte", "bytes"]);
const SCALES: Record<string, [number, string][]> = {
  plain: [[1e12, "T"], [1e9, "B"], [1e6, "M"], [1e3, "k"]],
  bytes: [[1e12, " TB"], [1e9, " GB"], [1e6, " MB"], [1e3, " KB"], [1, " B"]],
  dur: [[86400, " d"], [3600, " h"], [60, " min"], [1, " s"], [0.001, " ms"]],
};
const DASH = "–", MINUS = "−";

export function parseUnit(text: unknown): Unit {
  const raw = String(text ?? "").trim();
  const cut = raw.lastIndexOf("/");
  const tail = cut > 0 ? PER_WORD[raw.slice(cut + 1).trim().toLowerCase()] : null;
  const base = (tail ? raw.slice(0, cut) : raw).trim();
  const low = base.toLowerCase();
  const unit: Unit = { raw, per: tail || null, kind: "plain", mult: 1, label: base };
  if (MONEY.has(low)) Object.assign(unit, { kind: "money", label: "$" });
  else if (PERCENT.has(low)) Object.assign(unit, { kind: "percent", label: "%" });
  else if (BYTES.has(low)) Object.assign(unit, { kind: "bytes", label: "" });
  else if (low in DURATION) Object.assign(unit, { kind: "dur", mult: DURATION[low], label: "" });
  return unit;
}
export const chipOf = (u: Unit) => (u.kind === "dur" && !u.per ? "" : `${u.label}${u.per ? PER_SUFFIX[u.per] : ""}`);

const trimmed = (t: string) => (t.includes(".") ? t.replace(/\.?0+$/, "") : t);
function digits(x: number, decimals: number | null, keep = false): string {
  const a = Math.abs(x);
  if (decimals != null) return a.toFixed(decimals);
  if (a === 0) return "0";
  if (a < 0.01) return trimmed(a.toPrecision(2));
  const t = a.toFixed(a >= 100 ? 0 : a >= 10 ? 1 : 2);
  return keep ? t : trimmed(t);
}
function scaleOf(kind: string, a: number, from: number): { div: number; suffix: string } | null {
  const list = SCALES[kind === "money" ? "plain" : kind];
  if (!list) return null;
  for (const [div, suffix] of list) if (a >= div && (kind === "dur" || kind === "bytes" || div >= from)) return { div, suffix };
  return kind === "dur" ? { div: 0.001, suffix: " ms" } : kind === "bytes" ? { div: 1, suffix: " B" } : null;
}
function dressed(body: string, negative: boolean, unit: Unit, suffix: string, withLabel: boolean): string {
  const sign = negative ? MINUS : "";
  const per = unit.per ? PER_SUFFIX[unit.per] : "";
  if (unit.kind === "money") return `${sign}$${body}${suffix}${per}`;
  if (unit.kind === "percent") return `${sign}${body}%${per}`;
  if (unit.kind === "plain") return `${sign}${body}${suffix}${withLabel && unit.label ? ` ${unit.label}` : ""}${per}`;
  return `${sign}${body}${suffix}${per}`;
}
/** A value in full: in the legend, the readout and the table. */
export function formatValue(v: number | null | undefined, unit: Unit = parseUnit(""), decimals: number | null = null, withLabel = false): string {
  if (v == null || !Number.isFinite(v)) return DASH;
  const x = v * unit.mult, a = Math.abs(x);
  const sc = scaleOf(unit.kind, a, 1e4);
  const shown = sc ? a / sc.div : a;
  const body = !sc && a >= 1000 ? Math.round(a).toLocaleString("en-US") : digits(shown, decimals, unit.kind === "money" && !sc);
  return dressed(body, x < 0, unit, sc ? sc.suffix : "", withLabel);
}
/** An axis's labels: one scale for them all, as many places as tell the ticks truly, no rate suffix, a plain 0. On a
 *  log axis the ticks span decades, so each is said in its own scale. */
export function axisLabels(values: number[], unit: Unit, log = false): string[] {
  const plain = { ...unit, per: null };
  const xs = values.filter((v) => v != null && Number.isFinite(v)).map((v) => v * unit.mult);
  if (!xs.length) return values.map(() => "");
  const zero = unit.kind === "money" ? "$0" : unit.kind === "percent" ? "0%" : "0";
  if (log) return values.map((v) => (v == null ? "" : v === 0 ? zero : formatValue(v, plain).replace(" ", "")));
  const sc = scaleOf(unit.kind, Math.max(...xs.map(Math.abs)), 1e3);
  const div = sc ? sc.div : 1;
  let places = 0;
  while (places < 4 && xs.some((x) => Math.abs(+(x / div).toFixed(places) - x / div) > 1e-6 * Math.max(1, Math.abs(x / div)))) places++;
  return values.map((v) => {
    if (v == null || !Number.isFinite(v)) return "";
    if (v === 0) return zero;
    const x = v * unit.mult;
    return dressed((Math.abs(x) / div).toFixed(places), x < 0, plain, sc ? sc.suffix.trim() : "", false);
  });
}
/** Y ticks on steps a reader counts in: seconds, minutes and hours for a duration. */
export const DURATION_STEPS = [0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200,
  14400, 21600, 43200, 86400, 172800, 432000, 864000];

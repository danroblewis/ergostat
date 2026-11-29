import { projectionHref } from "./hrefs";

/* What a stock is measured from (sensing.measured_from, SPEC §6): a projection's items (the projection its unit), or
   read from outside the model (a program, PromQL, a builtin measure, a person...), or nothing. The diagram's mark on
   a stock and its side panel say it in these words. */

export interface Measured {
  from: "projection" | "outside" | "none";
  projection?: string;
  state?: string[];
  where?: Record<string, unknown>;
  measure?: string;
  sql?: string;
  how?: string;
  text?: string;
  says?: string;
  sensor?: string;
  items?: { projection: string; state?: string[] };
}

const HOW: Record<string, string> = {
  program: "a program", promql: "a PromQL query", query: "a query", builtin: "ergostat's own measure",
  manual: "a person's reading", daemon: "a daemon", journal: "a journal",
};

/** One line: "counts the alert items in new" / "measured from outside, by a program: …" / "no sensor measures it". */
export function measuredWords(m: Measured | null | undefined): string {
  if (!m) return "";
  if (m.from === "projection") {
    const st = m.state?.length ? ` in ${m.state.join(", ")}` : "";
    const where = Object.entries(m.where || {}).map(([k, v]) => `${k} = ${Array.isArray(v) ? v.join(", ") : String(v)}`).join(", ");
    const what = m.measure === "oldest" ? "the hours the oldest has been there, of" : m.measure === "age" ? "the age of the oldest of" : "counts";
    return `${what} the ${m.projection} items${st}${where ? `, ${where}` : ""}: projection-backed, the projection its unit`;
  }
  if (m.from === "outside") return `measured from outside the model, by ${HOW[m.how || ""] || m.how}: unmodelled`;
  return m.says || "no sensor measures it";
}

/** Where its items are, one click away: the projection's list in those states. */
export function measuredItemsHref(m: Measured | null | undefined): string | null {
  const it = m?.items;
  if (!it?.projection) return null;
  return projectionHref(it.projection, it.state?.length === 1 ? `state=${encodeURIComponent(it.state[0])}` : "");
}

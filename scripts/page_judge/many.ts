// Solve one captured page under many weight vectors: stdin {page, budget, vectors: {name: {term: weight}}}; stdout
// {name: {sig, values, total, said}} (the shipped TERMS with only their weights changed).
import { solve } from "../../ergostat/web/ui/src/lib/layout/solve.ts";
import { TERMS } from "../../ergostat/web/ui/src/lib/layout/terms.ts";
const inp = JSON.parse(require("fs").readFileSync(0, "utf8"));
const sigOf = (l: any) => JSON.stringify([l.order.map((id: string) => [id, l.placed[id].span, l.placed[id].fit, l.placed[id].row]),
  [...l.folded].sort(), l.links.map((k: any) => [k.dim, k.writer, [...k.readers].sort()])]);
const out: Record<string, unknown> = { __weights: Object.fromEntries(TERMS.map((t) => [t.id, t.weight])) };
for (const [name, w] of Object.entries(inp.vectors as Record<string, Record<string, number>>)) {
  const terms = TERMS.map((t) => (t.id in w ? { ...t, weight: w[t.id] } : t));
  const l = solve(inp.page, { budget: inp.budget, terms });
  out[name] = { sig: sigOf(l), values: l.terms, total: l.total };
}
process.stdout.write(JSON.stringify(out));

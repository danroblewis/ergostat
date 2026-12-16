import { href, type Resolved, type RouteTable } from "./systemRoutes";

/* A page's base query: what the page is about, written as a model query. It is the page's `$slice` (the model
   algebra's 12.6), written out as modelquery/slices.py `slice_of` and `_page_of_one` write it: the Overview of the top
   level `$system`, a system's `tasks`, its Goals `tasks | goals`, a goal `tasks | goal X`, an agent `tasks | block X`, a
   materialization's list `tasks | materialization P`, an item `all | item ID`. Read from the address and the route table the page
   already has (lib/systemRoutes.ts `resolve`, as routes.py's), so the box at the top of the page is drawn at once, with
   no question to the server. ``followed`` reads an edited one back: a different value of the same page's scope (another
   item, another goal, another system) is that page's address; anything else is the Query page's. */

// the model query's step words (modelquery/parse.py STEPS): a name that is one is quoted (tests/test_page_query.py
// keeps the two lists the same)
export const STEP_WORDS = new Set(("about against alarms around as assist associations assumptions attention auxiliaries "
  + "between block blocking blocks buckets budget budgets caused causes changes compare compared connecting controllers costs count counted crossings "
  + "daemons decisions definition drop during episodes events feedback field fields first flows focus fold follow forecast "
  + "funnel goal goals happened has in inbox item items keep kinds lacks lineage loop loops made max mean min moved moves "
  + "neighbours next numbers open overlap p50 p90 parameters parts path placed progress materialization materializations proposals "
  + "questions queue rate readers refused relations runs say scope scopes sensors sessions shared show since sort spans states stays "
  + "steps stocks sum system systems through turns unexplained valves where with writers").split(" "));

const WORD = /^[A-Za-z0-9_][A-Za-z0-9_.\-/:@*?[\]]*$/;
/** A name as the query writes it: a plain word as it is, anything else (or a step's word, or `all`) in quotes. */
export const nameOf = (v: string) => (WORD.test(v) && !STEP_WORDS.has(v) && v !== "all" ? v : `'${v.replace(/'/g, "''")}'`);

// the system's own pages → the step after the system its slice takes (slices.py PAGE_STEP)
const PAGE_STEP: Record<string, string> = { goals: "goals", agents: "blocks" };
const ONE: Record<string, string> = { goal: "goal", agent: "block", materialization: "materialization", item: "item" };

/** ergostat's own materialization (ergostat.*, the built-in session): a page of it, or of one of its items, starts from
 *  `(all; ergostat)`: the system ergostat's own bookkeeping is, with the user's (what it touches may be theirs), since
 *  `all` and `$system` leave it out (slices.py `own_thing`, `own_item`). */
const ownMaterialization = (n: string) => n.startsWith("ergostat.") || n === "session";
const EVERY = "(all; ergostat)";
const itemStart = (id: string) => (ownMaterialization(id.split("/")[0]) ? EVERY : "all");

/** A resolved address as its page's base query; null for nothing there. */
export function sliceOf(r: Resolved | null): string | null {
  if (!r) return null;
  const s = r.scope ? nameOf(r.scope) : "";
  const start = s || "$system";
  if (r.kind === "system") return start;
  if (r.kind === "dashboard") {
    if (r.materialization) return `${ownMaterialization(r.materialization) ? EVERY : start} | materialization ${nameOf(r.materialization)}`;
    const step = PAGE_STEP[r.name.split(".").pop() || ""];
    return step ? `${start} | ${step}` : start;
  }
  const name = r.kind === "item" ? r.id : r.name;
  const own = !s && (r.kind === "materialization" ? ownMaterialization(name || "") : r.kind === "item" && itemStart(name || "") !== "all");
  return name == null ? null : `${own ? EVERY : s || "all"} | ${ONE[r.kind]} ${nameOf(name)}`;
}

/** An address the route table does not name, drawn by the page all the same (Resolve.tsx): an item by its id
 *  (`/item/ID`), and a materialization's list or one of its items under its own name at the top level. */
function pageOfOne(t: RouteTable | undefined, pathname: string): string | null {
  let segs: string[];
  try {
    segs = pathname.split("?")[0].split("/").filter(Boolean).map((s) => decodeURIComponent(s));
  } catch {
    return null;
  }
  if (segs.length >= 2 && segs[0] === "item") return `${itemStart(segs.slice(1).join("/"))} | item ${nameOf(segs.slice(1).join("/"))}`;
  if (segs.length && t && segs[0] in t.materializations) {
    return segs.length === 1 ? `${ownMaterialization(segs[0]) ? EVERY : "all"} | materialization ${nameOf(segs[0])}`
      : `${itemStart(segs.join("/"))} | item ${nameOf(segs.join("/"))}`;
  }
  return null;
}

/** The page's base query, from where it is (``at``: the address resolved) and its address. */
export function baseQuery(t: RouteTable | undefined, at: Resolved | null, pathname: string): string | null {
  return sliceOf(at) ?? pageOfOne(t, pathname);
}

/** A name written in the query: a word, or quoted ('it''s'). */
const NAME = String.raw`'(?:[^']|'')*'|[A-Za-z0-9_][A-Za-z0-9_.\-/:@*?[\]]*`;
const SHAPE = new RegExp(String.raw`^\s*(\$system|\(all;\s*ergostat\)|${NAME})\s*(?:\|\s*(goals|blocks|goal|block|item|materialization)(?:\s+(${NAME}))?)?\s*$`);
const unquote = (v: string) => (v.startsWith("'") ? v.slice(1, -1).replace(/''/g, "'") : v);

type Shape = { start: string; step: string; name: string };
function shapeOf(text: string): Shape | null {
  const m = SHAPE.exec(text);
  if (!m) return null;
  const step = m[2] || "";
  if (["goal", "block", "item", "materialization"].includes(step) !== !!m[3]) return null;   // (goals takes no name; goal one)
  return { start: m[1], step, name: m[3] ? unquote(m[3]) : "" };
}

/** Where an edited base query goes: the address of the same kind of page for another value of its scope (another
 *  item, goal, agent, materialization or system), or null when it is anything else (the Query page answers it). */
export function followed(t: RouteTable | undefined, at: Resolved | null, base: string, edited: string): string | null {
  const was = shapeOf(base);
  const now = shapeOf(edited);
  if (!t || !was || !now || was.step !== now.step) return null;
  const scope = now.start === "$system" ? (at?.scope ?? "") : now.start === "all" || now.start.startsWith("(") ? "" : unquote(now.start);
  if (!(scope in t.scopes)) return null;
  const where = (x: Parameters<typeof href>[1]) => href(t, x, scope);
  switch (now.step) {
    case "": {          // a system's page: the same page there (its Overview, Diagrams, Inbox ...)
      const page = at?.kind === "dashboard" && !at.materialization ? at.name.split(".").pop()! : "overview";
      return where({ kind: "dashboard", name: page }) ?? where({ kind: "dashboard", name: "overview" });
    }
    case "goals": return where({ kind: "dashboard", name: "goals" });
    case "blocks": return where({ kind: "dashboard", name: "agents" });
    case "goal": return now.name in t.goals ? where({ kind: "goal", name: now.name }) : null;
    case "block": return now.name in t.agents ? where({ kind: "agent", name: now.name }) : null;
    case "materialization": return now.name in t.materializations ? where({ kind: "materialization", name: now.name }) : null;
    case "item": return href(t, { kind: "item", id: now.name }) ?? `/item/${now.name.split("/").map(encodeURIComponent).join("/")}`;
  }
  return null;
}

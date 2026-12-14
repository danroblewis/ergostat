/* An address from before "projection" was renamed "materialization" (2026-12-13; ergostat/oldwords.py is the server's
   half): a bookmark or a link in old text. Resolve.tsx sends it to its new one, and nothing else here knows the old word. */

const KEYS: Record<string, string> = { projection: "materialization", projections: "materializations", projectionname: "materializationname" };

/** The address this one is now, or null when it says no old word: /projections/NAME, ?projection=, ?projections=, and
 *  the steps of a model query in ?q=. `taken`: the model itself names something "projections". */
export function newAddress(pathname: string, search: string, taken = false): string | null {
  if (!pathname.includes("projection") && !search.includes("projection")) return null;
  const path = taken ? pathname : pathname.replace(/^\/projections(?=\/|$)/, "/materializations");
  const was = new URLSearchParams(search), q = new URLSearchParams();
  let changed = path !== pathname;
  for (const [k, v] of was) {
    const to = KEYS[k] ?? k;
    const said = k === "q" && (was.get("source") ?? "model") === "model" ? v.replace(/(^|\|\s*)(projections?)(?=\s|$)/g, (_, a, w) => a + KEYS[w]) : v;
    if (to !== k || said !== v) changed = true;
    if (to === k || !was.has(to)) q.append(to, said);
  }
  const s = q.toString();
  return changed ? path + (s ? `?${s}` : "") : null;
}

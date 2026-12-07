/* The layout solver's whole search, off the main thread (ARCHITECTURE §5.3): one warm worker a session. It is given a
   Page (plain data: the panels' facts, the width, the fold, the last layout seen) and a work budget, and answers the
   Layout; deterministic, so the same page, width and answers give the same layout here as anywhere. */

import { solve } from "./solve";

self.onmessage = async (e: MessageEvent) => {
  const { id, page, opts } = e.data || {};
  const t0 = performance.now();
  try {
    // (the constraint model, when it is the backend: clingo, loaded only then)
    const layout = opts?.backend === "clingo"
      ? await (await import("./asp/solve")).solveAsp(page, { why: !!opts.why, scoring: opts.scoring })
      : opts?.backend === "z3"
        ? await (await import("./z3/solve")).solveZ3(page, { why: !!opts.why, scoring: opts.scoring })
        : solve(page, opts);
    (self as unknown as Worker).postMessage({ id, layout, ms: performance.now() - t0 });
  } catch (err) {
    (self as unknown as Worker).postMessage({ id, error: String(err) });
  }
};

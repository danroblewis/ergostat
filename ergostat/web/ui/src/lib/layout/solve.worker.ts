/* The layout solver's whole search, off the main thread (ARCHITECTURE §5.3): one warm worker a session. It is given a
   Page (plain data: the panels' facts, the width, the fold, the last layout seen) and a work budget, and answers the
   Layout; deterministic, so the same page, width and answers give the same layout here as anywhere. */

import { solve } from "./solve";

self.onmessage = (e: MessageEvent) => {
  const { id, page, opts } = e.data || {};
  const t0 = performance.now();
  try {
    const layout = solve(page, opts);
    (self as unknown as Worker).postMessage({ id, layout, ms: performance.now() - t0 });
  } catch (err) {
    (self as unknown as Worker).postMessage({ id, error: String(err) });
  }
};

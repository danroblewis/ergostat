/* Explain's status line: with explain on, a small grey line at the window's foot on every page saying what explain is
   explaining here, or why there is nothing to explain (inspect/explain.ts `explaining`). Never silent. An inspection
   tool like devtools: not page content, not a panel. */

import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { setExplain, useExplain, useSaid } from "./explain";
import "./explain.css";

const NOTHING = "nothing on this page is laid out by the page solver (it is drawn by its own view, or by hand while ergostat.layout is not \"solve\"): nothing to explain";

export function ExplainStatus() {
  const on = useExplain();
  const { pathname } = useLocation();
  const said = useSaid().filter((s) => s.path === pathname);
  const [late, setLate] = useState(false);
  useEffect(() => {
    setLate(false);
    if (!on) return;
    // (a page whose panels are still being asked says nothing for a while: only after a few seconds is it nothing)
    const t = window.setTimeout(() => setLate(true), 6000);
    return () => window.clearTimeout(t);
  }, [on, pathname]);
  const nothing = on && late && !said.length;
  useEffect(() => { if (nothing) try { console.info(`ergostat explain: ${pathname}: ${NOTHING}`); } catch { /* no console */ } }, [nothing, pathname]);
  if (!on) return null;
  return (
    <div className="explain-status" role="status" data-testid="explain-status">
      explain: {said.length ? said.map((s) => s.text).join("; ") : late ? NOTHING : "waiting for the page's panels…"}
      {" · "}<button type="button" onClick={() => setExplain(null)} title="Turn explain off (ergostat.explain)">off</button>
    </div>
  );
}

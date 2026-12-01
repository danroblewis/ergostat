import { useEffect, useRef } from "react";

/** How long to wait before asking again after a failure: 2 s, doubled each time, at most 30 s. */
export const retryAfter = (failures: number): number => Math.min(30000, 2000 * 2 ** Math.max(0, failures - 1));

/* A refresh: ``fn`` again ``ms`` after the last one finished (never two at once, however slow the server), not while
   the tab is hidden (at once when it is shown again), and never after the component is gone. ``fn`` gets an
   AbortSignal that fires when the component unmounts or ``deps`` change. One that throws (the server busy, restarting,
   or the request dropped in its queue) is asked again on its own, sooner than ``ms`` and also when ``ms`` is null
   (asked once): 2 s, then twice as long each time, at most 30 s; so a slow or failed panel recovers without the page
   being loaded again. */
export function usePoll(fn: (signal: AbortSignal) => unknown, ms: number | null, deps: unknown[] = []): void {
  const latest = useRef(fn);
  latest.current = fn;

  useEffect(() => {
    const ctl = new AbortController();
    let timer: ReturnType<typeof setTimeout> | null = null;
    let running = false;
    let failures = 0;
    const speed = (window as any).ERGOSTAT_POLL_SPEED || 1;

    const run = async () => {
      if (timer) clearTimeout(timer);
      timer = null;
      if (ctl.signal.aborted || running) return;
      if (document.hidden && (ms != null || failures)) return; // shown again: run at once (below)
      running = true;
      try {
        await latest.current(ctl.signal);
        failures = 0;
      } catch {
        failures += 1;          // the server may be busy or restarting: asked again on its own
      }
      running = false;
      if (ctl.signal.aborted) return;
      const next = failures ? Math.min(retryAfter(failures), ms ?? Infinity) : ms;
      if (next != null) timer = setTimeout(run, next / speed);
    };
    const shown = () => {
      if (!document.hidden && !timer && !running) run();
    };
    document.addEventListener("visibilitychange", shown);
    run();
    return () => {
      ctl.abort();
      if (timer) clearTimeout(timer);
      document.removeEventListener("visibilitychange", shown);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ms, ...deps]);
}

/* The page's environment variables: switches kept in this browser's localStorage, read like environment variables
   (the owner, 2026-12-06: "we can use localStorage like an environment variable"). One place lists them all; a new
   switch is added here and in docs/DESIGNING-PAGES.md ("The page's environment variables"), never read ad hoc.
   Set one in the browser's console: localStorage["ergostat.explain"] = "on". Every read and write is in try/catch:
   storage may be blocked, and the page then runs with each switch unset. */

export const ENV = {
  /* (no layout switch: every page is laid out by the page solver, the owner, 2026-12-06: "i think we should just
     always use the solver, we dont need a config anymore") */
  /** the solver's explain view (src/inspect): "on" (the overlay over the whole page), "drawer" (and the detailed
   *  tables open), "notes" (only thin margin notes); unset: off */
  explain: "ergostat.explain",
  /** the experiment's base query alone: "1" draws no panel the YAML gives, only what the solver takes from the query */
  layoutBare: "ergostat.layout-bare",
  /** the solver's scoring mode for experiments (lib/layout/registry.ts scoringSetting): "currency", "validated" */
  scoring: "ergostat.solver.scoring",
  /** what solves the page (invariant 14): "clingo" (the constraint model, lib/layout/asp/: the panels' specifications
   *  solved for under its rules, by clingo in the browser), "z3" (the same model as SMT, lib/layout/z3/: Z3 in the
   *  browser when the page is cross-origin isolated, else on the server's /api/layout/z3); "search" or unset: today's
   *  search over summed demerits. With a solver set, its layout is drawn when it comes (not only remembered). */
  solverBackend: "ergostat.solver.backend",
} as const;

export type SolverBackend = "clingo" | "z3";
/** The page solver's backend: "clingo", "z3", or null (today's search). */
export const solverBackend = (): SolverBackend | null => { const v = env("solverBackend"); return v === "clingo" || v === "z3" ? v : null; };

export type EnvName = keyof typeof ENV;

/** A switch's value, or null when unset (or storage is blocked). */
export function env(name: EnvName): string | null {
  try { return typeof localStorage !== "undefined" ? localStorage.getItem(ENV[name]) : null; } catch { return null; }
}

/** Set a switch (null: unset). */
export function setEnv(name: EnvName, value: string | null): void {
  try {
    if (value == null) localStorage.removeItem(ENV[name]); else localStorage.setItem(ENV[name], value);
  } catch { /* storage blocked: the switch stays as it was */ }
}

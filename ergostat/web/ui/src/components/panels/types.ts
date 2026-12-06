import type { ReactNode } from "react";
import type { Variables } from "../../state/variables";

/* A panel as a dashboard declares it: the same shape on the page, in this browser's draft and in the model's
   `dashboards:` (SPEC §4f): its kind (`panel`), its words, its size, and exactly the parameters its endpoint takes,
   by the same names. `id` is the page's own handle on it (a draft's), never written to the model. */
export type PanelDef = {
  panel: string;
  id?: string;
  title?: string;
  note?: string;
  size?: "s" | "m" | "l" | "full";
  tall?: boolean;
  /** as tall as what it shows, not the grid's fixed height (a page made of panels: an item's fields, a list) */
  fit?: boolean;
  /** the row it is drawn in (that row's mark's id: normalize.ts `flatten`); none: in no row. A row's own mark is
   *  `panel: "row"`, its title, `repeat` and `collapsed`. */
  inRow?: string;
  [param: string]: any;
};

export interface DashboardDef {
  title: string;
  description?: string;
  /** the window it opens with, like "7d" (none: the page's) */
  since?: string | null;
  panels: PanelDef[];
  /** its name under `dashboards:` (a declared one, or a copy of it: Keep puts it back in place) */
  name?: string;
  /** in the header's navigation, at /d/NAME: its link's words ("": its title) */
  nav?: string | null;
  /** the page it is drawn in place of (lib/pages.ts PageName) */
  page?: string | null;
  /** its variables (`variables:`), each chosen in its top row or set by a panel's click (state/variables.tsx) */
  variables?: Variables;
  /** its scope: named narrowing steps its panels' queries continue with `scope` (a prototype) */
  scope?: Record<string, string>;
  /** how it is laid out: as written, or by the solver (`solve`, a prototype: lib/layout) */
  layout?: string;
  /** what the page is: its base query (the solver takes its candidates from it) */
  base?: Record<string, unknown>;
  /** what the page is for, beside its base query (`now`, `structure`: a PLACEHOLDER word): the solver offers the
   *  questions that serve it (none: every question its base query's kind has) */
  purpose?: string;
}

/** What a panel's body is drawn from: its declaration, and the page's refresh. */
export interface PanelBodyProps {
  def: PanelDef;
  /** ms between asking again (none: once) */
  every?: number | null;
  /** changes when the page asks every panel again now */
  refreshKey?: unknown;
}

/** One kind of panel: what it is called in the editor, what it needs, and what draws it. A kind whose `Frame` is
 *  set draws its own frame (the query and diagram panels); the rest draw a body inside the shared one. */
export interface PanelKind {
  label: string;
  /** the parameter it cannot do without (as the model's check says: NEEDS) */
  needs?: string;
  Body?: (p: PanelBodyProps) => ReactNode;
  Frame?: (p: PanelBodyProps & { tools?: ReactNode }) => ReactNode;
}

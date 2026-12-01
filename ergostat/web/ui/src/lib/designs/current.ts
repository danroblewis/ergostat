import type { PageDef, PageName } from "../pages";
import set from "./current.json";

/* Today's pages (`current`): ergostat's built-in default dashboards, written as configuration (current.json: each
   page's panels as a dashboard under `dashboards:` declares them, checked by the model's own check in
   tests/test_page_designs.py). Every page is here: it is the set every other design falls back to for a page it
   leaves out. Its `items` gives an Inbox entry (ergostat.inbox) a page of its own (Story 3: why am I asked); its `lists` the
   ladder (ergostat.ladder) a list page of its own: every role on the ladder, its rung, candidate, phase, agreement,
   cost a decision, and its next step and when. */
export const CURRENT: { pages: Record<PageName, PageDef>; items?: Record<string, PageDef>; lists?: Record<string, PageDef> } = {
  pages: set.pages as unknown as Record<PageName, PageDef>,
  items: (set as { items?: unknown }).items as Record<string, PageDef> | undefined,
  lists: (set as { lists?: unknown }).lists as Record<string, PageDef> | undefined };

import type { PageDef, PageName } from "../pages";
import set from "./current.json";

/* Today's pages (`current`): ergostat's built-in default dashboards, written as configuration (current.json: each
   page's panels as a dashboard under `dashboards:` declares them, checked by the model's own check in
   tests/test_page_designs.py). Every page is here: it is the set every other design falls back to for a page it
   leaves out. */
export const CURRENT: { pages: Record<PageName, PageDef> } = { pages: set.pages as unknown as Record<PageName, PageDef> };

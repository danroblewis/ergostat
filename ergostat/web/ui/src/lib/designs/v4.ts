import type { DesignSet } from ".";
import set from "./v4.json";

/* Design v4 (Story 1, control-room levels): its default dashboards, written as configuration (v4.json: each page's
   panels as a dashboard under `dashboards:` declares them, checked by the model's own check in
   tests/test_page_designs.py). The pages are levels of one display hierarchy, as an ISA-101 control room has them:
   Level 1 the Overview (each source's events over the window, each goal on its scale, the three views in miniature),
   Level 2 a system's loops (Goals) and its Diagrams, Level 3 a projection's page and an unexplained-events item's,
   Level 4 a model change's diagnostics; the Inbox apart from the levels. Every other page is today's. */
export const V4: DesignSet = { pages: set.pages as unknown as DesignSet["pages"], items: set.items as unknown as DesignSet["items"] };

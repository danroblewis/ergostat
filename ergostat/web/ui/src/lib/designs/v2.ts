import type { DesignSet } from ".";
import set from "./v2.json";

/* Design v2 (Story 1, control first): its default dashboards, written as configuration (v2.json: each page's panels as
   a dashboard under `dashboards:` declares them, checked by the model's own check in tests/test_page_designs.py).
   Overview, a system's Goals (a row per goal, repeated by goal: its loop beside its response), one goal's loop page, a projection's page,
   Diagrams, and the page of an unexplained-events item (ergostat.unexplained); every other page is today's. */
export const V2: DesignSet = { pages: set.pages as unknown as DesignSet["pages"], items: set.items as unknown as DesignSet["items"] };

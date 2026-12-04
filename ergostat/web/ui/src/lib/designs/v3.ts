import type { DesignSet } from ".";
import set from "./v3.json";

/* Design v3 (Story 1, process first): its default dashboards, written as configuration (v3.json: each page's panels as
   a dashboard under `dashboards:` declares them, checked by the model's own check in tests/test_page_designs.py).
   Overview (each source's arrivals as an individuals chart with its natural limits, modelling's value stream, where
   each source's unexplained events are), a goal's page as the steps of its loop (its steps now, each unexplained-events item's journey, Little's law
   per step, its runs and sessions, its response), a projection's page (what it holds, its schema, its process map,
   Little's law per state, its behaviour over time with the flow into it as a control chart), Diagrams (the process map
   of every projection first, then the same as stocks and flows), and the page of an unexplained-events item (ergostat.unexplained);
   every other page is today's. */
export const V3: DesignSet = { pages: set.pages as unknown as DesignSet["pages"], items: set.items as unknown as DesignSet["items"] };

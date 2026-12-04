import type { DesignSet } from ".";
import set from "./v1.json";

/* Design v1 (Story 1, system dynamics first): its default dashboards, written as configuration (v1.json: each page's
   panels as a dashboard under `dashboards:` declares them, checked by the model's own check in tests/test_page_designs.py).
   One noun a page, each opening with its stocks and flows: the Overview (modelling's stocks and flows, your events by
   source, levels and rates, what unexplained-events holds), a block's page (what it is, its place in the stocks and
   flows, its events, its runs and sessions, what it records, its daemon), a session's (its head and Transcript), a
   projection's (its schema, its kinds of event and fold rules, its objects in each state), the Inbox, Diagrams, and
   the item pages of ergostat.unexplained and ergostat.model-change; every other page is today's. */
export const V1: DesignSet = { pages: set.pages as unknown as DesignSet["pages"], items: set.items as unknown as DesignSet["items"] };

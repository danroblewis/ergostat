import type { DesignSet } from ".";
import set from "./v5.json";

/* Design v5 (Story 1, question-led): each of the story's questions answered by the one instrument its discipline
   would reach for, on the fewest and quietest pages (v5.json: each page's panels as a dashboard under `dashboards:`
   declares them, checked by the model's own check in tests/test_page_designs.py). Overview (events arriving by source,
   modelling's process map of the unexplained-events items, the stock unexplained-events against its setpoint with the
   changes written marked), a projection's page (what it takes, its schema, its states, its objects), the Inbox
   (decisions only), Diagrams (the stock-and-flow chain, each stock's level drawn under it: C9's spark: level), and the
   page of an unexplained-events item (its loop with where it is now, its response with its stays and its loop's runs
   on one time axis, its attempts, the reviewer's findings, the session, its draft); every other page is today's. */
export const V5: DesignSet = { pages: set.pages as unknown as DesignSet["pages"], items: set.items as unknown as DesignSet["items"] };

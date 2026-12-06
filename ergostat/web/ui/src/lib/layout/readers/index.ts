/* The reader models' terms (ARCHITECTURE §4.3, M1–M8): each module's file exports its Term objects, and this list is
   what the registry (registry.ts) registers. A module adds its terms here, one import and one entry; it never imports
   registry.ts for anything but types (`import type`), so no module depends on the order modules load in.
   Every term listed here is `proposed` until its status file (../status/<id>.json) says otherwise: it is computed and
   explained, and votes only when the owner has admitted it (invariant 14). */

import type { Term } from "../registry";
import { M1_TERMS } from "./m1-attention";
import { readingOrder } from "./m4-reading-order";
import { PATHS } from "./m2-paths";
import { M4_TERMS } from "./m4-reading";
import { M3_TERMS } from "./m3-perception";
import { M5_TERMS } from "./m5-memory";
import { M6_TERMS } from "./m6-motor";
import { M7_TERMS } from "./m7-comfort";
import { M8_TERMS } from "./m8-contribution";

export const READERS: Term[] = [
  ...M1_TERMS,
  readingOrder,
  ...PATHS,
  ...M4_TERMS,
  ...M3_TERMS,
  ...M5_TERMS,
  ...M6_TERMS,
  ...M7_TERMS,
  ...M8_TERMS,
];

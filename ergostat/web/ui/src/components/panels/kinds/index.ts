import type { PanelKind } from "../types";

import { CORE } from "./core";
import { GENERAL } from "./general";
import { PAGE_QUERY } from "./pageQuery";

export { asQueryPanel, paramsOf } from "./core";

/** Every kind of panel, by its name in the model's `dashboards:` (spec/dashboards.py KINDS): one file a group. */
export const KINDS: Record<string, PanelKind> = { ...PAGE_QUERY, ...GENERAL, ...CORE };

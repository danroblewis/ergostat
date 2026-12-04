import { createContext } from "react";

/* The dashboard's own "ask every panel again" (Refresh now), for a row's button whose write changes what other panels
   show: a loop design's Make records a step, so its head, its steps and its test are asked again at once, not at the
   next refresh. None outside a dashboard: the panel alone asks again. */
export const RefreshPage = createContext<(() => void) | null>(null);

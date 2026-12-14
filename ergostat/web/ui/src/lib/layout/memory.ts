import { apiGet, apiSend, isPublic } from "../api";
import type { Band, Remembered } from "./description";

/* The last layout each page was seen in, kept on the server for every viewer (ergostat/layoutmemory.py): an object of
   the built-in materialization ergostat.layout, one a page (its key a path pattern: "/", "/goals", "/goal/*"), the latest
   placement for each band. The server writes an event only when the placement changed. */

export type LayoutMemory = { wide?: Remembered | null; medium?: Remembered | null; narrow?: Remembered | null };

/** The page's remembered layouts, by band; null on any error (never throws). */
export async function fetchLayoutMemory(page: string): Promise<LayoutMemory | null> {
  try {
    const got = await apiGet<LayoutMemory & { error?: string }>("layouts", { page });
    if (!got || typeof got !== "object" || got.error) return null;
    return { wide: got.wide ?? null, medium: got.medium ?? null, narrow: got.narrow ?? null };
  } catch {
    return null;
  }
}

/** The page was seen laid out so, in this band: sent and not waited on; nothing on a read-only page. */
export function layoutSeen(page: string, band: Band, placement: Remembered): void {
  if (isPublic()) return;
  try {
    apiSend("layouts/seen", { page, band, placement }).catch(() => undefined);
  } catch {
    /* never in the page's way */
  }
}

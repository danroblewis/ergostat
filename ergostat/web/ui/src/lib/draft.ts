import { useRef, useState } from "react";
import { useTime } from "../state/time";
import { apiSend } from "./api";
import { recordRan } from "./use";

/* The query drafter (the owner, 2026-11-30; ergostat/query/drafter.py): a `# ... !!make` comment line in a query box,
   run (Run, or ⌘↵ in the box), is drafted by an AI agent instead of run: it tries queries, drafts one, and ergostat runs
   it and keeps it only when it answers in a shape its kind draws. What comes back is the source, the query, the kind
   and its options; the box's text then is the comment (without !!make) and the query. Shared by every box that
   drafts (the Query page, the panel editor): `useDraft` here, the box's own words in components/query. */

export const MAKE = /^[ \t]*#.*!!make[ \t]*$/m;
export const makes = (text: string) => MAKE.test(text || "");

export type Src = "model" | "sql" | "promql" | "events";
export interface Drafted {
  ok: boolean; source: Src; query: string; kind: string; draw?: Record<string, unknown>; text: string; why?: string;
  error?: string; session?: string; rung?: string; turns?: number; cost_usd?: number;
}

export interface Drafter {
  busy: boolean;
  /** what it said last: drafted (with why), or why not */
  said: string | null;
  failed: boolean;
  /** the drafter's session (its page), once it ran */
  session: string | null;
  rung: string | null;
  /** drafts `text` when it holds a `!!make` line (true: taken; false: run it as it is) */
  start: (text: string) => boolean;
}

/** A box's drafter: `ask` is what the box holds now (its source and kind) and the page's system; `onDrafted` puts a
 *  draft that passed into the box, its kind and its options. */
export function useDraft(ask: { source: Src; kind?: string; system?: string }, onDrafted: (got: Drafted) => void): Drafter {
  const { since } = useTime();
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [session, setSession] = useState<string | null>(null);
  const [rung, setRung] = useState<string | null>(null);
  const going = useRef(false);
  const start = (text: string) => {
    if (!makes(text)) return false;
    if (going.current) return true;
    going.current = true;
    recordRan("make", text);                                  // a question said in words (record-use: lib/use.ts)
    setBusy(true);
    setSaid(null);
    setFailed(false);
    apiSend<Drafted>("query/draft", { text, source: ask.source, kind: ask.kind, system: ask.system || undefined },
      since ? { since } : {})
      .then((got) => {
        setSession(got.session || null);
        setRung(got.rung || null);
        if (got.ok) {
          const cost = got.cost_usd != null ? `, $${got.cost_usd.toFixed(2)}` : "";
          setSaid(`Drafted as ${got.kind} from ${got.source} in ${got.turns} turn${got.turns === 1 ? "" : "s"}${cost}${got.why ? `: ${got.why}` : "."}`);
          onDrafted(got);
        } else {
          setFailed(true);
          setSaid(got.error || "Nothing drafted.");
        }
      })
      .catch((e) => { setFailed(true); setSaid(String((e as Error).message || e)); })
      .finally(() => { going.current = false; setBusy(false); });
    return true;
  };
  return { busy, said, failed, session, rung, start };
}

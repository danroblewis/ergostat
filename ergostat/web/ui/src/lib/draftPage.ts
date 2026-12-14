import { useRef, useState } from "react";
import type { PanelDef } from "../components/panels/types";
import { useTime } from "../state/time";
import { apiSend } from "./api";

/* Answering a question with a page (the owner, 2026-11-30; ergostat/query/pagedrafter.py, the modelling template's
   `pages: ask`): a question asked in the dashboard editor's Draft with AI box, or an Investigate with AI on an Inbox
   entry or a goal, is answered by the lowest rung that can (a rule, a program, a narrow AI agent, the AI agent), its
   panels shown unsaved in the edit. Regenerate asks the same question of the rung above; Draft new asks the AI agent.
   The last few answers are kept in this browser, to step back through. The owner's Save records it kept (at its
   level), Cancel dropped: nothing is written to the model but by the Save. */

/** The AI rung's plan, written before it designs: the problem in ergostat's words, what to know at a glance (the
 *  answer, what explains it, where to look closer), a line per panel. */
export interface PagePlan { problem: string; glance: string[]; panels: string[] }

export interface PageAnswer {
  plan?: PagePlan | null;
  /** the page's panels it was given to start from (0: a new idea) */
  from_page?: number;
  ok: boolean; of: string; question: string; place: string; rung: string; rung_words: string; block: string;
  higher: boolean; title?: string; panels?: PanelDef[]; dropped?: { title: string; why: string }[]; note?: string | null;
  similar?: { of: string; question: string; at?: number; level?: string } | null; said?: string | null;
  session?: string | null; turns?: number; cost_usd?: number; error?: string;
  /** the AI rung's self-check against the design guide's checklist: the panels it revised, and its words */
  checked?: { revised: number; words: string } | null;
  /** each query it tried (story 12, G6): its shape and size, kept or dropped and why */
  tried?: Tried[];
  /** why each panel is where it is, in the panels' order: the question it answers, the rule that put it there, said in
   *  one line (`said`), and whether it is whole on the first screen at 1280x900 */
  placed?: Placed[];
}

/** A query the drafter tried (ergostat.question.tried). */
export interface Tried { source: string; query: string; shape: string; size: string; kept: boolean; why: string }
/** Why a drafted panel is where it is (ergostat.question.placed). */
export interface Placed { panel: string; order: number; answers: string;
  /** the number of the plan's glance line it answers (none: it answers words of its own, or none) */
  glance?: number | null; rule: string; said: string; first: boolean }

/** A question, or an Inbox entry or a goal investigated (its own question, or `question` of it: one its role's
 *  candidate proposed, `suggested` naming it: ergostat/assist.py). */
export type Asking = { question?: string; investigate?: string; suggested?: string;
  /** "Start from this page": the page's panels as saved, given the drafter as a starting point */
  start?: PanelDef[];
  /** a query the owner started from (the Query page's Make a dashboard of this…) */
  hint?: { source: string; query: string } };

const MOST = 5;
const keyOf = (where: string) => `ergostat.page-drafts:${where}`;

function remembered(where: string): PageAnswer[] {
  try {
    const v = JSON.parse(localStorage.getItem(keyOf(where)) || "[]");
    return Array.isArray(v) ? v.filter((x) => x && typeof x.of === "string").slice(-MOST) : [];
  } catch { return []; }
}
function remember(where: string, all: PageAnswer[]) {
  try { localStorage.setItem(keyOf(where), JSON.stringify(all.slice(-MOST))); } catch { /* a convenience only */ }
}

export interface PageDrafter {
  busy: boolean;
  /** why nothing was drafted (AI off, an error), or null */
  error: string | null;
  answers: PageAnswer[];
  at: number;
  current: PageAnswer | null;
  /** asks: `how` new (a new question), regenerate (the same question, the rung above), fresh (the AI agent) */
  ask: (what: Asking, how: "new" | "regenerate" | "fresh") => Promise<PageAnswer | null>;
  /** steps back (-1) or on (+1) through the answers kept */
  step: (d: number) => PageAnswer | null;
  kept: (level: "item" | "kind" | "one" | "every" | "new", panels: PanelDef[], rung: string) => void;
  dropped: () => void;
  /** an Inbox entry's or a goal's investigation the page designer drafted already (`pages: auto`), shown when it is
   *  opened; null (and nothing said) when there is none */
  ready: (investigate: string) => Promise<PageAnswer | null>;
}

/** The drafter of one page: `where` its address (the answers kept per address), `place` its words for the ladder
 *  (`item:MATERIALIZATION`, `dashboard:NAME`, `new`), `system` and `bind` the page's words. */
export function usePageDraft(where: string, place: string, system: string, bind: Record<string, string>): PageDrafter {
  const { since } = useTime();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [answers, setAnswers] = useState<PageAnswer[]>(() => remembered(where));
  const [at, setAt] = useState(() => answers.length - 1);
  const going = useRef(false);
  const settled = useRef<Set<string>>(new Set());
  const current = at >= 0 && at < answers.length ? answers[at] : null;

  const ask = async (what: Asking, how: "new" | "regenerate" | "fresh") => {
    if (going.current) return null;
    going.current = true;
    setBusy(true);
    setError(null);
    const last = current;
    const again = how !== "new" && last ? { of: last.of, after: last.rung } : {};
    try {
      const got = await apiSend<PageAnswer>("page/draft", {
        ...(what.investigate ? { investigate: what.investigate, ...(what.question ? { question: what.question } : {}),
          ...(what.suggested ? { suggested: what.suggested } : {}) } : { question: what.question }),
        ...again, ...(how === "fresh" ? { fresh: true } : {}),
        ...(what.start?.length ? { start: what.start } : {}), ...(what.hint ? { hint: what.hint } : {}),
        system: system || undefined, bind, where, place,
      }, since ? { since } : {});
      if (!got.ok) { setError(got.error || "Nothing was drafted."); return null; }
      const all = [...answers, got].slice(-MOST);
      setAnswers(all);
      setAt(all.length - 1);
      remember(where, all);
      return got;
    } catch (e) {
      setError(String((e as Error).message || e));
      return null;
    } finally {
      going.current = false;
      setBusy(false);
    }
  };
  const ready = async (investigate: string) => {
    try {
      const got = await apiSend<PageAnswer>("page/draft", { investigate, ready: true, where, place });
      if (!got.ok) return null;
      const all = [...answers.filter((x) => x.of !== got.of), got].slice(-MOST);
      setAnswers(all);
      setAt(all.length - 1);
      return got;
    } catch { return null; }                          // (drafted already or not: the page stands as it is)
  };
  const step = (d: number) => {
    const n = Math.max(0, Math.min(answers.length - 1, at + d));
    setAt(n);
    return answers[n] || null;
  };
  const kept = (level: "item" | "kind" | "one" | "every" | "new", panels: PanelDef[], rung: string) => {
    if (!current || settled.current.has(current.of)) return;
    settled.current.add(current.of);
    apiSend("page/kept", { of: current.of, level, panels, rung, where }).catch(() => { /* the save stands */ });
  };
  const dropped = () => {
    if (!current || settled.current.has(current.of)) return;
    settled.current.add(current.of);
    apiSend("page/dropped", { of: current.of }).catch(() => { /* nothing to undo */ });
  };
  return { busy, error, answers, at, current, ask, step, kept, dropped, ready };
}

/** An answer in words: who answered (its rung), what it drafted, what it cost. */
export function answerWords(a: PageAnswer): string {
  const n = a.panels?.length || 0;
  const by = a.rung === "rule" ? "Already answered by a rule" : a.rung === "program"
    ? `A page you kept for a similar question${a.similar ? ` (“${a.similar.question}”)` : ""}`
    : `Drafted by ${a.block}, ${a.rung_words}`;
  const cost = a.cost_usd ? `, $${a.cost_usd.toFixed(2)}` : "";
  const turns = a.turns ? ` in ${a.turns} turn${a.turns === 1 ? "" : "s"}` : "";
  const drop = a.dropped?.length ? `; ${a.dropped.length} dropped (${a.dropped.map((x) => `${x.title}: ${x.why}`).join("; ")})` : "";
  const checked = a.checked?.words ? ` ${a.checked.words[0].toUpperCase()}${a.checked.words.slice(1)}.` : "";
  return `${by}: ${n} panel${n === 1 ? "" : "s"}${turns}${cost}${drop}.${checked}${a.said ? ` ${a.said}` : ""}`;
}

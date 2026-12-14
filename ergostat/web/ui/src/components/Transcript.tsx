import { createContext, Fragment, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Marked } from "marked";
import { apiGet, apiSend, isPublic } from "../lib/api";
import { stamp } from "../lib/format";
import { itemHref } from "../lib/hrefs";
import { materializationsOfId } from "../lib/routes";
import type { RecordEvent } from "./events";
import { ItemLink } from "./links";
import { Button } from "./ui";

/* C18, the Transcript (the Design Bible, D8): an AI session's record drawn as the conversation it was. It takes the
   log shape (S10) in its *transcript* profile, as the model query answers it (modelquery/answer.py `transcript`: a
   session's events oldest first, each claude.* one with its turn, each turn its tokens, model and cost) and draws:
   what the user and the assistant said as Markdown; each tool call one line (its name, then its command or key
   argument in mono) that opens to its input JSON, its result under it cut to `cut` lines; thinking folded to one line;
   a margin a turn (its number, tokens in and out, cost); while the session runs, a live tail. It fetches nothing. */

export interface Turn {
  turn: number; seq?: number; time?: number; tokens_in: number | null; tokens_out: number | null;
  cache_read: number | null; model?: string | null; cost: number | null;
  /** what the session held while the turn ran (chatnotes.py `frames`): a frame over the stretch, not a change */
  frames?: Frame[];
}
export interface Frame { item: string; how: string; via?: string; first?: boolean; last?: boolean }
export type TranscriptEvent = RecordEvent & { turn?: number };
export interface TranscriptAnswer {
  events: TranscriptEvent[]; turns?: Turn[]; total?: number; profile?: string | null;
  session?: { model?: string | null; state?: string | null; running?: boolean; agent?: string | null; resident?: boolean;
    /** a session ergostat only watched (Claude Code's own): no transcript copied, what it is known by instead */
    observed?: { observed_as?: string; turns?: number; prompt?: string; said?: string } };
}
export interface TranscriptOptions {
  fold?: { tools?: "line" | "open" | "hidden"; thinking?: "folded" | "shown" | "hidden" };
  cut?: number;
  margin?: string[];
  controls?: string[];
  links?: "ids" | "none";
  /** beside each tool call, a sidenote: the items its action changed, a link each, and the fields it changed (shown; none: shown);
   *  `{shown: true, correct: true}`: an inferred *refers to* note gains `right · not this` (the Bible proposal
   *  textlink-correct.md, the action set `correct`) */
  notes?: "shown" | "hidden" | { shown?: boolean; correct?: boolean };
  who?: Record<string, string>;
  order?: "oldest" | "newest";
  empty?: string;
  /** a box under the conversation that sends the owner's words to it (the Bible proposal transcript-send.md): `about`
   *  the page's word it is about (agent: its block; item; session), `placeholder` its grey words, `when` running (the
   *  box only while the session runs) or always */
  send?: { about: string; placeholder?: string; when?: "running" | "always" };
}

const MARGIN = ["turn", "tokens_in", "tokens_out", "cost"];
const CONTROLS = ["expand", "thinking", "raw"];

const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
/** An id of a kind the model knows (ergostat.model-change/b41e07, session/e02b): a link to its page. */
const ID = /\b[a-z][a-z0-9_.-]*\/[A-Za-z0-9_.:@-]+(?:\/[A-Za-z0-9_.:@-]+)*/g;
const known = (s: string) => s.length <= 200 && materializationsOfId(s).length > 0;

/** Markdown a session said: what it says is the model's or a tool's, so HTML in it is shown as text, a link only to
 *  http(s) or the page's own addresses, and (links: ids) an id in code a link to its page. */
function markdownOf(links: boolean) {
  return new Marked({
    renderer: {
      html({ text }) { return esc(text); },
      link({ href, tokens }) {
        const text = this.parser.parseInline(tokens);
        return /^(https?:\/\/|\/)/.test(href) ? `<a href="${esc(href)}">${text}</a>` : text;
      },
      image({ text }) { return esc(text || ""); },
      codespan({ text }) {
        const t = text.replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'");
        return links && known(t) ? `<a href="${esc(itemHref(t))}"><code>${esc(t)}</code></a>` : `<code>${esc(t)}</code>`;
      },
    },
  });
}

function Said({ text, links }: { text: string; links: boolean }) {
  const md = useMemo(() => markdownOf(links), [links]);
  const html = useMemo(() => md.parse(text || "", { async: false }) as string, [md, text]);
  return <div className="markdown transcript-md" dangerouslySetInnerHTML={{ __html: html }} />;
}

/** Plain text (a result, an input), its known ids links. */
function Linked({ text, links }: { text: string; links: boolean }) {
  if (!links) return <>{text}</>;
  const out: ReactNode[] = [];
  let at = 0;
  for (const m of text.matchAll(ID)) {
    if (!known(m[0])) continue;
    out.push(text.slice(at, m.index), <ItemLink key={m.index} id={m[0]} />);
    at = m.index! + m[0].length;
  }
  out.push(text.slice(at));
  return <>{out}</>;
}

/** A tool call's key argument: its command, its file, its pattern... else its first text. */
export function keyArgument(input: unknown): string {
  if (!input || typeof input !== "object") return input == null ? "" : String(input);
  const o = input as Record<string, unknown>;
  for (const k of ["command", "file_path", "path", "pattern", "url", "query", "prompt", "description", "skill"]) {
    if (typeof o[k] === "string" && o[k]) return String(o[k]).split("\n")[0];
  }
  const first = Object.values(o).find((v) => typeof v === "string" && v);
  return first ? String(first).split("\n")[0] : JSON.stringify(o);
}

const k = (n: number | null | undefined) => (n == null ? "–" : n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n));
const usd = (c: number | null | undefined) => (c == null ? "–" : `$${c.toFixed(3)}`);
/** Thinking's tokens, as its text's length gives them (about four characters a token: the record does not count them). */
const thinkingTokens = (text: string) => Math.max(1, Math.round(text.length / 4));

/** A resident's reply as the wrapper's own reader reads it (ergostat/resident/protocol.py `reply`, given by the model
 *  query's transcript): its words, and its protocol lines, each what it says (a status's verdict: the claim it became). */
export interface ReplyLine {
  kind: "status" | "answer" | "ask" | "claim"; raw: string; item?: string; is?: string; state?: string; on?: string;
  says?: string; message?: string; question?: string; about?: string; claim?: string; verdict?: string;
  /** the line's notes in the margin (chatnotes.py `replied`) */
  notes?: Note[];
}
export interface Reply { prose: string; lines: ReplyLine[] }

/** Which text a note is on: its session, its event, and its index in the event's messages or thinking (what a
 *  correction names). */
export interface At { session: string; event: string; message?: number; thinking?: number }
/** The owner's word on one link, as the page posts it (the action set `correct`: POST /api/textlink/correct). */
export type Correction = At & { item: string; says: "right" | "wrong" | "undo" };

type Part =
  | { kind: "said"; key: string; role: string; text: string; meta?: boolean; truncated?: boolean; reply?: Reply; notes?: Note[]; at?: At }
  | { kind: "thinking"; key: string; text: string; notes?: Note[]; at?: At }
  | { kind: "call"; key: string; name: string; input: unknown; head?: string; result?: Result; notes?: Note[] }
  | { kind: "result"; key: string; result: Result };
/** A note in the margin (chatnotes.py): an item, how it was linked (`id`: exact; `lease`: the session's hold on it,
 *  a frame; `seen`: seen afterwards; `refers`: what the words refer to, both inferred), `via` the link's words, and
 *  the fields it changed, before and after (folded from the events), or how its action ended. */
export interface Note {
  item: string; how: string; via?: string; action?: string; outcome?: string | null; confidence?: number;
  changes?: { field: string; from: unknown; to: unknown }[];
}
interface Result { text: string; error?: boolean; truncated?: boolean; bytes?: number; full?: { file?: string; line?: number } }

/** A turn's events as the parts drawn: each call paired with its result by its id (a result whose call is not here
 *  drawn alone). */
function partsOf(evs: TranscriptEvent[], calls: Map<string, Part & { kind: "call" }>): Part[] {
  const parts: Part[] = [];
  for (const e of evs) {
    const d = (e.data || {}) as Record<string, any>;
    const session = typeof e.item === "string" && e.item.startsWith("session/") ? e.item : null;
    (d.thinking || []).forEach((t: any, i: number) => parts.push({ kind: "thinking", key: `${e.id}:t${i}`, text: String(t.text || ""),
      ...(Array.isArray(t.notes) && t.notes.length ? { notes: t.notes as Note[] } : {}),
      ...(session ? { at: { session, event: e.id, thinking: i } } : {}) }));
    (d.messages || []).forEach((m: any, i: number) => parts.push({ kind: "said", key: `${e.id}:m${i}`, role: String(m.role || "assistant"),
      text: String(m.text || ""), meta: !!m.meta, truncated: !!m.truncated,
      ...(m.reply && Array.isArray(m.reply.lines) ? { reply: m.reply as Reply } : {}),
      ...(Array.isArray(m.notes) && m.notes.length ? { notes: m.notes as Note[] } : {}),
      ...(session ? { at: { session, event: e.id, message: i } } : {}) }));
    (d.tool_calls || []).forEach((c: any, i: number) => {
      const p = { kind: "call" as const, key: `${e.id}:c${i}`, name: String(c.name || "tool"), input: c.input, head: c.input_head,
        ...(Array.isArray(c.notes) && c.notes.length ? { notes: c.notes as Note[] } : {}) };
      if (c.id) calls.set(String(c.id), p);
      parts.push(p);
    });
    (d.tool_results || []).forEach((r: any, i: number) => {
      const res: Result = { text: String(r.text || ""), error: !!r.error, truncated: !!r.truncated, bytes: r.bytes, full: r.full };
      const call = r.tool_use_id ? calls.get(String(r.tool_use_id)) : undefined;
      if (call) call.result = res;
      else parts.push({ kind: "result", key: `${e.id}:r${i}`, result: res });
    });
  }
  return parts;
}

function Cut({ r, cut, all, links }: { r: Result; cut: number; all: boolean; links: boolean }) {
  const [open, setOpen] = useState(false);
  const lines = r.text.replace(/\n+$/, "").split("\n");
  const whole = all || open || lines.length <= cut;
  return (
    <>
      <pre className={`transcript-code${r.error ? " transcript-error" : ""}`} data-result>
        {r.error && <span className="transcript-failed">failed{"\n"}</span>}
        <Linked text={whole ? lines.join("\n") : lines.slice(0, cut).join("\n")} links={links} />
      </pre>
      {!whole && <button type="button" className="transcript-more" onClick={() => setOpen(true)}>{`Show all ${lines.length} lines`}</button>}
      {whole && r.truncated && <p className="muted small">{`The rest (${r.bytes ?? "more"} bytes) is in the session's file${r.full?.file ? `, ${r.full.file}:${r.full.line}` : ""}.`}</p>}
    </>
  );
}

const valueOf = (v: unknown) => v == null || v === "" ? "–" : typeof v === "string" ? v : JSON.stringify(v);

/** How a note was linked, in words (every note says it): by an id in the record (exact), by the session's hold on an
 *  item (a frame), seen afterwards or referred to (inferred, invariant 11: in italic). */
export function howOf(n: Note): string {
  if (n.how === "id") return n.via ? `by id, ${n.via}` : "by id";
  if (n.how === "lease") return n.via || "held";
  if (n.how === "seen") return "seen afterwards";
  if (n.how === "refers") return n.via === "owner" ? "refers to, you said" : n.via ? `refers to, ${n.via}` : "refers to";
  return n.how;
}
const INFERRED = new Set(["seen", "refers"]);

/** What the owner said of links on this page, until it is left (a text's link said wrong is no longer in the answer:
 *  its `undo` drawn in its place from here), and how a word is posted. Given by the Transcript when its notes take
 *  corrections (`notes: {correct: true}`) and the page may write. */
type Word = { says: "right" | "wrong" | "undone"; note: Note };
interface Correcting { said: Map<string, Word>; say: (at: At, note: Note, says: Correction["says"]) => void }
const CorrectingCx = createContext<Correcting | null>(null);
const textKey = (at: At) => `${at.event}|${at.thinking != null ? `t${at.thinking}` : `m${at.message ?? 0}`}|`;

function useCorrecting(post?: (c: Correction) => Promise<void>): Correcting | null {
  const [said, setSaid] = useState<Map<string, Word>>(() => new Map());
  if (!post) return null;
  const say = (at: At, note: Note, says: Correction["says"]) => {
    const k = textKey(at) + note.item;
    const was = said.get(k);
    const put = (w: Word | undefined) => setSaid((m) => { const n = new Map(m); if (w) n.set(k, w); else n.delete(k); return n; });
    put(says === "right" ? { says: "right", note } : says === "wrong" ? { says: "wrong", note }
      : was?.says === "wrong" ? undefined : { says: "undone", note });
    post({ ...at, item: note.item, says }).catch(() => put(was));     // (not recorded: as it was)
  };
  return { said, say };
}

/** The owner's two words on an inferred link (or `undo` on one he said), on the note's hover or focus: plain words in
 *  the note's small type, muted, no button chrome (invariant 13). */
function Words({ words }: { words: [string, () => void][] }) {
  return (
    <span className="transcript-note-correct" data-correct>
      {words.map(([w, go], i) => (
        <Fragment key={w}>{i > 0 && <span aria-hidden> · </span>}
          <button type="button" className="transcript-note-word" data-say={w} onClick={go}>{w}</button></Fragment>
      ))}
    </span>
  );
}

/** A call's (or a line's) notes, a sidenote level with it in a margin beside the conversation (owner, 2026-12-05: "as
 *  a margin to the right or left of the message, they are annotations on the message"; Tufte's sidenotes): each item a
 *  link and how it was linked, then each field it changed, `field  before → after`; plain small text in ink-2, no
 *  colour (invariant 13); an inferred one in italic. On a phone it folds back under the call. */
export function Notes({ notes, links, at }: { notes: Note[]; links: boolean; at?: At }) {
  const cx = useContext(CorrectingCx);
  const c = cx && at ? cx : null;
  const key = at ? textKey(at) : "";
  // (a link said wrong here: gone from the answer, its undo in its place until the page is left)
  const gone = c ? [...c.said.entries()].filter(([k, w]) => k.startsWith(key) && w.says === "wrong"
    && !notes.some((n) => n.item === w.note.item)).map(([, w]) => w.note) : [];
  if (!notes.length && !gone.length) return null;
  return (
    <div className="transcript-acted small" data-notes>
      {[...notes, ...gone].map((o) => {
        const w = c?.said.get(key + o.item);
        if (c && at && w?.says === "wrong") return (
          <div key={`${o.how}:${o.item}`} className="transcript-status" data-note-item={o.item} data-said="wrong"
            title={`${o.item}: you said not this`}>
            <Words words={[["undo", () => c.say(at, o, "undo")]]} />
          </div>
        );
        const declared = o.how === "refers" && (w?.says === "right" || (o.via === "owner" && w?.says !== "undone"));
        const shown = w?.says === "undone" && o.via === "owner" ? { ...o, via: undefined } : declared ? { ...o, via: "owner" } : o;
        const words: [string, () => void][] = !c || !at || o.how !== "refers" ? []
          : declared ? [["undo", () => c.say(at, o, "undo")]]
          : [["right", () => c.say(at, o, "right")], ["not this", () => c.say(at, o, "wrong")]];
        return (
        <div key={`${o.how}:${o.item}`} className={`transcript-status${INFERRED.has(o.how) && !declared ? " transcript-inferred" : ""}${words.length ? " transcript-correctable" : ""}`}
          data-note-item={o.item} data-how={o.how} data-said={declared ? "right" : undefined}
          tabIndex={words.length && !links ? 0 : undefined}>
          {links ? <ItemLink id={o.item} /> : o.item}
          {" "}<span className="transcript-note-how muted">{howOf(shown)}</span>
          {words.length > 0 && <>{" "}<Words words={words} /></>}
          {o.outcome && !(o.changes || []).length && <>{" "}<span className="transcript-acted-change">{o.outcome}</span></>}
          {(o.changes || []).map((c) => (
            <Fragment key={c.field}>{" "}<span className="transcript-acted-change" data-field={c.field}>
              <span className="muted">{c.field}</span>{"\u2002"}{valueOf(c.from)} → {valueOf(c.to)}
            </span></Fragment>
          ))}
        </div>
        );
      })}
    </div>
  );
}

/** What the session held over a stretch of its turns (owner, 2026-12-05: leases as a frame, "a very good heuristic"):
 *  a hairline down the margin the length of the stretch, one per item, and where the stretch begins the item, a link,
 *  and how it was held. A frame, not a change: it says nothing was done to the item. */
function Frames({ frames, links }: { frames: Frame[]; links: boolean }) {
  const begun = frames.filter((f) => f.first);
  return (
    <div className="transcript-frames small" data-frames>
      {frames.map((f, i) => (
        <span key={`${f.item}:${f.via}`} aria-hidden data-frame={f.item} style={{ left: `${i * 6}px` }}
          className={`transcript-frame${f.first ? "" : " transcript-frame-on"}${f.last ? "" : " transcript-frame-off"}`} />
      ))}
      {begun.length > 0 && (
        <div className="transcript-frame-labels">
          {begun.map((f) => (
            <div key={`${f.item}:${f.via}`} className="transcript-status" data-frame-label={f.item} data-how={f.how}>
              {links ? <ItemLink id={f.item} /> : f.item}{" "}<span className="transcript-note-how muted">{howOf(f as Note)}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function Call({ p, open, cut, all, links, noted }: { p: Part & { kind: "call" }; open: boolean; cut: number; all: boolean; links: boolean; noted: boolean }) {
  const [mine, setMine] = useState<boolean | null>(null);
  const shown = mine ?? open;
  const input = p.input !== undefined ? JSON.stringify(p.input, null, 2) : p.head ? `${p.head}…` : "";
  return (
    <div className={`transcript-call${noted && p.notes ? " transcript-call-noted" : ""}`} data-call={p.name}>
      {noted && p.notes && <Notes notes={p.notes} links={links} />}
      <button type="button" className="transcript-tool" aria-expanded={shown} onClick={() => setMine(!shown)}>
        <span aria-hidden>{shown ? "▾" : "▸"}</span>
        <span className="transcript-tool-name">{p.name}</span>
        <span className="transcript-tool-arg">{keyArgument(p.input ?? p.head)}</span>
      </button>
      {shown && <pre className="transcript-code" data-input><span className="muted">input{"\n"}</span>{input}</pre>}
      {p.result && <Cut r={p.result} cut={cut} all={all} links={links} />}
    </div>
  );
}

function Thinking({ text, shown, links }: { text: string; shown: boolean; links: boolean }) {
  const [mine, setMine] = useState<boolean | null>(null);
  const open = mine ?? shown;
  return (
    <>
      <button type="button" className="transcript-fold" aria-expanded={open} onClick={() => setMine(!open)}>
        {`${open ? "▾" : "▸"} Thinking, about ${thinkingTokens(text)} tokens`}
      </button>
      {open && <div className="transcript-thinking"><Said text={text} links={links} /></div>}
    </>
  );
}

function Margin({ t, show, last, running }: { t?: Turn; show: string[]; last: boolean; running: boolean }) {
  if (!t) return <div className="transcript-margin" />;
  const title = t.tokens_in == null ? undefined : `${t.tokens_in.toLocaleString()} in${t.cache_read ? ` (${t.cache_read.toLocaleString()} from the cache)` : ""}, `
    + `${(t.tokens_out ?? 0).toLocaleString()} out, ${t.cost == null ? "not priced" : `$${t.cost.toFixed(4)}`}${t.model ? ` at ${t.model}'s price (estimated)` : ""}`;
  return (
    <div className="transcript-margin" title={title} data-margin={t.turn}>
      {show.includes("turn") && <div>{`turn ${t.turn}`}</div>}
      {show.includes("time") && t.time != null && <div>{stamp(t.time)}</div>}
      {show.includes("tokens_in") && <div>{`in ${k(t.tokens_in)}`}</div>}
      {show.includes("tokens_out") && <div>{`out ${k(t.tokens_out)}`}</div>}
      {show.includes("cost") && <div>{`${usd(t.cost)}${last && running ? " so far" : ""}`}</div>}
      {last && running && <div className="transcript-running">running</div>}
    </div>
  );
}

/** Whether the bottom of `el` is on the screen (the reader is at the end). */
const atEnd = (el: HTMLElement | null) => !el || el.getBoundingClientRect().bottom <= window.innerHeight + 48;
/** Whether a scroll box is scrolled to within 48 px of its bottom (a chat follows new turns only then). */
const atBottom = (el: HTMLElement | null) => !el || el.scrollHeight - el.scrollTop - el.clientHeight <= 48;

/** A message of the owner's still waiting for the resident's next turn (the chat panel's `queue`): drawn grey after the
 *  last turn until it is a turn. */
export interface Waiting { id: string; text: string; ahead: number }

/** With `send:`, the transcript is a chat (the Bible proposal dialogs.md 6, transcript-send.md 3a): oldest at the top,
 *  in a scroll box of a fixed height (`height`; none: 560, the dialog's own in a dialog), what waits grey at its
 *  bottom, the box under it (drawn by its panel). */
export interface ChatLayout { height?: number; waiting?: Waiting[]; pending?: Pending[] }

export function Transcript({ answer, options = {}, live = false, chat, correct }: {
  answer: TranscriptAnswer; options?: TranscriptOptions; live?: boolean; chat?: ChatLayout;
  /** posts the owner's word on a link (the panel's action set `correct`); given, with `notes: {correct: true}`, the
   *  margin's inferred links take it */
  correct?: (c: Correction) => Promise<void>;
}) {
  const tools = options.fold?.tools ?? "line";
  const thinking = options.fold?.thinking ?? "folded";
  const cut = Number(options.cut) > 0 ? Number(options.cut) : 6;
  const margin = Array.isArray(options.margin) && options.margin.length ? options.margin : MARGIN;
  const controls = (Array.isArray(options.controls) ? options.controls : CONTROLS).filter((c) => !(chat && c === "follow"));
  const links = options.links !== "none";
  const notesOpt = options.notes;
  const notesShown = typeof notesOpt === "object" && notesOpt ? notesOpt.shown !== false : notesOpt !== "hidden";
  const preview = useContext(Previewing);
  const correcting = useCorrecting(notesShown && typeof notesOpt === "object" && notesOpt?.correct && correct
    && !preview && !isPublic() ? correct : undefined);
  const who = options.who || {};
  const running = !!answer.session?.running;
  const [expand, setExpand] = useState(false);
  const [showThinking, setShowThinking] = useState(thinking === "shown");
  const [raw, setRaw] = useState(false);
  const [follow, setFollow] = useState(true);
  const end = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const wasAtEnd = useRef(true);
  const [seen, setSeen] = useState<number | null>(null);

  const turns = useMemo(() => {
    const byTurn = new Map<number, TranscriptEvent[]>();
    for (const e of answer.events || []) {
      if (e.turn == null || !String(e.type).startsWith("claude.")) continue;
      byTurn.set(e.turn, [...(byTurn.get(e.turn) || []), e]);
    }
    const info = new Map((answer.turns || []).map((t) => [t.turn, t]));
    const calls = new Map<string, Part & { kind: "call" }>();
    const list = [...byTurn.entries()].sort((a, b) => a[0] - b[0])
      .map(([n, evs]) => ({ n, evs, info: info.get(n), parts: partsOf(evs, calls) }));
    return list;
  }, [answer]);
  const count = turns.length;
  const waiting = chat?.waiting || [];
  // (what waits already said in a turn's words: a turn took it, drawn there, not twice)
  const said = useMemo(() => (answer.events || []).map((e) => JSON.stringify(e.data || {})).join("\n"), [answer]);
  const quoted = (t: string) => JSON.stringify(t).slice(1, -1);
  // (what this page sent: drawn at once, until the record's turn has its words; a message sent twice is matched only
  // in what was recorded after it was sent)
  const pend = useMemo(() => (chat?.pending || []).filter((p) => {
    const after = (answer.events || []).filter((e) => !e.time || (e.time > 1e12 ? e.time : e.time * 1000) >= p.at - 5000);
    return !after.some((e) => JSON.stringify(e.data || {}).includes(quoted(p.text)));
  }), [chat?.pending, answer]);
  const waits = waiting.filter((w) => !said.includes(quoted(w.text)) && !pend.some((p) => p.text === w.text));
  // the owner's messages the turns gave, by id (an answer in a later turn says which it answers)
  const messages = useMemo(() => {
    const out = new Map<string, string>();
    for (const t of turns) for (const p of t.parts) {
      const b = p.kind === "said" && p.role === "user" ? batchOf(p.text) : null;
      b?.ids.forEach((id, i) => out.set(id, b.messages[i]));
    }
    return out;
  }, [turns]);

  useEffect(() => {                                    // B11: following, the end kept in view; else, what is new waits
    if (chat || !live || !running) return;
    const onScroll = () => { wasAtEnd.current = atEnd(end.current); if (wasAtEnd.current) setSeen(null); };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, [live, running, chat]);
  // a chat: opened at the newest, scrolled to the bottom once there is something to show
  const opened = useRef(false);
  useLayoutEffect(() => {
    if (!chat || opened.current || !count || !box.current) return;
    opened.current = true;
    box.current.scrollTop = box.current.scrollHeight;
  }, [chat, count]);
  const before = useRef(count);
  const tail = waits.length + pend.length + pend.filter((p) => p.answer).length;
  const waitsBefore = useRef(tail);
  useLayoutEffect(() => {
    const grew = count !== before.current, more = tail > waitsBefore.current;
    waitsBefore.current = tail;
    if (!grew && !more) return;
    const old = before.current;
    before.current = count;
    if (chat) {                                        // follows only while the reader is at the bottom
      if (wasAtEnd.current) { if (box.current) box.current.scrollTop = box.current.scrollHeight; }
      else if (grew && opened.current) setSeen((s) => s ?? old);
      return;
    }
    if (!live || !grew) return;
    if (follow && wasAtEnd.current) end.current?.scrollIntoView({ block: "end" });
    else setSeen((s) => s ?? old);
  }, [count, tail, live, follow, chat]);
  // (a chat: a turn still being said grows in place, and its answer is drawn into it: kept at the end while the reader
  // is there, whatever grew)
  useEffect(() => {
    const el = box.current;
    if (!chat || !el || typeof MutationObserver === "undefined") return;
    const o = new MutationObserver(() => { if (wasAtEnd.current) el.scrollTop = el.scrollHeight; });
    o.observe(el, { childList: true, subtree: true, characterData: true });
    return () => o.disconnect();
  }, [!!chat]);
  const onBoxScroll = () => { wasAtEnd.current = atBottom(box.current); if (wasAtEnd.current) setSeen(null); };
  const toEnd = () => {
    if (chat && box.current) box.current.scrollTop = box.current.scrollHeight;
    else end.current?.scrollIntoView({ block: "end" });
    wasAtEnd.current = true;
    setSeen(null);
  };

  const watched = answer.session?.observed;
  if (watched && !turns.length) return <Watched w={watched} running={running} />;
  const empty = options.empty || (running ? "Nothing said yet: the session has just started." : "The session said nothing.");
  if (!turns.length && !chat) return <p className="muted">{empty}</p>;
  const ordered = options.order === "newest" && !chat ? turns.slice().reverse() : turns;
  const newer = seen != null ? count - seen : 0;
  const lastN = turns.length ? turns[turns.length - 1].n : -1;
  const shownThinking = thinking !== "hidden";
  // (a margin for the calls' sidenotes, only when one has one)
  const noted = notesShown && turns.some((t) => t.parts.some((p) => (p.kind === "call" && tools !== "hidden" && !!p.notes)
    || (p.kind === "thinking" && thinking !== "hidden" && !!p.notes)
    || (p.kind === "said" && (!!p.notes || !!p.reply?.lines.some((l) => l.notes && l.notes.length)))) || !!t.info?.frames?.length)
    || (notesShown && !!correcting && [...correcting.said.values()].some((w) => w.says === "wrong"));
  // (a text whose links were all said wrong here keeps its margin: their undo stands in their place)
  const notesFor = (n: Note[] | undefined, at: At | undefined) => n?.length ? n : correcting && at
    && [...correcting.said].some(([k, w]) => w.says === "wrong" && k.startsWith(textKey(at))) ? [] : n;
  // (in a chat, its name with its rung, invariant 4: a session's words are an AI agent's)
  const named0 = who.assistant ?? answer.session?.agent ?? null;
  const agent = chat && named0 && !who.assistant ? `${named0}, AI agent` : named0;
  const body = (
    <>
      {!turns.length && <p className="muted">{empty}</p>}
      {answer.total != null && answer.total > (answer.events || []).length && (
        <p className="muted small">{`The newest ${(answer.events || []).length} of its ${answer.total} events.`}</p>
      )}
      {ordered.map(({ n, evs, info, parts }) => {
        // (a resident's turn: its words under its name once, the owner's messages it answers read from the batch)
        const asked = new Set(parts.flatMap((p) => p.kind === "said" && p.role === "user" ? (batchOf(p.text)?.ids ?? []) : []));
        let named = false;
        return (
        <div key={n} className="transcript-turn" data-turn={n}
          style={noted && info?.frames?.length ? { ["--frames-w" as string]: `${info.frames.length * 6 + 6}px` } : undefined}>
          <div className="transcript-body">
            {raw ? <pre className="transcript-code" data-raw>{JSON.stringify(evs, null, 2)}</pre> : parts.map((p) => {
              if (p.kind === "said") {
                const batch = p.role === "user" && !p.meta ? batchOf(p.text) : null;
                if (batch) return <BatchLine key={p.key} b={batch} text={p.text} you={who.user ?? "you"} links={links} />;
                if (p.reply && !p.meta) {
                  const name = named ? null : agent;
                  named = true;
                  return <ReplyView key={`${p.key}:${expand}`} r={p.reply} who={name} asked={asked} messages={messages}
                    open={expand} links={links} noted={notesShown} notes={notesFor(p.notes, p.at)} at={p.at} />;
                }
                const label = p.meta ? "the harness, in the user's name" : who[p.role] ?? (p.role === "user" ? "user"
                  : p.role === "assistant" && chat && !named ? agent : null);
                if (p.role === "assistant" && !p.meta) named = true;
                return (
                  <Fragment key={p.key}>
                    {label && <div className="transcript-who">{label}</div>}
                    {p.meta ? <HarnessNote text={p.text} links={links} />
                      : <div className={`${p.role === "user" ? "transcript-you" : "transcript-them"}${noted && notesFor(p.notes, p.at) ? " transcript-call-noted" : ""}`}>
                        {noted && notesFor(p.notes, p.at) && <Notes notes={notesFor(p.notes, p.at)!} links={links} at={p.at} />}<Said text={p.text} links={links} /></div>}
                  </Fragment>
                );
              }
              if (p.kind === "thinking") return !shownThinking ? null : noted && notesFor(p.notes, p.at)
                ? <div key={`${p.key}:${showThinking || expand}`} className="transcript-call-noted"><Notes notes={notesFor(p.notes, p.at)!} links={links} at={p.at} />
                  <Thinking text={p.text} shown={showThinking || expand} links={links} /></div>
                : <Thinking key={`${p.key}:${showThinking || expand}`} text={p.text} shown={showThinking || expand} links={links} />;
              if (p.kind === "call") return tools === "hidden" ? null
                : <Call key={`${p.key}:${expand}`} p={p} open={expand || tools === "open"} cut={cut} all={expand} links={links} noted={notesShown} />;
              return <Cut key={`${p.key}:${expand}`} r={p.result} cut={cut} all={expand} links={links} />;
            })}
          </div>
          {noted && info?.frames?.length ? <Frames frames={info.frames} links={links} /> : null}
          {margin.length > 0 && <Margin t={info} show={margin} last={n === lastN} running={running} />}
        </div>
        );
      })}
      {chat && waits.map((w) => (
        <div key={w.id} className="transcript-turn transcript-waiting" data-waiting={w.id}>
          <div className="transcript-body">
            <div className="transcript-who transcript-who-you">{who.user ?? "you"}</div>
            <div className="transcript-you"><Said text={w.text} links={links} /></div>
            <p className="transcript-state" data-state="waiting">{`waiting for its answer${w.ahead > 0 ? ` · ${w.ahead} ahead of it` : ""}`}</p>
          </div>
          {margin.length > 0 && <div className="transcript-margin" />}
        </div>
      ))}
      {chat && pend.map((p) => (
        <div key={p.key} className="transcript-turn transcript-waiting" data-waiting={p.id || p.key} data-pending={p.state}>
          <div className="transcript-body">
            <div className="transcript-who transcript-who-you">{who.user ?? "you"}</div>
            <div className="transcript-you"><Said text={p.text} links={links} /></div>
            {p.state === "failed"
              ? <p className="transcript-state lvl-error" data-sent data-state="failed">{p.error}</p>
              : p.state === "sending" ? <p className="transcript-state" data-state="sending">sending…</p>
              : !p.answer ? <p className="transcript-state" data-sent data-state="waiting">{`waiting for its answer${p.outcome ? ` · ${p.outcome}` : ""}`}</p>
              : (
                <div className="transcript-them" data-answer>
                  <div className="transcript-who">{p.answer.by}</div>
                  <Said text={p.answer.says} links={links} />
                </div>
              )}
          </div>
          {margin.length > 0 && <div className="transcript-margin" />}
        </div>
      ))}
      <div ref={end} />
      {newer > 0 && (
        <button type="button" className="transcript-new" data-new-turns onClick={toEnd}>
          {chat ? `${newer} new turn${newer === 1 ? "" : "s"} ↓` : `${newer} new turn${newer === 1 ? "" : "s"} below`}
        </button>
      )}
    </>
  );
  return (
    <CorrectingCx.Provider value={correcting}>
    <div className={`transcript${chat ? " transcript-chat" : ""}${noted ? " transcript-noted" : ""}`} data-turns={count}>
      {controls.length > 0 && (
        <div className="transcript-controls small">
          {controls.includes("expand") && <Button variant={expand ? "on" : "ghost"} aria-pressed={expand} onClick={() => setExpand(!expand)}>Expand all</Button>}
          {controls.includes("thinking") && shownThinking && <Button variant={showThinking ? "on" : "ghost"} aria-pressed={showThinking}
            onClick={() => setShowThinking(!showThinking)}>Show its thinking</Button>}
          {controls.includes("raw") && <Button variant={raw ? "on" : "ghost"} aria-pressed={raw} onClick={() => setRaw(!raw)}>Raw JSON</Button>}
          {live && running && controls.includes("follow") && <Button variant={follow ? "on" : "ghost"} aria-pressed={follow} onClick={() => setFollow(!follow)}>Follow</Button>}
        </div>
      )}
      {chat ? (
        <div ref={box} className="transcript-scroll" data-chat-scroll onScroll={onBoxScroll}
          style={{ ["--chat-h" as string]: `${chat.height && chat.height > 0 ? chat.height : 560}px` }}>{body}</div>
      ) : body}
      {chat && <p className="sr-only" aria-live="polite" data-chat-live>{newer > 0 ? `${newer} new turn${newer === 1 ? "" : "s"} below` : ""}</p>}
      {!chat && live && running && newer === 0 && <p className="muted small">Following: new turns appear here as they are recorded.</p>}
    </div>
    </CorrectingCx.Provider>
  );
}

/** A resident's turn as the harness gave it (ergostat/resident/batch.py `text`): its number, why it woke, the owner's
 *  messages in it, the items it is given and those with something new. */
export interface Batch { turn: number; why: string; messages: string[]; ids: string[]; events: number; items: number; fresh: string[] }

/** The harness's turn prompt read back (none: a user's words of any other kind). */
export function batchOf(text: string): Batch | null {
  const m = /^Turn (\d+) of [^(\n]+ \(woken by: ([^)]*)\)\./.exec(text || "");
  if (!m) return null;
  const lines = text.split("\n");
  const messages: string[] = [], ids: string[] = [], fresh: string[] = [];
  let part = "", events = 0, items = 0;
  for (const l of lines) {
    if (l.startsWith("## ")) { part = l; const n = /^## Items you are responsible for: (\d+)/.exec(l); if (n) items = Number(n[1]); continue; }
    if (part.startsWith("## From the owner")) {
      const w = /^- (\S+) from .*? at \S+: (.*)$/.exec(l);        // (- ID from WHO at HH:MM:SS: WORDS)
      if (w) { ids.push(w[1]); messages.push(w[2]); }
    } else if (part.startsWith("## Items")) {
      const id = /^- (\S+) \[/.exec(l);
      if (id && / NEW to you/.test(l)) fresh.push(id[1]);
      if (/^ {2}since your last turn:/.test(l)) {
        events++;
        const cur = [...lines.slice(0, lines.indexOf(l))].reverse().find((x) => /^- \S+ \[/.test(x));
        const at = cur && /^- (\S+) \[/.exec(cur)?.[1];
        if (at && !fresh.includes(at)) fresh.push(at);
      }
    } else if (part.startsWith("## Also happened") && l.startsWith("- ")) events++;
  }
  return { turn: Number(m[1]), why: m[2], messages, ids, events, items, fresh };
}

/** The harness's turn prompt folded to one line (the owner's, 2026-12-04: the batch is context, the owner's words and
 *  the agent's answers the conversation): what woke it, the owner's own words quoted under *you*, the batch a click away. */
function BatchLine({ b, text, you, links }: { b: Batch; text: string; you: string; links: boolean }) {
  const [open, setOpen] = useState(false);
  const woke = b.events > 0 ? `woken by ${b.events} event${b.events === 1 ? "" : "s"}${b.fresh.length ? ` (${b.fresh.slice(0, 3).join(", ")}${b.fresh.length > 3 ? ", ..." : ""})` : ""}`
    : `woken by ${b.why || "its schedule"}`;
  const line = [woke, b.messages.length ? (b.messages.length === 1 ? "your message" : `your ${b.messages.length} messages`) : "",
    `${b.items} item${b.items === 1 ? "" : "s"}`].filter(Boolean).join(" · ");
  return (
    <div className="transcript-batch" data-batch={b.turn}>
      <button type="button" className="transcript-fold" aria-expanded={open} onClick={() => setOpen(!open)}>
        {`${open ? "▾" : "▸"} ${line}`}
      </button>
      {open && <pre className="transcript-code" data-batch-text>{text}</pre>}
      {b.messages.map((m, i) => (
        <Fragment key={i}>
          <div className="transcript-who transcript-who-you">{you}</div>
          <div className="transcript-you"><Said text={m} links={links} /></div>
        </Fragment>
      ))}
    </div>
  );
}

/** A status's `is` in words: done (now its state), waiting on whom, declined. */
function isWords(l: ReplyLine): string {
  if (l.is === "waiting") return l.on ? `waiting on ${l.on}` : "waiting";
  if (l.is === "done") return l.state ? `done, now ${l.state}` : "done";
  return l.is || "";
}

/** A claim's verdict as a word: contradicted in red with its word (invariant 13: red only with the word), the others
 *  in ink (verified) or grey (unchecked; made: not checked yet). */
function Verdict({ l }: { l: ReplyLine }) {
  if (!l.verdict) return null;
  const word = l.verdict === "made" ? "checking" : l.verdict;
  const cls = l.verdict === "contradicted" ? "lvl-error" : l.verdict === "verified" ? undefined : "muted";
  return <span className={`transcript-verdict${cls ? ` ${cls}` : ""}`} data-verdict={l.verdict}>
    {l.claim ? <ItemLink id={l.claim}>{word}</ItemLink> : word}</span>;
}

/** A resident's reply (C18, the owner's 2026-12-04: "I don't want to read JSON"): its words as said; each answer to
 *  the owner its words, as the reply to the message it names; each status one line (the item, what it is, what it
 *  says, the claim's verdict); an ask the question it put; the lines as written a click away ("show raw"). */
function ReplyView({ r, who, asked, messages, open, links, noted, notes, at }: {
  r: Reply; who: string | null; asked: Set<string>; messages: Map<string, string>; open: boolean; links: boolean; noted: boolean;
  notes?: Note[]; at?: At;
}) {
  const note = (l: ReplyLine) => noted && l.notes && l.notes.length ? <Notes notes={l.notes} links={links} /> : null;
  const cls = (l: ReplyLine, base: string) => noted && l.notes && l.notes.length ? `${base} transcript-call-noted` : base;
  const [raw, setRaw] = useState(open);
  const sep = <span className="muted" aria-hidden> · </span>;
  return (
    <div className="transcript-reply transcript-them" data-reply>
      {who && <div className="transcript-who" data-who>{who}</div>}
      {r.prose.trim() && (noted && notes ? <div className="transcript-call-noted"><Notes notes={notes} links={links} at={at} /><Said text={r.prose} links={links} /></div>
        : <Said text={r.prose} links={links} />)}
      {r.lines.map((l, i) => {
        if (l.kind === "answer") {
          const to = l.message && !asked.has(l.message) ? messages.get(l.message) : undefined;
          return (
            <div key={i} className={cls(l, "transcript-answer")} data-answer={l.message || ""}>
              {note(l)}
              {to != null && <p className="muted small">{`answering your “${to.length > 80 ? `${to.slice(0, 80)}…` : to}”`}</p>}
              <Said text={l.says || ""} links={links} />
            </div>
          );
        }
        if (l.kind === "status") return (
          <div key={i} className={cls(l, "transcript-status small")} data-status={l.item} data-is={l.is}>
            {note(l)}
            {links ? <ItemLink id={l.item} /> : l.item}{sep}<span>{isWords(l)}</span>
            {l.says && <>{sep}<span className="transcript-status-says"><Linked text={l.says} links={links} /></span></>}
            {l.verdict && <>{sep}<Verdict l={l} /></>}
          </div>
        );
        if (l.kind === "ask") return (
          <div key={i} className="transcript-status small" data-ask={l.item || ""}>
            {l.item && <>{links ? <ItemLink id={l.item} /> : l.item}{sep}</>}<span>asks you</span>{sep}
            <span className="transcript-status-says"><Linked text={l.question || ""} links={links} /></span>
          </div>
        );
        return (
          <div key={i} className="transcript-status small" data-claim-line>
            <span>claims</span>{sep}<span className="transcript-status-says"><Linked text={l.says || ""} links={links} /></span>
          </div>
        );
      })}
      <button type="button" className="transcript-fold" aria-expanded={raw} data-show-raw onClick={() => setRaw(!raw)}>
        {`${raw ? "▾ hide raw" : "▸ show raw"} (${r.lines.length} line${r.lines.length === 1 ? "" : "s"})`}
      </button>
      {raw && <pre className="transcript-code" data-reply-raw>{r.lines.map((l) => l.raw).join("\n")}</pre>}
    </div>
  );
}

/** A line the harness wrote in the user's name: folded, as it was not said by anyone. */
function HarnessNote({ text, links }: { text: string; links: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" className="transcript-fold" aria-expanded={open} onClick={() => setOpen(!open)}>
        {`${open ? "▾" : "▸"} A note, ${text.split("\n").length} lines`}
      </button>
      {open && <Said text={text} links={links} />}
    </>
  );
}

/** A session ergostat only watched (Claude Code's own, `observed_as`): its conversation stays in Claude Code's files,
 *  never copied, so what it was asked, its turns and its last words say what is known of it, and no send box: no
 *  message from here reaches it. */
function Watched({ w, running }: { w: NonNullable<NonNullable<TranscriptAnswer["session"]>["observed"]>; running: boolean }) {
  const turns = typeof w.turns === "number" ? `${w.turns.toLocaleString()} turn${w.turns === 1 ? "" : "s"}` : null;
  return (
    <div className="transcript-watched" data-watched>
      <p className="muted small">{`Watched, not run by ergostat: its conversation stays in Claude Code's own files and is not copied here${turns ? `; ${running ? "so far" : "it took"} ${turns}` : ""}. No message from here reaches it.`}</p>
      {w.prompt && <p><span className="muted small">Asked </span>{w.prompt}</p>}
      {w.said && <p><span className="muted small">{running ? "Its latest words " : "Its last words "}</span>{w.said}</p>}
    </div>
  );
}

/** What a message is about, from the page's word `send.about` names: an agent's block (`block.NAME`), an item, a
 *  session's id. */
export function aboutOf(word: string, value: string | undefined): string | null {
  if (!value) return null;
  return word === "agent" ? `block.${value}` : value;
}

/** A panel drawn as a preview, not live (the panel editor's preview, a dashboard or the Query page's canvas while it is
 *  edited, the Query page's box): nothing in it acts on the world, so a send box is drawn but sends nothing. */
export const Previewing = createContext(false);

/** A message of the owner's as the page knows it from the moment Send is pressed (the owner, 2026-12-05: "when I send a
 *  message it doesn't show up in the chat until after the agent has responded"): drawn at once under *you* in the
 *  conversation (sending, then waiting for its answer), then followed (GET /api/messages?id=) until it is answered, its
 *  answer drawn under it as soon as it is recorded; once the session's record has the owner's words, the record's turn
 *  draws them and this goes. */
export interface Pending {
  key: string; text: string; at: number;
  state: "sending" | "waiting" | "answered" | "failed";
  id?: string; outcome?: string; error?: string; answer?: { by: string; says: string }; answered?: number;
}

/** The owner's messages sent from this box, each followed until it is answered (10 minutes at most); `onSent` asks the
 *  conversation again (as each is sent, and as each is answered). `busy`: one is on its way or was just answered (its
 *  panel asks live meanwhile, so the turn that answers it is drawn without a reload). */
export function usePending(onSent: () => void) {
  const [pending, setPending] = useState<Pending[]>([]);
  const ask = useRef(onSent);
  ask.current = onSent;
  const set = (key: string, p: Partial<Pending>) => setPending((all) => all.map((x) => (x.key === key ? { ...x, ...p } : x)));
  const open = pending.filter((p) => p.state === "waiting" && p.id && Date.now() - p.at < 600_000);
  const ids = open.map((p) => `${p.key}=${p.id}`).join(",");
  useEffect(() => {
    if (!ids) return;
    let stop = false;
    const look = async () => {
      for (const p of open) {
        if (stop) return;
        try {
          const got = await apiGet<any>("messages", { id: p.id });
          const m = got?.messages?.[0];
          const a = Array.isArray(m?.answers) ? m.answers[m.answers.length - 1] : m?.answers;
          if (m?.state === "answered" && a?.says) {
            // (an answer from a session is an AI agent's: its block, its rung, the session it was said in)
            set(p.key, { state: "answered", answered: Date.now(), answer: { by: a.session ? `${a.by || "its agent"}, AI agent, in ${a.session}` : String(a.by || "it"), says: String(a.says) } });
            ask.current();
          } else if (m?.outcome) set(p.key, { outcome: String(m.outcome) });
        } catch { /* (asked again at the next look) */ }
      }
      if (!stop) timer = window.setTimeout(look, 1500);
    };
    let timer = window.setTimeout(look, 600);
    return () => { stop = true; window.clearTimeout(timer); };
  }, [ids]);
  const [, tick] = useState(0);                          // (answered a moment ago: the panel asks a little longer)
  const last = Math.max(0, ...pending.map((p) => p.answered || 0));
  useEffect(() => {
    if (!last) return;
    const t = window.setTimeout(() => tick((n) => n + 1), Math.max(0, last + 20_000 - Date.now()) + 50);
    return () => window.clearTimeout(t);
  }, [last]);
  const post = async (text: string, about: string) => {
    const key = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    setPending((all) => [...all, { key, text, at: Date.now(), state: "sending" }]);
    try {
      const m = await apiSend<any>("message", { text, about });
      if (m?.state === "unrouted") set(key, { state: "failed", error: `not delivered: ${m?.outcome || "nothing it is about takes messages"}` });
      else set(key, { state: "waiting", id: m?.id ? String(m.id) : undefined, outcome: m?.outcome });
    } catch (e: any) {
      set(key, { state: "failed", error: `not sent: ${String(e?.message || e)}` });
    }
    ask.current();
  };
  const busy = pending.some((p) => p.state === "sending" || p.state === "waiting") || Date.now() - last < 20_000;
  return { pending, post, busy };
}

/** C18's box (`send:`): the owner's words, sent as a message about what the page is of (POST /api/message: an
 *  ergostat.message, routed to the work it is about and delivered to its running session as its next turn). One
 *  hairline-framed box the conversation's width: the textarea, two lines growing with the words to eight, and under
 *  them inside the frame "↵ sends · ⇧↵ a new line" (grey) and Send at the right; the accent only on focus. Enter sends
 *  (Cmd or Ctrl+Enter too), Shift+Enter is a new line. What it sent is drawn in the conversation at once (`post`, from
 *  usePending). A resident's session that ended is `reachable`: a message to it takes it up again. */
export function SendBox({ about, placeholder, running, when, post, reachable }: {
  about: string | null; placeholder?: string; running: boolean; when?: "running" | "always";
  post: (text: string, about: string) => Promise<void>; reachable?: boolean;
}) {
  const [text, setText] = useState("");
  const preview = useContext(Previewing);
  const area = useRef<HTMLTextAreaElement>(null);
  useLayoutEffect(() => {                              // grows with its words, two lines to eight (then it scrolls)
    const el = area.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [text]);
  if (isPublic() || !about) return null;
  if (when !== "always" && !running && !reachable) {
    return <p className="muted small transcript-send-off" data-send-off>Its session is not running: a message sent now waits for its next run.</p>;
  }
  const send = () => {
    const t = text.trim();
    if (!t || preview) return;
    setText("");                                       // (drawn in the conversation at once, under you)
    void post(t, about);
  };
  return (
    <div className={`transcript-send${preview ? " transcript-send-preview" : ""}`} data-send>
      <div className="transcript-send-box">
        <textarea ref={area} rows={2} value={text} disabled={preview} placeholder={placeholder || "Say something"}
          aria-label={placeholder || "Say something"}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key !== "Enter" || e.shiftKey || e.altKey || e.nativeEvent.isComposing) return;
            e.preventDefault();
            send();
          }} />
        <div className="transcript-send-foot">
          <span className="transcript-send-hint" data-send-preview={preview || undefined}>
            {preview ? "Sending is off in a preview." : "↵ sends · ⇧↵ a new line"}</span>
          <Button onClick={send} disabled={preview || !text.trim()}>Send</Button>
        </div>
      </div>
    </div>
  );
}

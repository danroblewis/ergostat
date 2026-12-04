import { createContext, Fragment, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Marked } from "marked";
import { apiSend, isPublic } from "../lib/api";
import { stamp } from "../lib/format";
import { itemHref } from "../lib/hrefs";
import { projectionsOfId } from "../lib/routes";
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
}
export type TranscriptEvent = RecordEvent & { turn?: number };
export interface TranscriptAnswer {
  events: TranscriptEvent[]; turns?: Turn[]; total?: number; profile?: string | null;
  session?: { model?: string | null; state?: string | null; running?: boolean };
}
export interface TranscriptOptions {
  fold?: { tools?: "line" | "open" | "hidden"; thinking?: "folded" | "shown" | "hidden" };
  cut?: number;
  margin?: string[];
  controls?: string[];
  links?: "ids" | "none";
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
const known = (s: string) => s.length <= 200 && projectionsOfId(s).length > 0;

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

type Part =
  | { kind: "said"; key: string; role: string; text: string; meta?: boolean; truncated?: boolean }
  | { kind: "thinking"; key: string; text: string }
  | { kind: "call"; key: string; name: string; input: unknown; head?: string; result?: Result }
  | { kind: "result"; key: string; result: Result };
interface Result { text: string; error?: boolean; truncated?: boolean; bytes?: number; full?: { file?: string; line?: number } }

/** A turn's events as the parts drawn: each call paired with its result by its id (a result whose call is not here
 *  drawn alone). */
function partsOf(evs: TranscriptEvent[], calls: Map<string, Part & { kind: "call" }>): Part[] {
  const parts: Part[] = [];
  for (const e of evs) {
    const d = (e.data || {}) as Record<string, any>;
    (d.thinking || []).forEach((t: any, i: number) => parts.push({ kind: "thinking", key: `${e.id}:t${i}`, text: String(t.text || "") }));
    (d.messages || []).forEach((m: any, i: number) => parts.push({ kind: "said", key: `${e.id}:m${i}`, role: String(m.role || "assistant"),
      text: String(m.text || ""), meta: !!m.meta, truncated: !!m.truncated }));
    (d.tool_calls || []).forEach((c: any, i: number) => {
      const p = { kind: "call" as const, key: `${e.id}:c${i}`, name: String(c.name || "tool"), input: c.input, head: c.input_head };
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

function Call({ p, open, cut, all, links }: { p: Part & { kind: "call" }; open: boolean; cut: number; all: boolean; links: boolean }) {
  const [mine, setMine] = useState<boolean | null>(null);
  const shown = mine ?? open;
  const input = p.input !== undefined ? JSON.stringify(p.input, null, 2) : p.head ? `${p.head}…` : "";
  return (
    <div className="transcript-call" data-call={p.name}>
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

export function Transcript({ answer, options = {}, live = false }: { answer: TranscriptAnswer; options?: TranscriptOptions; live?: boolean }) {
  const tools = options.fold?.tools ?? "line";
  const thinking = options.fold?.thinking ?? "folded";
  const cut = Number(options.cut) > 0 ? Number(options.cut) : 6;
  const margin = Array.isArray(options.margin) && options.margin.length ? options.margin : MARGIN;
  const controls = Array.isArray(options.controls) ? options.controls : CONTROLS;
  const links = options.links !== "none";
  const who = options.who || {};
  const running = !!answer.session?.running;
  const [expand, setExpand] = useState(false);
  const [showThinking, setShowThinking] = useState(thinking === "shown");
  const [raw, setRaw] = useState(false);
  const [follow, setFollow] = useState(true);
  const end = useRef<HTMLDivElement>(null);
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

  useEffect(() => {                                    // B11: following, the end kept in view; else, what is new waits
    if (!live || !running) return;
    const onScroll = () => { wasAtEnd.current = atEnd(end.current); if (wasAtEnd.current) setSeen(null); };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, [live, running]);
  const before = useRef(count);
  useEffect(() => {
    if (!live || count === before.current) return;
    const old = before.current;
    before.current = count;
    if (follow && wasAtEnd.current) end.current?.scrollIntoView({ block: "end" });
    else setSeen((s) => s ?? old);
  }, [count, live, follow]);

  if (!turns.length) return <p className="muted">{options.empty || (running ? "Nothing said yet: the session has just started." : "The session said nothing.")}</p>;
  const ordered = options.order === "newest" ? turns.slice().reverse() : turns;
  const newer = seen != null ? count - seen : 0;
  const lastN = turns[turns.length - 1].n;
  const shownThinking = thinking !== "hidden";
  return (
    <div className="transcript" data-turns={count}>
      {controls.length > 0 && (
        <div className="transcript-controls small">
          {controls.includes("expand") && <Button variant={expand ? "on" : "ghost"} aria-pressed={expand} onClick={() => setExpand(!expand)}>Expand all</Button>}
          {controls.includes("thinking") && shownThinking && <Button variant={showThinking ? "on" : "ghost"} aria-pressed={showThinking}
            onClick={() => setShowThinking(!showThinking)}>Show its thinking</Button>}
          {controls.includes("raw") && <Button variant={raw ? "on" : "ghost"} aria-pressed={raw} onClick={() => setRaw(!raw)}>Raw JSON</Button>}
          {live && running && controls.includes("follow") && <Button variant={follow ? "on" : "ghost"} aria-pressed={follow} onClick={() => setFollow(!follow)}>Follow</Button>}
        </div>
      )}
      {answer.total != null && answer.total > (answer.events || []).length && (
        <p className="muted small">{`The newest ${(answer.events || []).length} of its ${answer.total} events.`}</p>
      )}
      {ordered.map(({ n, evs, info, parts }) => (
        <div key={n} className="transcript-turn" data-turn={n}>
          <div className="transcript-body">
            {raw ? <pre className="transcript-code" data-raw>{JSON.stringify(evs, null, 2)}</pre> : parts.map((p) => {
              if (p.kind === "said") {
                const label = p.meta ? "the harness, in the user's name" : who[p.role] ?? (p.role === "user" ? "user" : null);
                return (
                  <Fragment key={p.key}>
                    {label && <div className="transcript-who">{label}</div>}
                    {p.meta ? <HarnessNote text={p.text} links={links} /> : <Said text={p.text} links={links} />}
                  </Fragment>
                );
              }
              if (p.kind === "thinking") return shownThinking ? <Thinking key={`${p.key}:${showThinking || expand}`} text={p.text} shown={showThinking || expand} links={links} /> : null;
              if (p.kind === "call") return tools === "hidden" ? null
                : <Call key={`${p.key}:${expand}`} p={p} open={expand || tools === "open"} cut={cut} all={expand} links={links} />;
              return <Cut key={`${p.key}:${expand}`} r={p.result} cut={cut} all={expand} links={links} />;
            })}
          </div>
          {margin.length > 0 && <Margin t={info} show={margin} last={n === lastN} running={running} />}
        </div>
      ))}
      <div ref={end} />
      {newer > 0 && (
        <button type="button" className="transcript-new" onClick={() => { end.current?.scrollIntoView({ block: "end" }); setSeen(null); }}>
          {`${newer} new turn${newer === 1 ? "" : "s"} below`}
        </button>
      )}
      {live && running && newer === 0 && <p className="muted small">Following: new turns appear here as they are recorded.</p>}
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

/** What a message is about, from the page's word `send.about` names: an agent's block (`block.NAME`), an item, a
 *  session's id. */
export function aboutOf(word: string, value: string | undefined): string | null {
  if (!value) return null;
  return word === "agent" ? `block.${value}` : value;
}

/** A panel drawn as a preview, not live (the panel editor's preview, a dashboard or the Query page's canvas while it is
 *  edited, the Query page's box): nothing in it acts on the world, so a send box is drawn but sends nothing. */
export const Previewing = createContext(false);

/** C18's box (`send:`): the owner's words, sent as a message about what the page is of (POST /api/message: an
 *  ergostat.message, routed to the work it is about and delivered to its running session as its next turn). A plain
 *  textarea and a Send button; Cmd or Ctrl+Enter sends; under it, what the write answered. */
export function SendBox({ about, placeholder, running, when, onSent }: {
  about: string | null; placeholder?: string; running: boolean; when?: "running" | "always"; onSent: () => void;
}) {
  const [text, setText] = useState("");
  const [said, setSaid] = useState<{ ok: boolean; words: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const preview = useContext(Previewing);
  if (isPublic() || !about) return null;
  if (when !== "always" && !running) {
    return <p className="muted small transcript-send-off" data-send-off>Its session is not running: a message sent now waits for its next run.</p>;
  }
  const send = async () => {
    const t = text.trim();
    if (!t || busy || preview) return;
    setBusy(true);
    try {
      const m = await apiSend<any>("message", { text: t, about });
      setText("");
      setSaid({ ok: true, words: `Sent: ${m?.outcome || m?.state || "received"}.` });
      onSent();
    } catch (e: any) {
      setSaid({ ok: false, words: String(e?.message || e) });
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="message-box transcript-send" data-send>
      <textarea rows={2} value={text} disabled={preview} placeholder={placeholder || "Say something"} aria-label={placeholder || "Say something"}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); void send(); } }} />
      <div className="row">
        <span className="muted small" data-send-preview={preview || undefined}>{preview ? "Sending is off in a preview." : "⌘↵ sends"}</span>
        <Button onClick={() => void send()} disabled={preview || busy || !text.trim()}>Send</Button>
      </div>
      {said && <p className={said.ok ? "muted small" : "small lvl-error"} data-sent>{said.words}</p>}
    </div>
  );
}

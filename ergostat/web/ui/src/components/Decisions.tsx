import { useEffect, useRef, useState, type ReactNode } from "react";
import { apiPost } from "../lib/api";
import { clock, dur, fmt, nowS } from "../lib/format";
import { agentHref, routeTable } from "../lib/hrefs";
import { useStatus } from "../state/status";
import { Code } from "./Markdown";
import { DiffView, unifiedLines } from "./general";
import { Spark } from "./charts/Spark";
import { AppLink, Button, Fold } from "./ui";

/* What waits on a person (the inbox, SPEC §12o; the Design Bible C12), each a decision drawn as its fields, never one
   run-on sentence (the owner, 2026-11-29: "what am I approving? what is the change that's being suggested? is there
   a diff? ... can it be structured?"): its type (change, action, question, step) and subject (the part it is about);
   what it would change, with a model change's unified diff and an action's command a click away; the evidence (the
   judge's verdict and the fit before and after, the reviewer's verdict, what was found); who asks, with its rung; how
   long it has waited; and buttons each saying exactly what it does (inbox/entries.py structured, LABELS). Answered in
   place through POST /api/inbox/ID/VERB (a model change with the hash of the diff shown: what is written is exactly
   it), it then says what was done, by you, and when. Alike requests fold into one row with "Deny all"; the list holds
   still while the pointer or the focus is in it, saying how many updates wait. */

/** One thing found (by the reviewer, the judge, ergostat): its check, the part it is about, what it says, whole. */
export type Finding = { check: string; part?: string; says: string; by?: string };

/** One entry, as GET /api/inbox answers it and as an ergostat.inbox item keeps it (inbox/history.py CARD). */
export type Entry = {
  id: string; kind: string; summary: string; age: number; link?: string; verbs: string[]; why?: string; warn?: string;
  run?: string; suggest?: string; flow?: string; unit?: string; block?: string; system?: string | null;
  title?: string; waits?: string; details?: Finding[]; links?: { label: string; link: string; materialization?: string }[];
  buttons?: { verb: string; label: string }[]; fold?: string;
  type?: string; subject?: string; verb?: string;
  change?: { summary?: string; diff?: string; hash?: string; command?: string };
  evidence?: { judge?: { verdict?: string; why?: string } | null; fit?: { said?: string; before?: number; after?: number; better?: boolean | null } | null;
    reviewer?: { verdict?: string; summary?: string; by?: string } | null; why?: string; findings?: Finding[];
    /** a goal suggested from the record: the level it read, and what it found there (inbox/entries.py) */
    level?: SuggestedLevel | null };
  from?: { name?: string; rung?: string | null };
  /** why it is asked, in a line: what holds the goal it is about (C12 `why`: a column of its row, its goal's root) */
  root?: string | null;
  /** the address its title opens (C12 `link: entry`: its own page, the Inbox entry's); none: its `link` */
  page?: string;
};

/** The level a setpoint was suggested from: its points ([time, level]) over the span it read, p90, max, now, the hold. */
export type SuggestedLevel = { part?: string; state?: string; points: [number, number][]; hold?: number | null;
  p90?: number; max?: number; now?: number; over_h?: number };

/** The record a suggested setpoint was read from, drawn: the level over its span, the setpoint suggested its region,
 *  and its p90, max and now in words (round 3: the link showed the items in the state now, not that record). */
function LevelRead({ l }: { l: SuggestedLevel }) {
  const name = (l.part || "").replace(/^[a-z]+\./, "");
  const found = [l.p90 != null && `p90 ${fmt(l.p90)}`, l.max != null && `max ${fmt(l.max)}`, l.now != null && `now ${fmt(l.now)}`]
    .filter(Boolean).join(", ");
  return (
    <div className="wait-level" data-level>
      <div className="muted small">{`${name}${l.state ? ` (its items in ${l.state})` : ""}`}{l.over_h ? ` over the last ${dur(l.over_h * 3600)}` : ""}
        {found ? `: ${found}` : ""}{l.hold != null ? `; the setpoint suggested, at most ${fmt(l.hold)}, shaded` : ""}</div>
      <Spark points={l.points} w={360} h={90} allowed={l.hold != null ? { lo: null, hi: l.hold, floor: 0 } : undefined} />
    </div>
  );
}

const SHOWN = 2;            // findings shown before "more"
const MOST = 20;            // findings the page shows at all (the rest on its page)
const SAYS = 600;           // a finding's characters shown before "more"

/** Each kind of decision, in the owner's words (inbox/entries.py TYPE). */
export const TYPE_WORD: Record<string, string> = { change: "change", action: "action", question: "question", step: "step" };
const TYPE_OF: Record<string, string> = { change: "change", action: "action", advise: "action", breaker: "action",
  person: "question", request: "question", steptest: "step" };

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const SAID: Record<string, string> = { approve: "Approved", accept: "Accepted", deny: "Denied", done: "Done" };
const ACTING: Record<string, string> = { approve: "Approving", accept: "Accepting", deny: "Denying", done: "Recording" };

/** A finding's words, whole up to SAYS, the rest a click away (cut at a word, never inside one). */
function Says({ text }: { text: string }) {
  const [all, setAll] = useState(false);
  if (all || text.length <= SAYS) return <>{text}</>;
  const cut = text.slice(0, SAYS).replace(/\s+\S*$/, "");
  return <>{cut}… <Button variant="ghost" onClick={() => setAll(true)}>more</Button></>;
}

/** What was found, the first SHOWN of it, the rest (to MOST) behind "N more", beyond that on the entry's page. */
function Findings({ items, link }: { items: Finding[]; link?: string }) {
  const [open, setOpen] = useState(false);
  const shown = items.slice(0, open ? MOST : SHOWN);
  return (
    <ul className="wait-found" data-findings>
      {shown.map((d, i) => (
        <li key={i} data-finding={d.check}>
          <b>{d.check}</b>{d.part ? ` (${d.part})` : ""}{d.by ? <span className="muted"> · {d.by}</span> : null}: <Says text={d.says} />
        </li>
      ))}
      {!open && items.length > SHOWN && (
        <li><Button variant="ghost" data-more onClick={() => setOpen(true)}>{items.length - SHOWN} more</Button></li>
      )}
      {open && items.length > MOST && (
        <li className="muted">{items.length - MOST} more{link ? <> on <AppLink to={link}>its page</AppLink></> : null}</li>
      )}
    </ul>
  );
}

/** The fit before and after, in numbers: "error 0.31 → 0.12, better". */
function fitWords(f: NonNullable<NonNullable<Entry["evidence"]>["fit"]>): string {
  if (f.before != null && f.after != null) return `error ${fmt(f.before)} → ${fmt(f.after)}${f.better == null ? "" : f.better ? ", better" : ", not better"}`;
  return f.said || "";
}

/** A field of the card: its name in the margin, what it says beside it. */
const Field = ({ name, children, data }: { name: string; children: ReactNode; data?: string }) => (
  <div className="wait-field" data-field={data || name}><span className="wait-field-name">{name}</span><div className="wait-field-value">{children}</div></div>
);

/** What it would change: its summary, a model change's diff (folded, its lines counted) and an action's command. */
function Change({ e, title }: { e: Entry; title: string }) {
  const c = e.change || { summary: e.summary };
  const lines = c.diff ? c.diff.split("\n").filter((l) => /^[+-](?![+-])/.test(l)).length : 0;
  if ((c.summary || e.summary) === title && !c.diff && !c.command) return null;      // (its title says it all)
  return (
    <Field name="change">
      {(c.summary || e.summary) !== title && <div>{c.summary || e.summary}</div>}
      {c.diff && <div className="wait-diff" data-lines={lines}><DiffView lines={unifiedLines(c.diff)} context={3} /></div>}
      {c.command && <Fold summary="The command it runs" className="wait-command"><Code code={c.command} lang="shell" /></Fold>}
    </Field>
  );
}

/** What decided it: the judge's verdict and the fit, the reviewer's, why, and what was found. */
function Evidence({ e }: { e: Entry }) {
  const v = e.evidence || {};
  const why = [e.warn && e.warn !== e.why ? e.warn : "", v.why || e.why || ""].filter(Boolean);
  const found = v.findings ?? e.details ?? [];
  if (!v.judge && !v.fit && !v.reviewer && !why.length && !found.length && !v.level?.points?.length) return null;
  return (
    <Field name="evidence">
      {v.judge && <div data-judge>the judge: <b>{v.judge.verdict}</b>{v.judge.why ? `: ${v.judge.why}` : ""}</div>}
      {v.fit && <div data-fit>the fit: {fitWords(v.fit)}</div>}
      {v.reviewer && <div data-reviewer>the reviewer{v.reviewer.by ? ` (${v.reviewer.by})` : ""}: <b>{v.reviewer.verdict}</b>{v.reviewer.summary ? `: ${v.reviewer.summary}` : ""}</div>}
      {why.map((w, i) => <div key={i} className="wait-why">{w}</div>)}
      {v.level && v.level.points?.length > 1 && <LevelRead l={v.level} />}
      {found.length > 0 && <Findings items={found} link={e.link} />}
    </Field>
  );
}

/** One thing the owner decides, as its fields, answered in place. */
export function DecisionCard({ e, onAnswered, onAnswering }: { e: Entry; onAnswered?: (id: string) => void;
  onAnswering?: (e: Entry) => void }) {
  const { refresh } = useStatus();
  const [said, setSaid] = useState<string | null>(null);
  const [sending, setSending] = useState<string | null>(null);     // asked, its answer not back yet
  const [denying, setDenying] = useState(false);
  const [note, setNote] = useState("");
  const [n, setN] = useState("");
  const title = e.title || e.summary.replace(/^model change: /, "");
  const needsWhy = e.kind === "request";
  const buttons = e.buttons || e.verbs.map((v) => ({ verb: v, label: e.kind === "breaker" && v === "approve" ? "Reset" : cap(v) }));
  const label = (verb: string) => buttons.find((b) => b.verb === verb)?.label || cap(verb);
  const give = (verb: string, params: Record<string, string> = {}) => {
    const expect = verb === "approve" && e.change?.hash ? { expect: e.change.hash } : {};
    setSending(`${ACTING[verb] || label(verb)} by you at ${clock(nowS())}${e.kind === "change" && verb === "approve"
      ? ": the change is being written and the model read again" : ""}…`);     // at once: the answer follows
    onAnswering?.(e);
    apiPost(`inbox/${encodeURIComponent(e.id)}/${verb}`, { ...params, ...expect })
      .then((r: any) => {
        setSaid(`${SAID[verb] || label(verb)} by you at ${clock(nowS())}${params.note ? `, saying: ${params.note}` : ""}${r?.said ? ` (${r.said})` : ""}`);
        refresh();
        onAnswered?.(e.id);
      })
      .catch((x) => setSaid(`Not answered: ${x.message}`))
      .finally(() => setSending(null));
  };
  const type = e.type || TYPE_OF[e.kind] || e.kind;
  const numberLabel = e.kind === "setpoint" ? `The level it holds${e.unit ? `, in ${e.unit}` : ""} (number)`
    : `${cap(e.unit || "amount")} done${e.flow ? `, along ${e.flow}` : ""} (number)`;
  const doneLabel = buttons.find((b) => b.verb === "done")?.label || "Done";
  return (
    <div className="wait-card" data-row={e.id} data-kind={e.kind} data-type={type}>
      <div className="wait-head">
        <span className="chip wait-type" data-type-word>{TYPE_WORD[type] || type}</span>
        {e.subject ? <code className="wait-subject" data-subject>{e.subject}</code> : null}
        <span className="wait-meta">
          {e.from?.name ? <>from <b data-from>{routeTable()?.agents[e.from.name] ? <AppLink to={agentHref(e.from.name)}>{e.from.name}</AppLink> : e.from.name}</b>{e.from.rung ? <span className="muted"> ({e.from.rung})</span> : null} · </> : null}
          waiting {dur(e.age)}
        </span>
      </div>
      <div className="wait-title">
        {e.page || e.link ? <AppLink className="plain" to={(e.page || e.link)!}><b>{title}</b></AppLink> : <b>{title}</b>}
      </div>
      {e.root && <div className="wait-why muted" data-why>why: {e.root}</div>}
      {e.page && e.link && <div className="wait-why"><AppLink to={e.link}>What it is about</AppLink></div>}
      {e.waits && <div className="wait-waits" data-waits>{e.waits}</div>}
      <Change e={e} title={title} />
      <Evidence e={e} />
      {e.links && e.links.length > 0 && (
        <div className="wait-links">
          {e.links.map((l) => (
            <AppLink key={l.link} to={l.link} {...(l.materialization ? { "data-workbench": l.materialization } : {})}>{l.label}</AppLink>
          ))}
        </div>
      )}
      {e.suggest && <div className="wait-why muted">{e.suggest}</div>}
      {said ? <div className="wait-said" data-answered>{said}</div> : sending ? (
        <div className="wait-said" data-answering>{sending}</div>
      ) : (
        <div className="wait-actions">
          {e.verbs.includes("done") && (
            <label className="wait-box">
              <span>{numberLabel}</span>
              <input type="number" value={n} onChange={(x) => setN(x.target.value)} data-done-n />
            </label>
          )}
          {e.verbs.includes("done") && (
            <Button className="primary" data-answer="done" disabled={n === "" || !Number.isFinite(+n)}
              onClick={() => give("done", { n })}>{doneLabel}</Button>
          )}
          {!denying && buttons.filter((b) => b.verb !== "done").map((b, i) => (
            <Button key={b.verb} className={i === 0 ? "primary" : undefined} data-answer={b.verb}
              onClick={() => (b.verb === "deny" ? setDenying(true) : give(b.verb))}>{b.label}</Button>
          ))}
          {denying && (
            <>
              <label className="wait-box">
                <span>Reason for denying ({needsWhy ? "required" : "optional"})</span>
                <input type="text" value={note} onChange={(x) => setNote(x.target.value)} autoFocus data-deny-note />
              </label>
              <Button data-answer="deny" data-confirm disabled={needsWhy && !note.trim()}
                onClick={() => give("deny", note.trim() ? { note: note.trim() } : {})}>{label("deny")}</Button>
              <Button variant="ghost" onClick={() => { setDenying(false); setNote(""); }}>Cancel</Button>
            </>
          )}
        </div>
      )}
    </div>
  );
}

export const INBOX = "ergostat.inbox";

/** A waiting item of ergostat.inbox as its decision is drawn: its key the entry's id, its fields what was asked
 *  (inbox/history.py ASKED and CARD); one asked before its fields were kept, the answers its kind is given. */
export function entryOf(i: any, now: number): Entry {
  const f = i.fields || {};
  const kind = String(f.kind || i.id.split("/")[1] || "");
  const verbs: string[] = Array.isArray(f.verbs) ? f.verbs
    : kind === "person" ? ["done"] : kind === "breaker" ? ["approve"] : ["approve", "deny"];
  const list = (x: any) => (Array.isArray(x) ? x : undefined);
  const map = (x: any) => (x && typeof x === "object" && !Array.isArray(x) ? x : undefined);
  return { id: String(i.id).slice(INBOX.length + 1), kind, summary: String(f.summary || i.id), age: Math.max(0, now - (f.asked || i.first || now)),
    link: f.link, verbs, why: f.why, warn: f.warn, run: f.run, suggest: f.suggest, flow: f.flow, unit: f.unit, block: f.block,
    system: f.system, title: f.title, waits: f.waits, details: list(f.details), links: list(f.links), buttons: list(f.buttons),
    fold: f.fold, type: f.type, subject: f.subject, verb: f.verb, change: map(f.change) ?? (f.run ? { summary: f.summary, command: f.run } : undefined),
    evidence: map(f.evidence), from: map(f.from) };
}

/** Alike entries (one fold: one check, one asker) as one row, its count and "Deny all" with one reason for all. */
function Folded({ es }: { es: Entry[] }) {
  const { refresh } = useStatus();
  const [note, setNote] = useState("");
  const [denying, setDenying] = useState(false);
  const [said, setSaid] = useState<string | null>(null);
  const needsWhy = es.some((e) => e.kind === "request");
  const all = () => Promise.all(es.map((e) => apiPost(`inbox/${encodeURIComponent(e.id)}/deny`, note.trim() ? { note: note.trim() } : {})))
    .then(() => { setSaid(`Denied all ${es.length} by you at ${clock(nowS())}${note.trim() ? `, saying: ${note.trim()}` : ""}`); refresh(); })
    .catch((x) => setSaid(`Not all answered: ${x.message}`));
  return (
    <div className="wait-fold" data-fold={es[0].fold} data-count={es.length}>
      <Fold summary={<><b>{es.length} alike</b>: {es[0].title || es[0].summary}</>}>
        {es.map((e) => <DecisionCard key={e.id} e={e} />)}
      </Fold>
      {said ? <div className="wait-said" data-answered>{said}</div> : (
        <div className="wait-actions">
          {!denying ? <Button data-answer="deny-all" onClick={() => setDenying(true)}>Deny all {es.length}</Button> : (
            <>
              <label className="wait-box">
                <span>Reason for denying all {es.length} ({needsWhy ? "required" : "optional"})</span>
                <input type="text" value={note} onChange={(x) => setNote(x.target.value)} autoFocus data-deny-note />
              </label>
              <Button data-answer="deny-all" data-confirm disabled={needsWhy && !note.trim()} onClick={all}>Deny all {es.length}</Button>
              <Button variant="ghost" onClick={() => { setDenying(false); setNote(""); }}>Cancel</Button>
            </>
          )}
        </div>
      )}
    </div>
  );
}

/** The entries as they are drawn while the pointer or the focus is in the list (it holds still), and how many
 *  changes wait to be shown. */
function useHeld(entries: Entry[]) {
  const [held, setHeld] = useState(false);
  const [shown, setShown] = useState(entries);
  const ids = (es: Entry[]) => es.map((e) => e.id).join("|");
  useEffect(() => { if (!held) setShown(entries); }, [entries, held]);
  const now = new Set(entries.map((e) => e.id)), was = new Set(shown.map((e) => e.id));
  const waiting = held && ids(entries) !== ids(shown)
    ? entries.filter((e) => !was.has(e.id)).length + shown.filter((e) => !now.has(e.id)).length : 0;
  return { shown: held ? shown : entries, waiting, hold: setHeld, show: () => setShown(entries) };
}

/** The entries, each a decision (alike ones folded); with none, that nothing waits. */
export function Decisions({ entries, empty = "Nothing waits for you.", onAnswering }: { entries: Entry[]; empty?: string;
  onAnswering?: (e: Entry) => void }) {
  const { shown, waiting, hold, show } = useHeld(entries);
  const inside = useRef<HTMLDivElement>(null);
  if (!shown.length) return <p id="may-do" className="may-do">{empty}</p>;
  const groups: Entry[][] = [];
  const at = new Map<string, Entry[]>();
  for (const e of shown) {
    const g = e.fold ? at.get(e.fold) : undefined;
    if (g) g.push(e);
    else { const x = [e]; groups.push(x); if (e.fold) at.set(e.fold, x); }
  }
  return (
    <div className="decisions" role="group" aria-describedby="may-do" ref={inside}
      onMouseEnter={() => hold(true)} onMouseLeave={() => hold(!!inside.current?.contains(document.activeElement))}
      onFocus={() => hold(true)} onBlur={(ev) => hold(!!inside.current?.contains(ev.relatedTarget as Node))}>
      <p id="may-do" className="may-do">You can look at everything. Answering these, with the buttons on each, is the only thing that changes the system.</p>
      {waiting > 0 && <p className="wait-held" data-held>{waiting} update{waiting === 1 ? "" : "s"} waiting while you read ·{" "}
        <Button variant="ghost" onClick={show}>show them</Button></p>}
      {groups.map((g) => (g.length > 1 ? <Folded key={g[0].fold} es={g} /> : <DecisionCard key={g[0].id} e={g[0]} onAnswering={onAnswering} />))}
    </div>
  );
}

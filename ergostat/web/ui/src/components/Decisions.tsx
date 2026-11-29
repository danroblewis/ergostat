import { useState } from "react";
import { apiPost } from "../lib/api";
import { dur } from "../lib/format";
import { useStatus } from "../state/status";
import { AppLink, Button } from "./ui";

/* What waits on a person (the inbox, SPEC §12o: GET /api/inbox, the same list `ergostat inbox` prints), each as a card
   answered where it is drawn, with every verb the CLI has, each button labelled with what it does (inbox/entries.py
   buttons): approve, accept (a held group's drafted projection, as written), deny (a reason, required for a modelling
   request), done with a number (a person's request), through POST /api/inbox/ID/VERB. A card is its entry's fields,
   never one run-on sentence: a title, why it waits in a line, what was found as a list (the first two shown, the rest
   a click away; each finding's words whole up to SAYS, the rest a click away: the page caps what it shows, never what
   is stored), its links (a drafted projection's workbench, the group's events) and its buttons in a row. */

/** One entry as GET /api/inbox answers it (inbox/entries.py, with its class's record from inbox/stats.py). */
export type Entry = {
  id: string; kind: string; summary: string; age: number; link?: string; verbs: string[]; why?: string; warn?: string;
  run?: string; record?: string; suggest?: string; flow?: string; unit?: string; block?: string; system?: string | null;
  title?: string; waits?: string; details?: Finding[]; links?: { label: string; link: string; projection?: string }[];
  buttons?: { verb: string; label: string }[];
};

/** One thing found (by the reviewer, the judge, ergostat): its check, the part it is about, what it says, whole. */
export type Finding = { check: string; part?: string; says: string; by?: string };

const SHOWN = 2;            // findings shown before "more"
const MOST = 20;            // findings the page shows at all (the rest on its page)
const SAYS = 600;           // a finding's characters shown before "more"

/** What each kind of entry is called on its card. */
export const KIND_WORD: Record<string, string> = {
  action: "action", person: "a person's request", advise: "advised command", steptest: "step test", change: "model change",
  request: "modelling request", breaker: "breaker tripped", command: "command",
};

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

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

const SAID: Record<string, string> = { approve: "Approved", accept: "Accepted", deny: "Denied", done: "Done" };

/** One thing the owner decides: what it is (linked to its page), what kind and how long it waited, why in a line or
 *  two, and its answers. */
export function DecisionCard({ e }: { e: Entry }) {
  const { refresh } = useStatus();
  const [said, setSaid] = useState<string | null>(null);
  const [denying, setDenying] = useState(false);
  const [note, setNote] = useState("");
  const [n, setN] = useState("");
  const title = e.title || e.summary.replace(/^model change: /, "");
  const needsWhy = e.kind === "request";
  const buttons = e.buttons || e.verbs.map((v) => ({ verb: v, label: e.kind === "breaker" && v === "approve" ? "Reset" : cap(v) }));
  const give = (verb: string, params: Record<string, string> = {}) => {
    apiPost(`inbox/${encodeURIComponent(e.id)}/${verb}`, params)
      .then((r: any) => { setSaid(`${e.kind === "breaker" && verb === "approve" ? "Reset" : SAID[verb] || cap(verb)}${r?.said ? `: ${r.said}` : ""}`); refresh(); })
      .catch((x) => setSaid(`Not answered: ${x.message}`));
  };
  const why = [e.warn && e.warn !== e.why ? e.warn : "", e.why || ""].filter(Boolean);
  const numberLabel = `${cap(e.unit || "amount")} done${e.flow ? `, along ${e.flow}` : ""} (number)`;
  return (
    <div className="wait-card" data-row={e.id} data-kind={e.kind}>
      <div className="wait-title">
        {e.link ? <AppLink className="plain" to={e.link}><b>{title}</b></AppLink> : <b>{title}</b>}
      </div>
      <div className="wait-meta">{KIND_WORD[e.kind] || e.kind} · waiting {dur(e.age)}{e.record ? ` · ${e.record}` : ""}</div>
      {e.waits && <div className="wait-waits" data-waits>{e.waits}</div>}
      {why.map((w, i) => <div key={i} className="wait-why">{w}</div>)}
      {e.details && e.details.length > 0 && <Findings items={e.details} link={e.link} />}
      {e.links && e.links.length > 0 && (
        <div className="wait-links">
          {e.links.map((l) => (
            <AppLink key={l.link} to={l.link} {...(l.projection ? { "data-workbench": l.projection } : {})}>{l.label}</AppLink>
          ))}
        </div>
      )}
      {e.run && <div className="wait-why">It runs: <code>{e.run}</code></div>}
      {e.suggest && <div className="wait-why muted">{e.suggest}</div>}
      {said ? <div className="wait-said" data-answered>{said}</div> : (
        <div className="wait-actions">
          {e.verbs.includes("done") && (
            <label className="wait-box">
              <span>{numberLabel}</span>
              <input type="number" value={n} onChange={(x) => setN(x.target.value)} data-done-n />
            </label>
          )}
          {e.verbs.includes("done") && (
            <Button className="primary" data-answer="done" disabled={n === "" || !Number.isFinite(+n)}
              onClick={() => give("done", { n })}>Done</Button>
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
                onClick={() => give("deny", note.trim() ? { note: note.trim() } : {})}>
                {buttons.find((b) => b.verb === "deny")?.label || "Deny"}
              </Button>
              <Button variant="ghost" onClick={() => { setDenying(false); setNote(""); }}>Cancel</Button>
            </>
          )}
        </div>
      )}
    </div>
  );
}

export const INBOX = "ergostat.inbox";

/** A waiting item of ergostat.inbox as its card is drawn: its key the entry's id, its fields what was asked (inbox/
 *  history.py ASKED and CARD); asked before its card's words were kept, the answers its kind is given. */
export function entryOf(i: any, now: number): Entry {
  const f = i.fields || {};
  const kind = String(f.kind || i.id.split("/")[1] || "");
  const verbs: string[] = Array.isArray(f.verbs) ? f.verbs
    : kind === "person" ? ["done"] : kind === "breaker" ? ["approve"] : ["approve", "deny"];
  const list = (x: any) => (Array.isArray(x) ? x : undefined);
  return { id: String(i.id).slice(INBOX.length + 1), kind, summary: String(f.summary || i.id), age: Math.max(0, now - (f.asked || i.first || now)),
    link: f.link, verbs, why: f.why, warn: f.warn, run: f.run, suggest: f.suggest, flow: f.flow, unit: f.unit, block: f.block,
    system: f.system, title: f.title, waits: f.waits, details: list(f.details), links: list(f.links), buttons: list(f.buttons) };
}

/** The entries, each a card; with none, that nothing waits. */
export function Decisions({ entries }: { entries: Entry[] }) {
  if (!entries.length) return <p id="may-do" className="may-do">Nothing waits for you.</p>;
  return (
    <div className="decisions" role="group" aria-describedby="may-do">
      <p id="may-do" className="may-do">You can look at everything. Approving or denying these is the only thing that changes the system.</p>
      {entries.map((e) => <DecisionCard key={e.id} e={e} />)}
    </div>
  );
}

import { useEffect, useMemo, useState } from "react";
import { Button } from "../../components";
import { PanelBox, type PanelDef } from "../../components/panels";
import { SendBox } from "../../components/Transcript";
import { useApi } from "../../hooks/useApi";
import { apiSend } from "../../lib/api";
import { useTime } from "../../state/time";

/* The Query page's assistant (query/assistant.py; the owner, 2026-12-06: "open an AI agent session on the Query page that
   knows the query and the panels I'm looking at"): what the owner says about the page, with the page as it is (its
   source and query, each section it shows), asked of the role "answer on the Query page" down its ladder. Its
   conversation is a session, drawn by the Transcript (C18) as a configured transcript panel (a model query of the
   session's events); the box under it is C18's own (SendBox), its words posted to POST /api/assistant/ask with the page.
   A change asked for is answered with what it would do (exact, or simulated, said in grey words) and proposed for the
   Inbox; nothing is written from here. No new component: the panel and the box are the Transcript's. */

const KEY = "ergostat.assistant-conversation";
const fresh = () => Math.random().toString(36).slice(2, 10) + Date.now().toString(36).slice(-4);

function conversationOf(system: string): string {
  try {
    const v = sessionStorage.getItem(`${KEY}:${system}`);
    if (v && /^[a-z0-9]{6,24}$/.test(v)) return v;
  } catch { /* none kept */ }
  return fresh();
}

function keep(system: string, conv: string) {
  try { sessionStorage.setItem(`${KEY}:${system}`, conv); } catch { /* this browser keeps none */ }
}

/** A change proposed here, as the Inbox's entry for it: C12 Decisions, quiet until the judge has passed it. */
const decisionOf = (change: string) => ({
  panel: "decisions", id: `assistant-decide-${change}`, title: "", quiet: true, size: "full", fit: true,
  query: { model: `all | inbox | where id = "ergostat.inbox/change/${change}" | where state = waiting | as decisions` },
} as unknown as PanelDef);

/** A section of the page as the assistant is told it. */
export type PageSection = { section?: string; heading?: string; query: string; size?: string; source?: string };

type State = { on: boolean; why?: string; ai?: boolean; forms?: string; rungs?: { block: string; rung: string }[];
  asks?: { id: string; state: string; words: string; change?: string | null; title?: string | null }[] };

export function Assistant({ system, source, query, sections, trace, onOn }: { system: string; source: string; query: string;
  sections: PageSection[];
  /** told whether the assistant is on in this project (the page's "Ask about this page" link is shown only then) */
  onOn?: (on: boolean) => void;
  /** why each section is where it is, in words (the arrangement's own account), when the page has one */
  trace?: string }) {
  const { since } = useTime();
  const [conv, setConv] = useState(() => conversationOf(system));
  useEffect(() => keep(system, conv), [system, conv]);
  const [sent, setSent] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const waiting = useState(false);
  const [busy, setBusy] = waiting;
  const st = useApi<State>("assistant", { conversation: conv, n: sent }, { window: false, every: busy ? 1500 : null });
  const s = st.data;
  const open = (s?.asks || []).some((a) => a.state === "asked");
  useEffect(() => { if (busy && s && !open && sent) setBusy(false); }, [s, open]); // eslint-disable-line react-hooks/exhaustive-deps
  const def = useMemo(() => ({
    panel: "transcript", id: `assistant-${conv}`, size: "full", title: "", fit: true,
    query: { model: `all | item "session/page-assistant-${conv}" | events | as transcript` },
    draw: { order: "oldest", margin: ["turn"], controls: ["expand"], links: "ids", notes: "hidden",
      who: { user: "you", assistant: "the assistant" },
      empty: "Nothing asked yet. Ask what the page shows, or for a change: it is previewed before anything is proposed." },
  } as unknown as PanelDef), [conv]);
  useEffect(() => { if (s) onOn?.(!!s.on); }, [s?.on]); // eslint-disable-line react-hooks/exhaustive-deps
  // (off in this project: nothing on the page, not even why; the owner's, 2026-12-06, template-ink.md)
  if (!s || !s.on) return null;
  const post = async (text: string) => {
    setError(null);
    setBusy(true);
    try {
      await apiSend("assistant/ask", { text, conversation: conv,
        context: { source, query, system, sections: sections.slice(0, 40), ...(trace ? { trace } : {}) } }, { since });
    } catch (e) {
      setError(String((e as Error).message || e));
      setBusy(false);
    }
    setSent((n) => n + 1);
  };
  const rungs = (s.rungs || []).map((r) => `${r.block}, ${r.rung}`).join("; then ");
  return (
    <section id="ask" className="query-assistant" aria-label="Ask about this page" data-testid="query-assistant">
      <h2 className="query-assistant-head">Ask about this page</h2>
      <p className="muted small">
        Answered by {rungs}. It is told this page: its query and each section it shows. A change you ask for is
        previewed first (exact from the record, or simulated from the model, said which), then proposed for the Inbox;
        nothing is written from here.{!s.ai && <> Without AI it reads only: {s.forms}.</>}
      </p>
      <PanelBox def={def} every={busy || open ? 1500 : 30000} refreshKey={`${conv}|${sent}|${(s.asks || []).map((a) => a.state).join(",")}`} />
      {(busy || open) && <p className="muted small" role="status" data-testid="assistant-working">Working it out…</p>}
      {(s.asks || []).filter((a) => a.state === "previewed" && a.change).map((a) => (
        <div key={a.id} className="query-assistant-change" data-testid="assistant-change">
          <p className="muted small">{a.title || a.change}: proposed. Once the judge has passed it, it waits for you here and in the
            Inbox (or the accept policy writes it).</p>
          <PanelBox def={decisionOf(a.change!)} every={busy || open ? 1500 : 10000} />
        </div>))}
      {error && <p className="note small" role="alert">{error}</p>}
      <SendBox about={`session/page-assistant-${conv}`} placeholder="Ask about this page, or for a change to the model"
        running when="always" post={(t) => post(t)} />
      <div className="query-assistant-foot">
        <Button onClick={() => { setConv(fresh()); setSent(0); }} disabled={!(s.asks || []).length}
          title="Start a new conversation: this one stays in the record, as a session">New conversation</Button>
      </div>
    </section>
  );
}

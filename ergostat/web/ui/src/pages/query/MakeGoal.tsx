import { useEffect, useState } from "react";
import { AppLink, Button, ErrorNote, Select } from "../../components";
import { EditorFrame } from "../../components/panels/editor/PanelEditor";
import { apiSend } from "../../lib/api";
import { goalHref } from "../../lib/hrefs";
import type { Asked } from "./index";

/* "Make a goal…" on the Query page (NOTES.md, Goals: a goal is made from a query, the owner's 2026-11-30): an alert or a
   monitor in ergostat's words is a goal, a setpoint on what a sensor reads. The owner gives the direction, the level
   and the unit; the YAML it adds is drafted by the server (POST /api/goals/draft, numbers/goalfrom.py) and shown, with
   what its sensor reads, or why this query cannot be read (several series: choose one); Save writes it as the owner's
   own goal (POST /api/goals/save), refused when what it would write is not what was shown, or check fails. */

const DIRECTIONS = [{ value: "<=", label: "at most" }, { value: ">=", label: "at least" }, { value: "==", label: "at" }];
const WAIT_MS = 300;                 // typing settles before the YAML is drafted again

type Drafted = { name: string; yaml: string; file: string; reads: string; now: number | null; unit: string; hold: string;
  hash: string; note?: string };

export default function MakeGoal({ asked }: { asked: Asked }) {
  const [open, setOpen] = useState(false);
  const empty = !asked.text.trim();
  return (
    <>
      <Button disabled={empty} onClick={() => setOpen(true)}
        title="A goal on what this query reads: a setpoint its sensor is held to (an alert, a monitor)">Make a goal…</Button>
      {open && <GoalForm asked={asked} onDone={() => setOpen(false)} />}
    </>
  );
}

function GoalForm({ asked, onDone }: { asked: Asked; onDone: () => void }) {
  const [direction, setDirection] = useState("<=");
  const [level, setLevel] = useState("");
  const [unit, setUnit] = useState("");
  const [name, setName] = useState("");
  const [draft, setDraft] = useState<Drafted | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState<{ goal: string; file: string } | null>(null);
  const ask = { source: asked.source, text: asked.text, direction, level: level.trim(), unit: unit.trim(),
    name: name.trim() || undefined, system: asked.system || undefined, params: asked.system ? { system: asked.system } : undefined };
  const key = JSON.stringify(ask);
  useEffect(() => {
    setDraft(null);
    setError(null);
    if (!level.trim()) return;
    let gone = false;
    const t = setTimeout(() => {
      apiSend<Drafted>("goals/draft", ask)
        .then((d) => { if (!gone) setDraft(d); })
        .catch((e) => { if (!gone) setError(String((e as Error).message || e)); });
    }, WAIT_MS);
    return () => { gone = true; clearTimeout(t); };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  const save = async () => {
    if (!draft) return;
    setBusy(true);
    setError(null);
    try {
      const got = await apiSend<{ goal: string; file: string }>("goals/save", { ...ask, expect: draft.hash });
      setSaved(got);
    } catch (e) {
      setError(String((e as Error).message || e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <EditorFrame heading="Make a goal" onCancel={onDone}>
      {saved ? (
        <>
          <p role="status">The goal <AppLink to={goalHref(saved.goal, asked.system || null)}>{saved.goal}</AppLink> is
            written in {saved.file}, as yours.</p>
          <div className="query-actions"><Button onClick={onDone}>Close</Button></div>
        </>
      ) : (
        <>
          <p className="muted small">What this {asked.source === "model" ? "model query" : asked.source === "sql" ? "SQL"
            : asked.source === "promql" ? "PromQL" : "events query"} answers, held to a setpoint: one number, read by a sensor.</p>
          <div className="goal-form">
            <label>Keep it<br />
              <Select aria-label="Direction" value={direction} onChange={(e) => setDirection(e.target.value)} options={DIRECTIONS} />
            </label>
            <label>Level<br />
              <input aria-label="Level" inputMode="decimal" value={level} placeholder="20" onChange={(e) => setLevel(e.target.value)} />
            </label>
            <label>Unit<br />
              <input aria-label="Unit" value={unit} placeholder={draft?.unit || "items"} onChange={(e) => setUnit(e.target.value)} />
            </label>
            <label>Its name<br />
              <input aria-label="Its name" value={name} placeholder={draft?.name || "lowercase-words"}
                onChange={(e) => setName(e.target.value.trim())} />
            </label>
          </div>
          {draft && (
            <>
              <p className="small" data-testid="goal-reads">
                Its sensor reads {draft.reads}{draft.now != null ? `; now ${draft.now}` : ""}.
                {draft.note && <span className="muted"> {draft.note}.</span>}
              </p>
              <p className="muted small">Added to {draft.file}:</p>
              <pre className="query-yaml" aria-label="The goal as YAML">{draft.yaml}</pre>
            </>
          )}
          {!level.trim() && <p className="muted small">Give the level to see the YAML it adds.</p>}
          <ErrorNote error={error} />
          <div className="query-actions">
            <Button onClick={onDone}>Cancel</Button>
            <Button className="primary" disabled={busy || !draft} onClick={save}>{busy ? "Saving…" : "Save"}</Button>
          </div>
        </>
      )}
    </EditorFrame>
  );
}

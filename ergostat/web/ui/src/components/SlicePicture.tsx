import { useState, type ReactNode } from "react";

/* The slice picture (proposed: docs/bible/proposals/slice-picture.md; the design, docs/proposals/query-language-fresh.md
   section 5): what a query with no `as` holds, drawn from the answer alone (shape `slice`, slicequery/picture.py view).
   It never fetches: its panel kind asks (panels/kinds/general.tsx SlicePictureFrame) and hands it the answer.

   - on the left, the trail: each step with what it held, kept in ink and cut in grey (a click asks that prefix), and
     the whole start by kind, the held part of each in ink (a click appends the kind's noun);
   - in the middle, each held materialization a box: its states as rows of dots, one dot an item (ink: held; grey: cut
     by the last step; pale: cut before), or a bar sized by the count where there are too many to dot; each row's
     events over the window; its fields' commonest values, each a click appending `where SCOPE.FIELD = V`;
   - the parts held, by kind, each name a click appending its noun;
   - the boundary: each relation leaving the slice, named, with its edges and exactly what a click adds (`follow REL`);
   - the time strip of the held record over the window, and the notes.

   Every name drawn is a step: `onStep` appends it to the query; `onQuery` asks a whole query (a prefix of the trail).
   Greyscale, as a textbook draws it (DESIGN.md 8.1): ink for what is held, grey for what was cut; hue only for the
   accent of what a click does. */

type Rec = Record<string, any>;

const n = (x: number) => (x ?? 0).toLocaleString("en-US");

function plural(noun: string, count: number, nouns: Rec): string {
  const p = nouns?.[noun] || `${noun}s`;
  return count === 1 ? noun : p;
}

function kindsLine(held: Rec, nouns: Rec, order?: string[]): string {
  const ks = (order || Object.keys(held)).filter((k) => held[k]);
  return ks.map((k) => `${n(held[k])} ${plural(k, held[k], nouns)}`).join(", ");
}

/** A step, drawn as the name it is, a click appending it. */
function Step({ step, onStep, children, title, className = "" }: { step?: string | null; onStep: (s: string) => void;
  children: ReactNode; title?: string; className?: string }) {
  if (!step) return <span className={className}>{children}</span>;
  return <button type="button" className={`sp-step ${className}`} title={title || `| ${step}`} onClick={() => onStep(step)}>{children}</button>;
}

/** Bars over the window: the held record's count in each bucket, the tallest the strip's height. */
function Strip({ counts, w = 120, h = 16, label }: { counts: number[]; w?: number; h?: number; label?: string }) {
  const top = Math.max(1, ...counts);
  const bw = w / Math.max(1, counts.length);
  const total = counts.reduce((a, b) => a + b, 0);
  return (
    <svg className="sp-strip" width={w} height={h} role="img" aria-label={label || `${n(total)} over the window`}>
      <line x1={0} x2={w} y1={h - 0.5} y2={h - 0.5} className="sp-axis" />
      {counts.map((c, i) => c ? <rect key={i} x={i * bw + 0.5} width={Math.max(1, bw - 1)} y={h - 1 - Math.max(1, (c / top) * (h - 2))}
        height={Math.max(1, (c / top) * (h - 2))} className="sp-bar" /> : null)}
    </svg>
  );
}

const DOT = 5, GAP = 1, COLS = 72;

/** A state's items as dots, in rows: held (ink), cut by the last step (grey), cut earlier (pale). */
function Dots({ dots, onStep }: { dots: [string, number, string][]; onStep: (s: string) => void }) {
  const rows = Math.ceil(dots.length / COLS);
  const w = Math.min(dots.length, COLS) * (DOT + GAP), h = rows * (DOT + GAP);
  return (
    <svg className="sp-dots" width={w} height={h} role="img" aria-label={`${dots.length} items`}>
      {dots.map(([name, cut, step], i) => (
        <rect key={i} x={(i % COLS) * (DOT + GAP)} y={Math.floor(i / COLS) * (DOT + GAP)} width={DOT} height={DOT}
          className={`sp-dot sp-dot-${cut}`} onClick={() => onStep(step)}>
          <title>{name}{cut === 1 ? " (cut by the last step)" : cut === 2 ? " (cut by an earlier step)" : ""}</title>
        </rect>
      ))}
    </svg>
  );
}

/** Too many items to dot: a bar, its length the row's items on a common scale, its held part in ink. */
function Area({ held, items, most }: { held: number; items: number; most: number }) {
  const W = COLS * (DOT + GAP);
  const w = Math.max(2, (items / Math.max(1, most)) * W), hw = items ? (held / items) * w : 0;
  return (
    <svg className="sp-dots" width={W} height={DOT * 2} role="img" aria-label={`${n(held)} of ${n(items)} items held`}>
      <rect x={0} y={0} width={w} height={DOT * 2} className="sp-area-cut" />
      <rect x={0} y={0} width={hw} height={DOT * 2} className="sp-area" />
    </svg>
  );
}

function Box({ b, nouns, onStep }: { b: Rec; nouns: Rec; onStep: (s: string) => void }) {
  const most = Math.max(1, ...(b.rows || []).map((r: Rec) => r.items || 0));
  const [allFields, setAllFields] = useState(false);
  const fields: Rec[] = b.fields || [];
  const shown = allFields ? fields : fields.slice(0, 8);
  return (
    <section className={`sp-box${b.held ? "" : " sp-box-context"}`} aria-label={`${b.kind} ${b.name}`}>
      <header className="sp-box-head">
        <Step step={b.step} onStep={onStep} className="sp-box-name">{b.name}</Step>
        <span className="muted small"> {b.kind}{b.held ? "" : " (context: not held)"} · {kindsLine(b.volume || {}, nouns,
          ["item", "event", "move", "state", "field", "eventkind"])}
          {b.distinct_events && b.volume?.event && b.distinct_events !== b.volume.event ? ` (${n(b.distinct_events)} distinct events)` : ""}</span>
      </header>
      {(b.rows || []).length > 0 && (
        <table className="sp-rows">
          <tbody>
            {b.rows.map((r: Rec) => (
              <tr key={r.key || r.name} className={r.held || r.state_held ? "" : "sp-row-empty"}>
                <th scope="row"><Step step={r.step} onStep={onStep}>{r.name}</Step></th>
                <td className="sp-num">{n(r.held)}{r.items !== r.held ? <span className="sp-cut"> / {n(r.items)}</span> : null}</td>
                <td className="sp-dotcell">{r.dots ? <Dots dots={r.dots} onStep={onStep} /> : <Area held={r.held} items={r.items} most={most} />}</td>
                <td><Strip counts={r.time || []} w={96} h={14} label={`${r.name}: its items' record over the window`} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {fields.length > 0 && (
        <div className="sp-fields">
          <table>
            <tbody>
              {shown.map((f) => (
                <tr key={f.name}>
                  <th scope="row">{f.name}</th>
                  <td className="muted sp-num">{n(f.distinct)} value{f.distinct === 1 ? "" : "s"}</td>
                  <td>
                    {(f.values || []).map(([v, c, step]: [unknown, number, string], i: number) => (
                      <span key={i} className="sp-value">
                        <Step step={step} onStep={onStep}>{String(v)}</Step> <span className="muted">{n(c)}</span>
                      </span>
                    ))}
                    {f.more ? <span className="muted"> +{n(f.more)} more</span> : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {fields.length > 8 && (
            <button type="button" className="sp-step small" onClick={() => setAllFields(!allFields)}>
              {allFields ? "Fewer fields" : `All ${fields.length} fields`}</button>
          )}
        </div>
      )}
    </section>
  );
}

function Trail({ data, onQuery, onStep }: { data: Rec; onQuery: (q: string) => void; onStep: (s: string) => void }) {
  const steps: Rec[] = data.steps || [];
  const start = data.start_total || 1;
  const scale = (x: number) => (x <= 0 ? 0 : Math.max(2, (Math.log10(x + 1) / Math.log10(start + 1)) * 150));
  const first: Rec = steps[0]?.held || {};
  const nouns: Rec = data.nouns || {};
  const order = Object.keys(first);
  return (
    <aside className="sp-trail" aria-label="The query, step by step">
      <h3 className="sp-h">Steps</h3>
      <ol>
        {steps.map((s, i) => {
          const cut = s.cut ? Object.values(s.cut as Rec).reduce((a: number, b: any) => a + Number(b), 0) : 0;
          const added = s.added ? Object.values(s.added as Rec).reduce((a: number, b: any) => a + Number(b), 0) : 0;
          return (
            <li key={i} className={i === steps.length - 1 ? "sp-trail-last" : ""}>
              <button type="button" className="sp-step sp-trail-step" title={s.query} onClick={() => onQuery(s.query)}
                disabled={i === steps.length - 1}>{s.step}</button>
              <svg width={150} height={6} className="sp-trail-bar" aria-hidden>
                <rect x={0} y={0} width={scale(s.total + cut - added)} height={6} className="sp-area-cut" />
                <rect x={0} y={0} width={scale(s.total)} height={6} className="sp-area" />
              </svg>
              <span className="small">{n(s.total)}</span>
              {i > 0 && (cut || added) ? <span className="small muted">{cut ? ` −${n(cut)}` : ""}{added ? ` +${n(added)}` : ""}</span> : null}
            </li>
          );
        })}
      </ol>
      <h3 className="sp-h">The start, by kind</h3>
      <table className="sp-kinds">
        <tbody>
          {order.map((k) => {
            const h = data.held?.[k] || 0, t = first[k] || 0;
            return (
              <tr key={k} className={h ? "" : "sp-row-empty"}>
                <th scope="row"><Step step={nouns[k] || null} onStep={onStep} title={`| ${nouns[k]}: keep the ${nouns[k]} held`}>{nouns[k] || k}</Step></th>
                <td className="sp-num">{n(h)}<span className="sp-cut"> / {n(t)}</span></td>
                <td><svg width={60} height={6} aria-hidden>
                  <rect x={0} y={0} width={60} height={6} className="sp-area-cut" />
                  <rect x={0} y={0} width={t ? (h / t) * 60 : 0} height={6} className="sp-area" /></svg></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </aside>
  );
}

function Boundary({ data, onStep }: { data: Rec; onStep: (s: string) => void }) {
  const b: Rec[] = data.boundary || [];
  if (!b.length) return <p className="muted small">Nothing held relates to anything outside the slice.</p>;
  const nouns: Rec = data.nouns || {};
  return (
    <table className="sp-boundary">
      <thead><tr><th>Leaves the slice by</th><th className="sp-num">edges</th><th>from → to</th><th>a click adds</th></tr></thead>
      <tbody>
        {b.map((r) => (
          <tr key={r.step}>
            <th scope="row"><Step step={r.step} onStep={onStep}>{r.direction === "in" ? `← ${r.relation}` : `${r.relation} →`}</Step></th>
            <td className="sp-num">{n(r.edges)}</td>
            <td className="small">{(r.bundles || []).map((x: Rec, i: number) => (
              <span key={i}>{i ? "; " : ""}{plural(x.near_kind, 2, nouns)} of {x.near_name} → {plural(x.far_kind, 2, nouns)}</span>))}</td>
            <td className="small">{r.adds ? kindsLine(r.adds_by_kind || {}, nouns) : <span className="muted">nothing new (all within reach)</span>}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Parts({ data, onStep }: { data: Rec; onStep: (s: string) => void }) {
  const held: Rec[] = (data.parts || []).filter((p: Rec) => p.held);
  if (!held.length) return null;
  const by = new Map<string, Rec[]>();
  for (const p of held) by.set(p.kind, [...(by.get(p.kind) || []), p]);
  const nouns: Rec = data.nouns || {};
  return (
    <section className="sp-box" aria-label="Parts held">
      <header className="sp-box-head"><span className="sp-box-name">Parts</span> <span className="muted small">{n(held.length)} held</span></header>
      <table className="sp-rows">
        <tbody>
          {[...by.entries()].map(([k, ps]) => (
            <tr key={k}>
              <th scope="row"><Step step={nouns[k] || null} onStep={onStep}>{nouns[k] || k}</Step></th>
              <td className="sp-num">{n(ps.length)}</td>
              <td className="sp-names">{ps.map((p, i) => <span key={p.key}>{i ? ", " : ""}<Step step={p.step} onStep={onStep}>{p.name}</Step></span>)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function when(t: number): string {
  if (!t) return "";
  const d = new Date(t * 1000);
  return d.toISOString().slice(0, 16).replace("T", " ");
}

export function SlicePicture({ data, onStep, onQuery, empty }: { data: Rec; onStep: (s: string) => void; onQuery: (q: string) => void;
  /** the words when it holds nothing (none: what the last step cut) */
  empty?: string }) {
  const nouns: Rec = data.nouns || {};
  const total = data.total || 0;
  const boxes: Rec[] = data.boxes || [];
  const last: Rec | undefined = (data.steps || [])[(data.steps || []).length - 1];
  const t: Rec = data.time || {};
  return (
    <div className="slice-picture" data-testid="slice-picture">
      <Trail data={data} onQuery={onQuery} onStep={onStep} />
      <div className="sp-main">
        <p className="sp-held">
          <strong>{n(total)}</strong> held{total ? `: ${kindsLine(data.held || {}, nouns, data.kinds)}` : ""}
          {data.distinct_events && data.held?.event && data.distinct_events !== data.held.event ? ` (${n(data.distinct_events)} distinct events)` : ""}
          {(data.context || []).length ? <span className="muted"> · within {(data.context as Rec[]).map((c) => `${c.kind} ${c.name}`).join(", ")}</span> : null}
        </p>
        {!total && empty ? <p className="note small" role="status">{empty}</p> : !total && (
          <p className="note small" role="status">This slice holds nothing{last && last.step !== "all" ? <>: <code>{last.step}</code> cut {n(Object.values((last.cut || {}) as Rec).reduce((a: number, b: any) => a + Number(b), 0))}</> : ""}. A step earlier in the trail holds what it cut.</p>
        )}
        {boxes.map((b) => <Box key={b.key} b={b} nouns={nouns} onStep={onStep} />)}
        <Parts data={data} onStep={onStep} />
        {total > 0 && (
          <section className="sp-box" aria-label="Its boundary">
            <Boundary data={data} onStep={onStep} />
          </section>
        )}
        {(t.counts || []).some((c: number) => c > 0) && (
          <div className="sp-time">
            <span className="muted small">The held record over the window</span>
            <Strip counts={t.counts} w={480} h={28} />
            <span className="muted small sp-time-ends"><span>{when(t.from)}</span><span>{when(t.to)}</span></span>
          </div>
        )}
        {(data.notes || []).length > 0 && (
          <ul className="sp-notes small">{(data.notes as string[]).map((x, i) => <li key={i}>{x}</li>)}</ul>
        )}
      </div>
    </div>
  );
}

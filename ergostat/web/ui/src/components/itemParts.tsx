import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { ago, dur, nowS, stamp } from "../lib/format";
import { dashboardHref, diagramHref, eventsHref, goalHref, itemHref, projectionHref } from "../lib/hrefs";
import { knownProjections, projectionsOfId } from "../lib/routes";
import { usePanelApi } from "./panels/usePanelApi";
import { eventName } from "./charts/ItemCharts";
import { Meta, Pager } from "./controls";
import { useShowEvent } from "./events";
import { FieldValue, isShort } from "./items";
import { Table } from "./Table";
import { AppLink, Empty, Note } from "./ui";

/* An item's parts (pages.js pageItem), each drawn from its answer (GET /api/items/ID, `d`): its projection, state and age
   (with what it belongs to, and its path on the diagrams); why it is not done (GET /api/why); its relations both ways;
   its fields (its projection's chosen first; nested maps as rows, a built-in's bookkeeping folded); what was refused;
   and its history: each event, newest first, with what it changed. The Item page and any dashboard draw them alike
   (panels/kinds/items.tsx). */

/** An event of the item's record by its id, as a link that opens it; its type alone when it is not on the record. */
export function useEventLink(d: any): (eid: string, type: string) => ReactNode {
  const showEvent = useShowEvent();
  return (eid, type) => {
    const e = (d.record || []).find((x: any) => x.id === eid);
    return e ? <a href="#" className="plain" title={`event ${eid}`} onClick={(ev) => { ev.preventDefault(); showEvent(e); }}>{type}</a> : <span>{type}</span>;
  };
}

/** Whether its projection is one of ergostat's own (ergostat.*): its items are ergostat's bookkeeping. */
export const builtIn = (d: any) => String(d?.projection || d?.projection_of?.name || "").startsWith("ergostat.");

/** The owner-facing object a built-in bookkeeping item belongs to: a modelling request raised for a group of
 *  unexplained events is that group's (ergostat.unexplained/ID, the one thing the owner watches). Null: none. */
export function belongsTo(d: any): { id: string; projection: string; says: string } | null {
  const f = d?.fields || {};
  if (d?.projection === "ergostat.modelling-request" && f.source === "events" && typeof f.about === "string" && f.about.startsWith("events:")) {
    const g = f.group || {};
    const label = `${g.type || "(no type)"}${g.source ? ` from ${g.source}` : ""}${g.shape ? ` shaped {${g.shape}}` : ""}`;
    return { id: `ergostat.unexplained/${f.about.slice("events:".length)}`, projection: "ergostat.unexplained", says: `This is the group ${label}` };
  }
  if (d?.projection === "ergostat.modelling-request" && (f.source === "check" || f.source === "craft") && f.code) {
    const id = typeof f.finding === "string" ? f.finding : `${FINDING}/${f.code}@${f.about || "model"}`;
    return { id, projection: FINDING, says: `This is work on the ${f.source === "craft" ? "craft note" : "finding"} ${f.code} about ${f.about || "the model"}` };
  }
  return null;
}

/** Its projection, state, when it is expected done (and why it waits), how many events, its first and latest; first,
 *  what it is beside that (ItemNotes) and what it belongs to (a built-in's owner-facing object); last, its path drawn
 *  on the diagrams. */
export function ItemSummary({ d }: { d: any }) {
  const k = d.projection_of;
  const of = belongsTo(d);
  const counted = !!d.path?.some((st: any) => st.stock || st.flow || st.block);
  return (
    <>
      <ItemNotes d={d} />
      {of && <p className="item-belongs" data-testid="belongs-to">{of.says}:{" "}
        <Link to={itemHref(of.id, undefined, of.projection)}>{of.id}</Link></p>}
      <Meta rows={[
        ["Projection", k ? <Link to={projectionHref(k.name)}>{k.name}</Link> : <span className="muted">none (no projection matches this id)</span>],
        ["State", d.state && <span><b>{d.state}</b> for {dur(nowS() - d.entered)}</span>],
        ["Expected done", d.eta?.unscheduled ? <span data-eta="">not scheduled: {d.eta.said || "it cannot move"}</span>
          : d.eta?.p50 && <span data-eta=""><b>{stamp(d.eta.p50)}</b>{d.eta.p90 ? <span className="muted"> (90% by {stamp(d.eta.p90)})</span> : null}
            {d.eta.why && <span className="muted eta-why">; {d.eta.waits_in ? `waiting in ${d.eta.waits_in}: ` : ""}{d.eta.why}</span>}</span>],
        ["Events", String(d.events)],
        ["First", ago(d.first)],
        ["Latest", <span>{d.latest}<span className="muted">, {ago(d.last)}</span></span>],
        ["On the diagrams", counted && <span className="went">
          <a href={diagramHref({ item: d.id })}>its path in System dynamics</a>, <a href={diagramHref({ view: "blocks", item: d.id })}>in Blocks</a>
        </span>],
      ]} />
    </>
  );
}

/** What it is, beside its projection and state, when that needs saying: not in the model (no projection matches its
 *  id), seen by several projections, a model change that drafts projections, a group of unexplained events. */
export function ItemNotes({ d }: { d: any }) {
  const f = d.fields || {};
  return (
    <>
      {!d.projection_of && String(d.id).includes("/") && <Unmodelled id={d.id} />}
      {(d.projections || []).length > 1 && <SeenBy d={d} />}
      {f.drafted && typeof f.drafted === "object" && <Drafted id={d.id} drafted={f.drafted} />}
      {d.projection === UNEXPLAINED && <Unexplained f={f} />}
      {d.projection === FINDING && <Finding f={f} state={d.state} />}
    </>
  );
}

/** A model change that drafts projections (the modelling subsystem's drafter, SPEC §12e): each opened in the workbench
 *  with the draft loaded (/?workbench=NAME&proposal=ID), to edit before saving, or accepted as it is. */
function Drafted({ id, drafted }: { id: string; drafted: Record<string, string> }) {
  const pid = id.slice(id.indexOf("/") + 1);
  return (
    <div className="unmodelled-note" role="note" data-testid="drafted">
      <p>This change drafts {Object.keys(drafted).length === 1 ? "a projection" : "projections"}:{" "}
        {Object.keys(drafted).map((n, i) => (
          <span key={n}>{i ? ", " : ""}<AppLink to={`/?workbench=${encodeURIComponent(n)}&proposal=${encodeURIComponent(pid)}`}>
            open {n} in the workbench</AppLink></span>
        ))}{" "}(edit it there before saving, or accept the change as it is).</p>
    </div>
  );
}

const UNEXPLAINED = "ergostat.unexplained";
const FINDING = "ergostat.finding";

/** Where a part of the model is drawn (a finding's `about`: goal.x, block.y, stock.z, projections.k): its goal page,
 *  its projection's list, or the diagram around it (Blocks for a block). Null: the model as a whole. */
export function partHref(about: string): string | null {
  const [kind, ...rest] = about.split(".");
  const name = rest.join(".");
  if (!name) return null;
  if (kind === "goal") return goalHref(name);
  if (kind === "projections" || kind === "projection") return projectionHref(name);
  if (kind === "block") return diagramHref({ view: "blocks", around: `block/${name}` });
  if (["stock", "flow", "auxiliary"].includes(kind)) return diagramHref({ around: `${kind}/${name}` });
  return null;
}

/** A finding of check's, or of a model measure's (the built-in ergostat.finding, SPEC §12e): the part it is about,
 *  linked, what it says, where it is written, and its modelling request, when modelling is working on it. */
function Finding({ f, state }: { f: Record<string, any>; state?: string }) {
  const to = typeof f.about === "string" ? partHref(f.about) : null;
  return (
    <div className="unmodelled-note" role="note" data-testid="finding">
      <p><b>{f.level === "craft" ? "A craft note" : f.level === "note" ? "A note" : "A finding"}</b> about{" "}
        {to ? <AppLink to={to}>{f.about}</AppLink> : <span>{f.about || "the model"}</span>}
        {f.where ? <span className="muted"> ({f.where})</span> : null}
        {state === "resolved" ? <span className="muted">: resolved, check no longer finds it</span> : null}
        {state === "dismissed" ? <span className="muted">: its request dismissed by the owner</span> : null}
        {f.request && <>{" · "}<AppLink to={itemHref(f.request)}>its modelling request</AppLink></>}
        {f.event && <>{" · "}<AppLink to={eventsHref("q=" + encodeURIComponent(`item == ${lit(f.about)}`))}>its residual's events</AppLink></>}
      </p>
      {f.says && <p className="small">{f.says}</p>}
    </div>
  );
}

/** A literal of the event query (the workbench's language): quoted as written, or as JSON when it holds a quote. */
const lit = (v: unknown) => { const t = String(v ?? ""); return /['\\]/.test(t) ? JSON.stringify(t) : `'${t}'`; };

/** The event query of a group of unexplained events: its source and type. */
export const groupQuery = (f: Record<string, any>) => `source == ${lit(f.source)} and type == ${lit(f.type)}`;

/** A group of the events no projection takes (the built-in ergostat.unexplained, SPEC §12e): its events on the Events
 *  dashboard (q=: by its source and type; the unexplained ones alone with unexplained()), the change that drafts a
 *  projection for it (opened in the workbench), and its examples, shown whole. Its modelling request is bookkeeping:
 *  never linked, the group is the one thing the owner watches. */
function Unexplained({ f }: { f: Record<string, any> }) {
  const q = groupQuery(f);
  const pid = typeof f.change === "string" ? f.change.slice(f.change.indexOf("/") + 1) : "";
  return (
    <div className="unmodelled-note" role="note" data-testid="unexplained">
      <p>
        <AppLink to={eventsHref("q=" + encodeURIComponent(q))}>all its events</AppLink>
        {" · "}<AppLink to={eventsHref("q=" + encodeURIComponent(`${q} and unexplained()`))}>the unexplained ones</AppLink>
        {f.shape ? <span className="muted"> (shaped {"{"}{f.shape}{"}"})</span> : null}
        {f.change && <>{" · "}<AppLink to={itemHref(f.change)}>its draft{f.round > 1 ? ` (round ${f.round})` : ""}</AppLink></>}
        {f.state === "waiting" && <>{" · "}<AppLink to={dashboardHref("inbox")}>it waits for you in the Inbox</AppLink></>}
        {f.state === "waiting" && pid && (f.drafts || []).map((n: string) => (
          <span key={n}>{" · "}<AppLink to={`/?workbench=${encodeURIComponent(n)}&proposal=${encodeURIComponent(pid)}`}>
            Open {n} in the workbench</AppLink></span>
        ))}
      </p>
      {(f.why || f.latest) && <p className="muted small">{f.state}: {f.why || f.latest}</p>}
      {(f.examples || []).length > 0 && (
        <details open>
          <summary>Its newest {f.examples.length === 1 ? "event" : `${f.examples.length} events`}, whole</summary>
          {(f.examples as string[]).map((e) => <Example key={e} id={e} />)}
        </details>
      )}
    </div>
  );
}

function Example({ id }: { id: string }) {
  const got = usePanelApi<any>(`events/${encodeURIComponent(id)}`, {}, null);
  return <pre className="small" data-testid="unexplained-example">{got.data ? JSON.stringify(got.data, null, 2) : id}</pre>;
}

/** An id several projections see: an item of each, each at its projection's address; this one is the one its answer
 *  names (``projection``). */
function SeenBy({ d }: { d: any }) {
  return (
    <div className="unmodelled-note" role="note" data-testid="seen-by">
      <p>{d.projections.length} projections see {d.id}, each folding its events its own way:{" "}
        {d.projections.map((k: string, n: number) => (
          <span key={k}>{n ? ", " : ""}<AppLink to={itemHref(d.id, undefined, k)}>{k}</AppLink>{k === d.projection ? " (shown here)" : ""}</span>
        ))}.</p>
    </div>
  );
}

/** An id no projection of the model matches: its events are on the record, but the model does not say what they are.
 *  Says so, and the projection that would take it in (its id's first part, PREFIX/*), as YAML to add. */
function Unmodelled({ id }: { id: string }) {
  const prefix = id.includes("/") ? id.slice(0, id.indexOf("/")) : id;
  const name = prefix.toLowerCase().replace(/[^a-z0-9-]+/g, "-").replace(/^-+|-+$/g, "") || "thing";
  const own = knownProjections().filter((p) => p.declared);
  return (
    <div className="unmodelled-note" role="note" data-testid="unmodelled">
      <p><b className="lvl-warn">Not in the model.</b> No projection matches {id}
        {own.length ? <> (the model's: {own.map((p) => `${p.name} matches ${p.id}`).join(", ")})</> : null}.
        {" "}Its events are on the record; this page folds them as they are. To model it, add a projection:</p>
      <pre>{`projections:\n  ${name}:\n    query: key.startswith('${prefix}/')`}</pre>
    </div>
  );
}

/** Whether there is anything worth saying of why it is not done (GET /api/why's answer): an unfinished item of the
 *  model's own projections, with a cause known and someone to act on it. Never for ergostat's built-in projections. */
export const whySays = (why: any) => !!(why && why.known && !why.done && why.root && why.root.kind !== "unknown"
  && !String(why.kind || why.item || "").startsWith("ergostat."));

/** A link of the answer that is not the item's own page (a link back to the page it is on says nothing). */
const elsewhere = (link: string | null | undefined, item: string) => {
  if (!link) return false;
  let at = link;
  try { at = decodeURIComponent(link); } catch { /* as it is */ }
  return !at.split("?")[0].endsWith(`/${item}`);
};

/** Why it is not done, in one line: what holds it and who is to act (and the command); the whole answer (`ergostat
 *  why`'s paragraph and its evidence) behind a "why" disclosure. */
export function ItemWhy({ why }: { why: any }) {
  const r = why.root || {};
  const evidence: any[] = why.evidence || [];
  return (
    <div className="note why" data-why={r.kind || "unknown"}>
      <p className="why-line">Waiting: {r.says}. Next: {r.owner} to {r.action}{r.command && <>{" "}<code>{r.command}</code></>}.</p>
      <details className="why-more">
        <summary>why</summary>
        <p className="small">{why.summary}</p>
        {evidence.length > 0 && (
          <ul className="small">
            {evidence.slice(0, 6).map((e: any) => <li key={`${e.says}|${e.link}`}>{e.link && elsewhere(e.link, why.item) ? <a href={e.link}>{e.says}</a> : e.says}</li>)}
          </ul>
        )}
      </details>
    </div>
  );
}

const relationRows = (r: any): [string, string[], any][] => !r ? [] : [
  ...Object.entries<string[]>(r.out || {}).map(([n, ids]) => [n, ids, r.relations?.[n]] as [string, string[], any]),
  ...Object.entries<string[]>(r.in || {}).map(([n, ids]) => [n, ids, null] as [string, string[], any]),
];

/** Whether it names, or is named by, anything. */
export const hasRelations = (d: any) => relationRows(d.relations).length > 0;

/** Its relations both ways (pages.js relationsView): what it names, and what names it, each related item's state. */
export function ItemRelations({ d }: { d: any }) {
  const r = d.relations, k = d.projection_of;
  const rows = relationRows(r);
  if (!rows.length) return <p className="muted">It names no other item, and none names it.</p>;
  return (
    <>
      {r.waiting?.length ? <Note><b>Waiting on </b>{r.waiting.join(", ")}: not finished yet.</Note>
        : r.relations && Object.values<any>(r.relations).some((x) => x.precedence) ? <Note>Nothing it waits on is unfinished.</Note> : null}
      <Table caption="Relations" className="fields relations">
        <Table.Body>
          {rows.map(([n, ids, rel]) => (
            <tr key={n}>
              <th scope="row">
                {n.replace(/_/g, " ")}
                <span className="muted small rule">{rel ? (rel.precedence ? " precedence" : rel.group ? " parent" : "") : " derived"}</span>
              </th>
              <td>
                {ids.map((i, j) => {
                  const x = r.items?.[i];
                  return (
                    <span key={i} className="rel-item">
                      {j > 0 && <br />}
                      <Link to={itemHref(i, undefined, x?.projection)} title={x?.name ? i : undefined}>{x?.name || i}</Link>
                      <span className="muted">{x ? ` ${x.done ? "✓ " : ""}${x.state || ""}${x.title ? " · " + x.title : ""}` : " not recorded"}</span>
                    </span>
                  );
                })}
              </td>
            </tr>
          ))}
        </Table.Body>
      </Table>
      {k && <Note>All of them in <a href={`${projectionHref(k.name, "view=graph")}`}>the graph</a>.</Note>}
    </>
  );
}


/** A string that names an item of one of the model's projections (not the item `self`): its id. */
const itemNamed = (v: unknown, self?: string) =>
  typeof v === "string" && v !== self && /^[^\s/]+\/\S+$/.test(v) && projectionsOfId(v).length > 0 ? v : null;

/** A field's value as readable as it can be: a map as nested key/value rows, a list as a list, a time as a time, a long
 *  text as text, an id of an item as a link to its page (never to `self`, the page it is on). */
export function NestedValue({ name, value, self, depth = 0 }: { name: string; value: unknown; self?: string; depth?: number }): ReactNode {
  const id = itemNamed(value, self);
  if (id) return <Link to={itemHref(id)}>{id}</Link>;
  if (Array.isArray(value)) {
    if (!value.length) return <span className="muted">none</span>;
    if (depth > 4) return <span className="mono small">{JSON.stringify(value)}</span>;
    return (
      <ul className="field-list">
        {value.map((v, i) => <li key={i}><NestedValue name={name} value={v} self={self} depth={depth + 1} /></li>)}
      </ul>
    );
  }
  if (value && typeof value === "object") {
    const es = Object.entries(value as Record<string, unknown>);
    if (!es.length) return <span className="muted">none</span>;
    if (depth > 4) return <span className="mono small">{JSON.stringify(value)}</span>;
    return (
      <dl className="field-map">
        {es.map(([k, v]) => (
          <div key={k} className="field-map-row" data-key={k}><dt>{k.replace(/_/g, " ")}</dt>
            <dd><NestedValue name={k} value={v} self={self} depth={depth + 1} /></dd></div>
        ))}
      </dl>
    );
  }
  return <FieldValue name={name} value={value} />;
}

/** Its fields: its projection's chosen first, in their order, then the rest by name. A built-in's (ergostat.*) fields
 *  its projection does not choose are ergostat's bookkeeping, folded apart. */
export function ItemFields({ d }: { d: any }) {
  const k = d.projection_of;
  const fields: Record<string, unknown> = d.fields || {};
  const first: string[] = (k?.show || []).filter((f: string) => f in fields);
  const order = [...first, ...Object.keys(fields).filter((f) => !first.includes(f)).sort()].filter((f) => f !== "lease");
  const own = builtIn(d) ? order.filter((f) => first.includes(f)) : order;
  const kept = builtIn(d) ? order.filter((f) => !first.includes(f)) : [];
  const fname = (f: string) => (
    <>
      {f.replace(/_/g, " ")}
      {!builtIn(d) && (k?.events?.["*"]?.[f] || k?.fold?.[f]) && <span className="muted small rule" title="how every event it reads folds into it">
        {" "}{k?.events?.["*"]?.[f] || k.fold[f]}</span>}
    </>
  );
  const list = (fs: string[]) => {
    const grid = fs.filter((f) => isShort(fields[f]) && !itemNamed(fields[f], d.id));
    return (
      <>
        {grid.length > 0 && (
          <div className="field-grid">
            {grid.map((f) => (
              <div className="field" data-field={f} key={f}>
                <div className="field-name">{fname(f)}</div>
                <div><FieldValue name={f} value={fields[f]} /></div>
              </div>
            ))}
          </div>
        )}
        {fs.filter((f) => !grid.includes(f)).map((f) => (
          <div className="field-block" data-field={f} key={f}>
            <h3>{fname(f)}</h3>
            <NestedValue name={f} value={fields[f]} self={d.id} />
          </div>
        ))}
      </>
    );
  };
  if (!order.length) return <p className="muted">No fields: its events carry no data.</p>;
  return (
    <>
      {own.length ? list(own) : kept.length ? null : <p className="muted">No fields.</p>}
      {kept.length > 0 && (
        <details className="bookkeeping" data-testid="bookkeeping">
          <summary>ergostat's bookkeeping ({kept.length} field{kept.length > 1 ? "s" : ""})</summary>
          {list(kept)}
        </details>
      )}
    </>
  );
}

/** Events recorded that changed nothing: their changeset could not apply, so none of it did. */
export function ItemRefused({ d }: { d: any }) {
  const eventLink = useEventLink(d);
  if (!d.refused?.length) return <p className="muted">Nothing refused: every event's change applied.</p>;
  return (
    <>
      <Note>Events recorded that changed nothing: their changeset could not apply, so none of it did.</Note>
      <div className="panel-table">
        <Table caption="Refused events">
          <Table.Head><Table.Th>when</Table.Th><Table.Th>event</Table.Th><Table.Th>as</Table.Th><Table.Th>why</Table.Th></Table.Head>
          <Table.Body>
            {d.refused.slice().reverse().map((r: any) => (
              <tr key={r.event}>
                <td className="nowrap">{stamp(r.time)}</td><td className="nowrap">{eventLink(r.event, r.type)}</td>
                <td className="muted">{r.form}</td><td>{r.why}</td>
              </tr>
            ))}
          </Table.Body>
        </Table>
      </div>
    </>
  );
}

// ---- its history: each event, newest first, with what it changed

export interface Change { field: string; path: string; op: string; before: unknown; after: unknown }
/** An event of its history as the server answers it (GET /api/items/ID?log=N): the event, the move it made, each field
 *  change it made, why it was refused. */
export interface LogEntry { event: any; move?: any; changes: Change[]; refused?: string | null }
export interface Entry { e: any; evs: any[]; move?: any; changes: Change[]; refused?: string }

/** Its history's entries, newest first, as drawn: a run of events in a row of one kind that changed nothing, one
 *  entry. */
export function historyOf(log: LogEntry[]): Entry[] {
  const out: Entry[] = [];
  const nothing = (x: Entry) => !x.move && !x.changes.length && !x.refused;
  for (const l of log) {
    const e = l.event;
    const entry: Entry = { e, evs: [e], move: l.move || undefined, changes: l.changes || [], refused: l.refused || undefined };
    const last = out[out.length - 1];
    if (last && nothing(last) && nothing(entry) && last.e.type === e.type && (last.e.kind || "") === (e.kind || "")
      && (last.e.source || "") === (e.source || "")) last.evs.push(e);
    else out.push(entry);
  }
  return out;
}

/** A value in a change, shortly: a map or a list said by its size, the rest as a field's value is in a cell. */
function Brief({ name, v }: { name: string; v: unknown }) {
  if (Array.isArray(v)) return <span className="muted">{v.length ? `a list of ${v.length}` : "an empty list"}</span>;
  if (v && typeof v === "object") {
    const ks = Object.keys(v);
    return <span className="muted" title={ks.join(", ")}>{ks.length ? `${ks.slice(0, 3).join(", ")}${ks.length > 3 ? ", …" : ""}` : "an empty map"}</span>;
  }
  return <FieldValue name={name} value={v} cell />;
}

function ChangeLine({ c }: { c: Change }) {
  const where = c.path.replace(/^\//, "").split("/").map((s) => s.replace(/~1/g, "/").replace(/~0/g, "~")).join(" · ") || c.field;
  const was = c.before !== undefined && c.before !== null;
  const is = c.after !== undefined && c.after !== null && c.op !== "remove";
  return (
    <li className="history-change" data-field={c.field}>
      <span className="history-field">{where}</span>{" "}
      {is && was ? <><s className="history-before"><Brief name={c.field} v={c.before} /></s> → <Brief name={c.field} v={c.after} /></>
        : is ? <>set to <Brief name={c.field} v={c.after} /></>
        : was ? <>removed <span className="muted">(was <Brief name={c.field} v={c.before} />)</span></> : <span className="muted">{c.op}</span>}
    </li>
  );
}

export const HISTORY_PAGE = 25;

/** Its history, a page of it (`log`, newest first; the server pages it, `pager` its pages): each event, when, its kind,
 *  who wrote it, the move it made (from → to) and each field it changed (old → new); one that changed nothing says so;
 *  the event itself, whole, when opened. `d`: the answer's head (id, projection, how many, its transcript's, its
 *  roll-up). */
export function ItemHistory({ d, log, pager }: { d: any; log: LogEntry[]; pager?: ReactNode }) {
  const all = historyOf(log);
  const nothing = (x: Entry) => !x.move && !x.changes.length && !x.refused;
  return (
    <>
      {d.transcript_events > 0 && (
        <Note>{d.transcript_events} more events are its transcript's lines (claude.*), folded into its fields;{" "}
          <Link to={eventsHref(`item=${encodeURIComponent(d.id)}`)}>all of them in the Events</Link>.</Note>
      )}
      {pager}
      {all.length ? (
        <ol className="item-history" aria-label="Its history, newest first">
          {all.map((x) => {
            const e = x.e, n = x.evs.length;
            return (
              <li key={e.id} id={`event-${e.id}`} className={`history-entry${nothing(x) ? " quiet" : ""}`} data-event={e.id}>
                <div className="history-head">
                  <span className="history-when nowrap">{n > 1 ? `${stamp(x.evs[n - 1].time)} to ${stamp(e.time)}` : stamp(e.time)}</span>{" "}
                  <b className="history-kind" title={e.type}>{eventName(e, d.projection)}</b>
                  {n > 1 && <span className="muted"> ×{n}</span>}
                  {e.source && <span className="muted history-by"> by {e.source}</span>}
                  {x.move && <span className="history-move" data-from={x.move.from || ""} data-to={x.move.to}>{" "}
                    <span className="stbox">{x.move.from || "arrived"}</span> → <span className="stbox on">{x.move.to}</span></span>}
                  {nothing(x) && <span className="muted small"> changed nothing</span>}
                </div>
                {x.changes.length > 0 && <ul className="history-changes">{x.changes.map((c, i) => <ChangeLine key={`${c.path}|${i}`} c={c} />)}</ul>}
                {x.refused && <p className="small lvl-warn history-refused">refused: {x.refused}</p>}
                <details className="history-raw">
                  <summary className="small muted">{n > 1 ? `the ${n} events` : "the event"}</summary>
                  {x.evs.map((y) => <pre key={y.id} className="small">{JSON.stringify(y, null, 2)}</pre>)}
                </details>
              </li>
            );
          })}
        </ol>
      ) : <Empty>No events.</Empty>}
      {d.rollup && (
        <Note>Its {d.rollup.archived?.events} oldest events, up to {stamp(d.rollup.last)}, are rolled up into one snapshot and archived.</Note>
      )}
    </>
  );
}

/** Its pages of history: page `at` of `total` events, HISTORY_PAGE a page. */
export function HistoryPager({ total, at, shown, onPage }: { total: number; at: number; shown: number; onPage: (n: number) => void }) {
  if (total <= HISTORY_PAGE) return null;
  return <Pager total={total} offset={(at - 1) * HISTORY_PAGE} shown={shown} size={HISTORY_PAGE} what="events" onPage={onPage} />;
}

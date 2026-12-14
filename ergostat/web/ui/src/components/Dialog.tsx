import {
  useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode,
} from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { ESCAPE, useEscape } from "../lib/escape";
import { AGENT, GOAL, type PageName } from "../lib/pages";
import { idOf, isMaterialization, keyOf, materializationsOfId } from "../lib/routes";
import { resolve } from "../lib/systemRoutes";
import { kindOf } from "../lib/designs";
import { ownOf, useDashboards } from "../state/dashboards";
import { usePage } from "../state/design";
import { DashboardScope, type Variables } from "../state/variables";
import { DialogContext, type OpenOptions } from "./dialogContext";
import { PanelBox } from "./panels/PanelBox";
import { filled, flatten, normalizeDashboard } from "./panels/normalize";
import type { PanelDef } from "./panels/types";
import { useApi } from "../hooks/useApi";
import { AppLink, Loading } from "./ui";

/* The dialog (the Design Bible's B3 with a panel; its proposal docs/bible/proposals/dialogs.md, approved 2026-12-04):
   ONE panel of another page, by reference (`/t/agents/integrator#chat`: the agent page's `chat`), bound as that page
   binds it, shown at the right edge without leaving the page under it. Not a component (it draws no shape): a frame.

   - A side sheet in the side panel's place (one thing at the right edge: it replaces the side panel), taking the
     width and never covering the page: the panel's size its width (s 420, m 560, l and full half the window at most),
     the page always keeping 560 px; narrower, and on a phone (under 760 px), the whole width under the header.
   - In the address as `dialog=` (never a path): the first open adds one history entry, a second replaces it, so Back
     closes it in one step; × and Escape go back when this page added it, else take `dialog=` out (replace): closing
     never leaves the page. A value that does not resolve (another origin, a page the router does not know, a panel its
     design has not) opens nothing and says so in one grey line.
   - A landmark (`aside`, complementary, named by its title), in DOM order after the page's main region: no focus
     trap. Focus to its title on open (to the send box when opened by Open its chat on a wide screen), back to its
     opener on close (or to the diagram's part, or its canvas, when the opener is gone).
   - Escape: its layer of the app's one order (lib/escape.ts). Flat: a hairline at its left, no shadow, no dimming.
   - A conversation (a transcript panel, a chat) is not a sheet: a large dialog centred over the page (the owner,
     2026-12-05: "it should open as a dialog box and not part of the right side-bar"), modal (role dialog, focus kept
     in it, the page under it covered flat in its own background, no shadow), closed by ×, Escape or a click outside
     it. Its text set as pages to read (Transcript.tsx). */

const NARROW = 760;          // under this, a phone: the whole width
const KEEP = 560;            // the page keeps at least this much beside it
const WIDTHS: Record<string, number> = { s: 420, m: 560 };

/** The history entry this page added for its dialog (react-router's `idx` in history.state), so × goes back to it. */
let pushedAt: number | null = null;
const historyIdx = (): number | null => {
  const i = (window.history.state as { idx?: unknown } | null)?.idx;
  return typeof i === "number" ? i : null;
};

export function DialogProvider({ children }: { children: ReactNode }) {
  const [q] = useSearchParams();
  const loc = useLocation();
  const navigate = useNavigate();
  const value = q.get("dialog");
  const opts = useRef<OpenOptions>({});
  const without = useCallback(() => {
    const n = new URLSearchParams(window.location.search);
    n.delete("dialog");
    const s = n.toString();
    return { pathname: window.location.pathname, search: s ? `?${s}` : "", hash: window.location.hash };
  }, []);

  const open = useCallback((target: string, o: OpenOptions = {}) => {
    const [path] = target.split("#");
    if (path === window.location.pathname) { navigate(target); return; }     // its own page's panel: in place, never a dialog
    opts.current = o;
    const n = new URLSearchParams(window.location.search);
    const had = n.get("dialog");
    n.set("dialog", target);
    const to = { pathname: window.location.pathname, search: `?${n}`, hash: window.location.hash };
    if (had) navigate(to, { replace: true, state: window.history.state?.usr });   // a second: replaces the first
    else { navigate(to); pushedAt = historyIdx(); }
  }, [navigate]);

  const close = useCallback(() => {
    if (!new URLSearchParams(window.location.search).get("dialog")) return;
    if (pushedAt != null && historyIdx() === pushedAt) { pushedAt = null; navigate(-1); }
    else { pushedAt = null; navigate(without(), { replace: true }); }
  }, [navigate, without]);

  useEscape(ESCAPE.dialog, close, !!value);

  // one thing at the right edge: the side panel gives way to the dialog, and a part clicked while it is open opens its
  // side panel in its place (Detail.tsx calls `leave`: a new entry, so Back reopens the dialog)
  const leave = useCallback(() => { pushedAt = null; navigate(without()); }, [navigate, without]);
  const shown = useRef(value);
  // focus: in on open, back on close
  useEffect(() => {
    const was = shown.current;
    shown.current = value;
    if (value && !was) {
      const o = opts.current;
      const wide = window.innerWidth >= NARROW;
      let tries = 0, titled = false;
      const t = window.setInterval(() => {        // (once its panel is drawn: the box, else its title)
        const sheet = document.getElementById("dialog");
        const box = o.box && wide ? sheet?.querySelector<HTMLTextAreaElement>("[data-send] textarea:not([disabled])") : null;
        if (box) { box.focus({ preventScroll: true }); window.clearInterval(t); return; }
        const title = sheet?.querySelector<HTMLElement>("[data-dialog-title]");
        if (title && !titled) { title.focus({ preventScroll: true }); titled = true; }
        if (++tries > 50 || (titled && (!o.box || !wide))) window.clearInterval(t);
      }, 100);
      if (o.reveal) {                             // the part it is about, panned into the narrowed canvas
        for (const ms of [60, 400]) window.setTimeout(() => window.dispatchEvent(new CustomEvent("ergostat:reveal", { detail: o.reveal })), ms);
      }
      return () => window.clearInterval(t);
    }
    if (!value && was) {
      const o = opts.current;
      opts.current = {};
      // its opener, else the part it was about, else the diagram's canvas: the first that takes focus
      const part = o.reveal ? document.querySelector<HTMLElement>(`#main [data-id="${CSS.escape(o.reveal)}"]`) : null;
      // (the page under it may be laid out again as its width changes, the dialog taking half of it and giving it
      // back: the opener drawn afresh is the link to the same address, found again while focus has gone nowhere)
      const href = o.opener instanceof HTMLAnchorElement ? o.opener.getAttribute("href") : null;
      const openerNow = (): HTMLElement | null => (o.opener && (o.opener as HTMLElement).isConnected ? o.opener as HTMLElement
        : href ? document.querySelector<HTMLElement>(`#main a[href="${CSS.escape(href)}"]`) : null);
      const back = () => {
        for (const el of [openerNow(), part, document.querySelector<HTMLElement>("#main svg.canvas")]) {
          el?.focus?.({ preventScroll: true });
          if (el && document.activeElement === el) return true;
        }
        return false;
      };
      back();
      if (href) {
        let tries = 0;
        const t = window.setInterval(() => {
          const lost = !document.activeElement || document.activeElement === document.body;
          const el = openerNow();
          if (lost && el) el.focus({ preventScroll: true });
          if (++tries > 20) window.clearInterval(t);
        }, 100);
        return () => window.clearInterval(t);
      }
    }
    return undefined;
  }, [value]);

  // its width: the panel's size, the page keeping 560 px; else the whole width
  const [vw, setVw] = useState(() => window.innerWidth);
  useEffect(() => {
    const r = () => setVw(window.innerWidth);
    window.addEventListener("resize", r);
    return () => window.removeEventListener("resize", r);
  }, []);
  const api = useMemo(() => ({ value, open, close, leave }), [value, open, close, leave]);
  return (
    <DialogContext.Provider value={api}>
      {children}
      <Sheet value={value} vw={vw} close={close} key={loc.pathname} />
    </DialogContext.Provider>
  );
}

/** The side sheet: its head (the kind of thing, the panel's name, Open as a page, ×) and the one panel. */
function Sheet({ value, vw, close }: { value: string | null; vw: number; close: () => void }) {
  const title = useId();
  const [size, setSize] = useState<string>("m");
  const [modal, setModal] = useState(false);
  const onSize = useCallback((s: string, m?: boolean) => { setSize(s); setModal(!!m); }, []);
  const box = useRef<HTMLElement>(null);
  useEffect(() => { if (!value) setModal(false); }, [value]);
  const want = WIDTHS[size] ?? Math.round(vw / 2);
  const full = vw < NARROW || vw - want < KEEP;
  const [top, setTop] = useState(0);
  useLayoutEffect(() => {                        // (the whole width: under the header, whatever its height, followed as
    if (!full || !value) return;                 // it grows: a page opened at a dialog's address draws it before its
    const h = document.querySelector("header.bar");   // header has its nav and names)
    const at = () => setTop(h ? Math.round(h.getBoundingClientRect().bottom) : 0);
    at();
    if (!h || typeof ResizeObserver === "undefined") return;
    const seen = new ResizeObserver(at);
    seen.observe(h);
    return () => seen.disconnect();
  }, [full, value, vw]);
  // (a conversation: centred over the page, modal; Tab kept inside it)
  const keep = (e: KeyboardEvent) => {
    if (!modal || e.key !== "Tab" || !box.current) return;
    const all = [...box.current.querySelectorAll<HTMLElement>("a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select, [tabindex]:not([tabindex='-1'])")]
      .filter((el) => el.offsetParent !== null);
    if (!all.length) return;
    const first = all[0], last = all[all.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  };
  const centred = !!value && modal;
  return (
    <>
      {centred && <div className="dialog-scrim" data-dialog-scrim aria-hidden onMouseDown={close} />}
      <aside id="dialog" ref={box} className={centred ? "dialog-modal" : `dialog-sheet${full ? " dialog-full" : ""}`}
        hidden={!value} role={centred ? "dialog" : "complementary"} aria-modal={centred || undefined}
        aria-labelledby={title} data-dialog={value || undefined} onKeyDown={keep}
        style={value && !centred ? (full ? { top } : { width: want }) : undefined}>
        {value && <Target value={value} title={title} close={close} onSize={onSize} />}
      </aside>
    </>
  );
}

type Head = { kind: string; name: string };

/** The head of the sheet: the kind of thing small and grey, the panel's name, Open as a page and ×. */
function SheetHead({ head, title, page, close }: { head: Head; title: string; page: string | null; close: () => void }) {
  return (
    <div className="dialog-head">
      <div className="dialog-names">
        <div className="kind" data-dialog-kind>{head.kind}</div>
        <h2 id={title} tabIndex={-1} data-dialog-title>{head.name}</h2>
      </div>
      <span className="dialog-tools">
        {page && <AppLink to={page} className="small" data-dialog-page>Open as a page</AppLink>}
        <button type="button" className="ghost close" aria-label="Close" title="Close (Escape): the page stays" onClick={close}>×</button>
      </span>
    </div>
  );
}

/** What `dialog=` names, read: an in-app path and a panel's id (`/t/agents/integrator#chat`), or why not. */
export function targetOf(value: string): { path: string; id: string } | { problem: string } {
  if (!value.startsWith("/") || value.startsWith("//")) return { problem: "that is not one of this page's addresses" };
  let u: URL;
  try { u = new URL(value, window.location.origin); } catch { return { problem: "that is not an address" }; }
  if (u.origin !== window.location.origin) return { problem: "that is not one of this page's addresses" };
  const id = decodeURIComponent(u.hash.replace(/^#/, ""));
  if (!id) return { problem: "that address names no panel (#ID)" };
  return { path: decodeURIComponent(u.pathname), id };
}

/** The page a dialog's path names and what it binds: its page of one thing (an agent, a goal, an item), as Resolve.tsx
 *  draws it there. */
type Place = { page: PageName; materialization: string; key: string; bind: Record<string, string>; thing: string;
  /** a dashboard the model declares in that page's place (its own show, or a `page:` one) */
  declared?: string };

/** A run's or an episode's page binds its block too, `$agent` (as pages/items/ItemPage.tsx traceWords). */
const traceAgent = (id: string): Record<string, string> => {
  const m = /^ergostat\.(?:run|episode)\/(.+)\/[^/]+$/.exec(id);
  return m ? { agent: m[1] } : {};
};

function usePlace(path: string): Place | null | undefined {
  const { table, list, items, kinds } = useDashboards();
  if (!table || !list) return undefined;
  const at = resolve(table, path);
  const item = (materialization: string | undefined, id: string, system: string): Place => {
    const key = materialization ? keyOf(materialization, id) : id;
    return { page: id.startsWith("session/") ? "session" : "item", materialization: materialization || "", key, thing: id,
      bind: { system, item: id, ...(materialization ? { materialization } : {}), ...traceAgent(id) },
      declared: !materialization || own(materialization, key) ? undefined : ownOf(list, materialization, "show")?.name ?? template("item") };
  };
  const template = (page: string) => list.find((d) => d.page === page)?.name;
  const own = (materialization: string, key: string) => !!items[materialization]?.[key] || (!!kindOf(key) && !!kinds[materialization]?.[kindOf(key)!]);
  if (!at) {               // an item at /item/ID (one no scope holds, as a run's), or under one of ergostat's own materializations
    const [head = "", ...rest] = path.split("/").filter(Boolean);
    if (head === "item" && rest.length) {
      const id = rest.join("/"), ks = materializationsOfId(id);
      return item(ks.length === 1 ? ks[0].name : undefined, id, "");
    }
    if (isMaterialization(head) && rest.length) return item(head, idOf(head, rest.join("/")), "");
    return null;
  }
  if (at.redirect) return null;
  const system = at.scope ?? "";
  if (at.kind === "agent") {
    return { page: "agent", materialization: AGENT, key: at.name, thing: at.name,
      bind: { system, agent: at.name, item: `${AGENT}/${at.name}` }, declared: own(AGENT, at.name) ? undefined : template("agent") };
  }
  if (at.kind === "goal") {
    return { page: "goal", materialization: GOAL, key: at.name, thing: at.name,
      bind: { system, goal: at.name, item: `${GOAL}/${at.name}` }, declared: own(GOAL, at.name) ? undefined : template("goal") };
  }
  if (at.kind === "item" && at.id) return item(at.name, at.id, system);
  return null;
}

/** Where a page is drawn from that is not in the address any more: said in one grey line, nothing opened. */
function Unresolved({ words, title, close }: { words: string; title: string; close: () => void }) {
  return (
    <>
      <SheetHead head={{ kind: "Nothing to show", name: "Not opened" }} title={title} page={null} close={close} />
      <p className="muted small" data-dialog-unresolved>{words}</p>
    </>
  );
}

function Target({ value, title, close, onSize }: { value: string; title: string; close: () => void; onSize: (s: string, modal?: boolean) => void }) {
  const t = targetOf(value);
  const place = usePlace("path" in t ? t.path : "/");
  if ("problem" in t) return <Unresolved words={`The dialog the address names did not open: ${t.problem}.`} title={title} close={close} />;
  if (place === undefined) return <Loading />;
  if (!place) return <Unresolved words={`The dialog the address names did not open: ${t.path} is not a page of one thing here.`} title={title} close={close} />;
  const page = `${t.path}#${t.id}`;
  return place.declared
    ? <DeclaredPanels name={place.declared} place={place} id={t.id} page={page} title={title} close={close} onSize={onSize} />
    : <DesignPanels place={place} id={t.id} page={page} title={title} close={close} onSize={onSize} />;
}

type PanelsProps = { place: Place; id: string; page: string; title: string; close: () => void; onSize: (s: string, modal?: boolean) => void };

function DesignPanels(p: PanelsProps) {
  const { def } = usePage(p.place.page, p.place.materialization, p.place.key);
  return <OnePanel {...p} panels={def.panels} variables={def.variables} />;
}

function DeclaredPanels({ name, ...p }: PanelsProps & { name: string }) {
  const got = useApi<any>(`dashboard/${encodeURIComponent(name)}`, { plain: 1 }, { window: false });
  if (!got.data) return got.error ? <Unresolved words={`The dialog did not open: ${got.error.message}`} title={p.title} close={p.close} /> : <Loading />;
  const d = normalizeDashboard(got.data);
  return <OnePanel {...p} panels={d.panels} variables={d.variables} />;
}

const PAGE_WORD: Record<string, string> = { agent: "agent", goal: "goal", item: "item", session: "session" };

/** The one panel, found by its id on the page, bound as that page binds it, drawn in the page's scope. */
function OnePanel({ place, id, page, title, close, onSize, panels, variables }: PanelsProps & { panels: PanelDef[]; variables?: Variables }) {
  const found = useMemo(() => flatten(panels as unknown[]).find((d) => d.id === id && d.panel !== "row"), [panels, id]);
  const size = String(found?.size || "m");
  const talk = found?.panel === "transcript" || (found as any)?.kind === "transcript";   // (a conversation: centred)
  useEffect(() => { onSize(size, talk); }, [size, talk, onSize]);
  const def = useMemo(() => (found ? { ...filled(found, { ...place.bind, slice: page.split("#")[0] }), quiet: undefined } : null),
    [found, place, page]);
  if (!def) {
    return <Unresolved words={`That panel (${id}) is not on this design's ${PAGE_WORD[place.page] || place.page} page.`} title={title} close={close} />;
  }
  const name = String(def.title || id);
  const trace = /^ergostat\.(run|episode)\/(.+)\/[^/]+$/.exec(place.thing);      // (a run's or an episode's: of its block)
  const kind = trace ? `${trace[1] === "run" ? "A run" : "An episode"} of ${trace[2]}` : `${place.thing} · ${PAGE_WORD[place.page] || place.page}`;
  return (
    <>
      <SheetHead head={{ kind, name }} title={title} page={page} close={close} />
      <div className="dialog-body" data-dialog-panel={id}>
        <DashboardScope variables={variables}>
          <PanelBox def={def} />
        </DashboardScope>
      </div>
    </>
  );
}

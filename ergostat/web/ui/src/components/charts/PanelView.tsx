import { createContext, useContext, type ReactNode } from "react";
import type { Panel } from "../../lib/query";
import type { Said } from "../../lib/says";
import { PanelWidth, useMeasuredWidth } from "./panelSize";

/* A panel's frame, on any page: the figure, its caption under it, and the tools a page puts over its corner. What draws the
   body is its kind's (components/panels/kinds): a Design Bible component from its query's answer (the chart families
   of 2026-11-22 among them, C13 to C17: kinds/general.tsx FamilyFrame, since the query panel was folded into the
   components, D9). */

/** Words with links in them: `[words](/path)` a link to an address ergostat wrote (a reading's, like a materialization's
 *  `process map`), the rest as written. A template's own words, filled from its answer (lib/says.ts). */
export function withLinks(text: string): ReactNode {
  const out: ReactNode[] = [];
  const re = /\[([^\]]+)\]\((\/[^)\s]*)\)/g;
  let at = 0;
  for (let m = re.exec(text); m; m = re.exec(text)) {
    if (m.index > at) out.push(text.slice(at, m.index));
    out.push(<a key={m.index} href={m[2]}>{m[1]}</a>);
    at = m.index + m[0].length;
  }
  if (!out.length) return text;
  if (at < text.length) out.push(text.slice(at));
  return <>{out}</>;
}

/** The caption a page gives the panel drawn inside it (the constraint model's placement: the most important takeaway
 *  the panel conveys, ergostat/layout/takeaways.py `says`, written from its data), drawn under the figure. None: the
 *  panel's own `says:`, else no caption (never template words). By the panel's id: a panel drawn inside it takes none. */
export const PanelCaption = createContext<{ panel: string; text: string } | null>(null);
/** The values chosen elsewhere that filter the panel drawn inside it (PanelBox ChosenSaid), said in its caption line. */
export const PanelChosen = createContext<ReactNode>(null);

/** A panel's frame, whatever it draws (the owner, 2026-12-06, the textbook page: "less borders, less margins, less
 *  padding, no headers, treat the content of the panels like they should be self-evident"): its size, the figure, and
 *  under it its caption, one small grey line written from its data (the page's takeaway for it, else its `says:`),
 *  none when there is nothing to say. No title is drawn: it names the panel for assistive technology (aria-label) and
 *  for editing (shown while the dashboard is edited). What a page or a panel puts beside it (Open in Query, a diagram's
 *  Open, a section's steps) floats over its top right corner on hover or focus; a value chosen elsewhere that filters
 *  it ("state stopped ×") is said in its caption line, always. */
export function PanelFrame({ panel, tools, className, children, says }: { panel: Panel; tools?: ReactNode; className?: string; children: ReactNode;
  /** its words filled from its answer (`says:`): its caption; with the characters its answer filled, the data-ink's
   *  (lib/layout/elements: the rest of them the template's) */
  says?: string | Said | null }) {
  const cap = useContext(PanelCaption);
  const given = cap && cap.panel === panel.id ? cap.text : null;
  const chosen = useContext(PanelChosen);
  const sd = given ? { text: given, data: given.length } : typeof says === "string" ? { text: says, data: 0 } : says;   // (words given as written: the template's)
  const [ref, w] = useMeasuredWidth<HTMLElement>();      // (its width: the rendering its component chooses, panelSize.ts)
  const caption = !!sd?.text || !!chosen;
  return (
    <article ref={ref} data-width={w ?? undefined} className={`panel panel-${panel.size || "m"}${className ? ` ${className}` : ""}${panel.tall ? " panel-tall" : ""}${(panel as any).fit ? " panel-fit" : ""}`} data-panel={panel.id} aria-label={panel.title || undefined}>
      <header className="panel-head">
        {/* (its name, drawn only while its dashboard is edited: dashboard.css) */}
        {panel.title && <h3 className="panel-title" title={panel.title}>{panel.title}</h3>}
        {tools && <span className="panel-tools">{tools}</span>}
      </header>
      <div className="panel-body"><PanelWidth.Provider value={w}>{children}</PanelWidth.Provider></div>
      {caption && <p className="panel-caption" data-caption title={panel.note || undefined}>
        {sd?.text && <span className="panel-says" data-says data-ink="data" data-ink-data={sd.data}>{withLinks(sd.text)}</span>}
        {chosen}
      </p>}
    </article>
  );
}

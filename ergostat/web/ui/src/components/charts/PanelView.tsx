import type { ReactNode } from "react";
import type { Panel } from "../../lib/query";
import type { Said } from "../../lib/says";
import { PanelWidth, useMeasuredWidth } from "./panelSize";

/* A panel's frame, on any page: its head (title, note, and the tools a page puts there) and its body. What draws the
   body is its kind's (components/panels/kinds): a Design Bible component from its query's answer (the chart families
   of 2026-11-22 among them, C13 to C17: kinds/general.tsx FamilyFrame, since the query panel was folded into the
   components, D9). */

/** Words with links in them: `[words](/path)` a link to an address ergostat wrote (a reading's, like a projection's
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

/** A panel's frame, whatever it draws: its size, its head (title, note, the tools a page puts there) and its body. */
export function PanelFrame({ panel, tools, className, children, says }: { panel: Panel; tools?: ReactNode; className?: string; children: ReactNode;
  /** its words filled from its answer (`says:`): said in its note's place; with the characters its answer filled, the
   *  data-ink's (lib/layout/elements: the rest of them the template's) */
  says?: string | Said | null }) {
  const sd = typeof says === "string" ? { text: says, data: 0 } : says;      // (words given as written: the template's)
  const [ref, w] = useMeasuredWidth<HTMLElement>();      // (its width: the rendering its component chooses, panelSize.ts)
  return (
    <article ref={ref} data-width={w ?? undefined} className={`panel panel-${panel.size || "m"}${className ? ` ${className}` : ""}${panel.tall ? " panel-tall" : ""}${(panel as any).fit ? " panel-fit" : ""}`} data-panel={panel.id} aria-label={panel.title}>
      <header className="panel-head">
        <div className="panel-names">
          {panel.title && <h3 className="panel-title" title={panel.title}>{panel.title}</h3>}
          {sd?.text ? <p className="panel-note panel-says" data-says data-ink="data" data-ink-data={sd.data} title={panel.note || undefined}>{withLinks(sd.text)}</p>
            : panel.note && <p className="panel-note">{panel.note}</p>}
        </div>
        {tools}
      </header>
      <div className="panel-body"><PanelWidth.Provider value={w}>{children}</PanelWidth.Provider></div>
    </article>
  );
}

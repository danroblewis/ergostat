# Proposal: an item's content first (content questions, a claim's conveyance, purpose-weighted importance)

Status: **proposed 2026-12-15; the owner: "I just want this feature working … do whatever you want, just get it to work
and verify that I can view items and get relevant information about them and their linked items."** Reviewed by an
agent (below). Follows [items-drill-down.md](../../proposals/items-drill-down.md).

## The fault

On a research item (arxiv-research's question `dropout-llm`) the page shows the process (its life, the parts it passed
through, who wrote its fields, the bookkeeping counters `docs_open`, `leads_seen`, `lease`) and nothing of what it
says: its competing answers, the papers for and against each with their quotes, where it landed. Four causes:

1. **The candidates.** An item's questions (`modelquery/candidates.py` `RULES["item"]`) are all about its process,
   plus one unranked "What are its fields?". No candidate asks what it says or what its related items say. A perfect
   ranking cannot choose a panel that is not offered.
2. **Importance by component.** `lib/layout/facts.ts` `importanceOf` scores a panel by its kind (stat 2.2, diagram
   1.8, spans 1.5, table 1.0), "a PLACEHOLDER rule of thumb". It never knows what the panel shows.
3. **Text cut.** "Prose with no figure goes unread" multiplies a text panel by 0.4: quotes, abstracts and answers are
   text.
4. **Information as non-blank cells.** A panel of counters looks full; a short answer looks thin.

## The change

### Facts (added freely, invariant 14)

- **A field's role: content or process.** For each field of a materialization: `content` (what the item says or is
  about: what came in from outside, an AI reader's or a person's words, its relations to other items) or `process`
  (what ergostat's loop keeps to run it: counters folded from state changes, leases, health, depth). Declared where the
  model says it (a field's `role: content | process`), else **inferred** and marked so (invariant 11):
  - written only by `ergostat` or by kinds of event that count moves (`add(1 if …)`, `lease`, `*_open`, `*_seen`): process;
  - text with many distinct values, long words, a relation, or written by a collector, an `ai` block or a person: content;
  - else content (a field is the owner's unless the model shows it is bookkeeping).
- **A candidate's content share**: the share of the columns it shows that are content fields (of its own item or of a
  related one). A diagram, a lane of runs or a log of events is process (0); a table of related items' content fields
  is content (1).

### Candidates (facts: what the page could show)

For an item, generated from the model, before the process questions:

- **"What does it say?"**: its content fields, as a document (`format: fields`), long text kept whole.
- **For each declared relation, both ways** (its targets and what names it): "Its PAPERS" / "Its CELLS" …: the related
  items with their content fields (and the relation's facts), as a table, each a link. A relation to one item: that
  item's content fields inline.
- **For an association materialization** (an item named by two relations, e.g. a `cell` naming a hypothesis and a
  doc): when the page's item is named by many of them, "The evidence" as a pivot: one dimension the other end's name,
  rows the third end (e.g. hypothesis × paper title), the association's content fields (rating, quote) as the cells.

The existing process questions stay, after them.

### Rules (the part needing the owner's word; shipped ON at the owner's instruction above)

- **Importance is the page's purpose times the candidate's content share.** An item page's purpose is its content
  ("what is it, and what does it rest on"): importance × (0.4 + 1.2 × content share), so a content panel is worth up
  to 4× a process panel of the same kind. A page whose purpose is process (a goal page, a "why is it stuck" view)
  weighs the other way. The purpose is a fact of the page (its kind), never a pinned position.
- **The prose cut does not apply to content text** (an answer, a quote, an abstract is the content, not prose about
  a figure).
- **A relevance floor**: on an item page, a candidate whose importance is under a tenth of the best one's is not
  offered to the search (fewer variables: faster).

## How we know it works

On the three live research systems, as the owner would:
- arxiv-research `dropout-llm`: the first screen says the question, the leader and runner-up and margin; then the
  evidence (hypothesis × paper title with rating and quote); its papers and leads are a click away; a paper's page lists
  every question it bore on and how it was rated.
- k8s-teams: a person's page shows their leading team, the evidence per team, their pull requests and KEPs; a team's
  page its people and areas.
- code-split: a question's page shows the leading and runner-up splits, the cells by module.
Screenshots at 1280 wide, light and dark; the unit and browser suites green.

# Story 1: a new project from event feeds

Status: draft, being walked with the owner (2026-11-29). Each page in it is mocked up, agreed, then built as a
dashboard of Design Bible components (docs/DESIGN-BIBLE.md).

Tests: tests/test_story1_fixture.py, tests/test_react_story1_review.py, tests/test_page_designs.py

**Who:** someone with a few programs that emit events, who wants ergostat to build the model for them.
**Start:** `examples/aws-sim` copied into an empty folder (`ergostat.example.yaml` as `ergostat.yaml`), `ergostat run`,
nothing else.
**Done when:** the four kinds of thing are materializations, their stocks and flows are on a diagram, and the owner approved
at most a handful of decisions along the way.

| # | I do | I expect to see | The question it answers |
|---|---|---|---|
| 1 | open the URL the terminal printed | Overview, first-run state: the four feeds, each with events arriving (count, rate) | Is my data getting in? |
| 2 | stay on Overview | under each feed: events no materialization takes yet, and modelling's progress on them: grouped, drafting, judging, reviewing, written | Is ergostat doing something with it, and how far along? |
| 3 | open a feed's progress | that group's story: the drafter's runs (each one's conversation and cost), the drafts, the judge's numbers, the reviewer's findings | What exactly is happening, and is it stuck? |
| 4 | wait (minutes, not hours) | a materialization appears (`instance` in the nav); the feed's line turns done | Did it work? |
| 5 | open the materialization | its page: the schema first (key, fields, types, values), then its objects and their states | Did it understand my data? |
| 6 | if something needs me | the Inbox badge; each entry one decision with its diff and evidence | What do I have to decide? |
| 7 | open Diagrams | the drafted stocks and flows of each materialization | What does my system look like? |

Pages, in order: Overview (first run), a feed's progress, a materialization's page, the Inbox (only when needed), Diagrams.

## What this asks of a model

For modelling agents (`ergostat help stories 1`). The model starts with its feeds and modelling only, and modelling
drafts the rest from the record; for that it must have:

- **Each feed a collector**: a daemon, and a program block naming it (`daemon:`), each with a description in the
  world's words, so the Overview can say which feed's events are getting in (`examples/aws-sim/ergostat.example.yaml`).
- **`uses: modelling` with its AI on** (`ai: true`, within `ai-daily`): the events no materialization takes are grouped and
  the drafter drafts the materialization that takes them, the judge holds it against the record, and `accept:` decides how
  many of those decisions reach the owner ("at most a handful").
- **Materializations drafted as the process map needs them**: their states declared in order and each move handled, event
  types `materialization.verb-past` (docs/MODELLING-WELL.md section 3, *Declare the states*, *Event types*), so each
  materialization's state stocks are chained by flows on the Dynamics diagram (section 1).
- Nothing declared by hand that the record would draft: a materialization written into the model before its events arrive
  is not this story.

## Mockups

(added as each is agreed)

## Review notes (owner, 2026-11-29)

Five design directions were mocked up (a design canvas, "Story 1: five directions"). Direction 1, system dynamics
first, was reviewed first. Kept: its Overview (modelling's events-explained loop as stocks and flows, an inflow per
collector), the drafter's page ("almost perfect"), the materialization's schema, the Inbox decision with its rendered diff
("something that has been missing"), and Diagrams (the drafted chain, dashed frames for materializations not yet drafted).

What the review found, and the rules taken from it:
- **Nouns first.** A materialization item is a noun; each page is about one item or one model part, titled by it. A page
  titled by a block must not be about its events and drafts.
- **Never an undefined word.** "Group" (an `ergostat.unexplained` item) was never defined; items are named by their
  materialization and key.
- **Say the field.** A filter or subscript names its field (`source: ec2-feed`), never a bare value.
- **A block shows its rung** (invariant 4) as a small grey word before its name: program block, AI block.
- **Breadcrumbs are system path / kind / name**, the same everywhere.
- **A Claude Code session is its own page** with a transcript renderer (markdown, tool calls folded with their JSON,
  long results cut, thinking folded); an agent's page lists sessions, it does not show one.
- **A materialization's page shows its fold rules** (its kinds of event: when, matched, the fields they write).

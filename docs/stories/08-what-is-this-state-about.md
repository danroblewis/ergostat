# Story 8: what is this state about

Status: **mockup** (2026-12-02), waiting for the owner's approval. Its questions for the owner are at the end.

Tests: none yet

**Who:** the owner, at work, with ergostat reading their team chat: messages fold into threads, threads (and the
incident tool's webhooks) into incidents, and all of it into each team's state (quiet, busy, in an incident, ...).
**When:** they open an item whose state matters, a team in `incident`, from a list, a goal, the Inbox or a link, and
want to know at once what that state is about.
**In their words (2026-12-02):** "I am looking at a projected item for a team and it says its current status is
'incident', and the actual data I want is like 2 or 3 related items away. So I'm in this weird situation, I'm looking
at an Incident, something I need to care about very much, and the page doesn't tell me what the incident is about.
There is some information that needs to be given to me quickly. How are we supposed to solve this in ergostat?" They
had tried the item page in every design (current, v1 to v5).

**Done when:** an item in a state that matters opens with one panel, under its head and before anything else, that
says in words what put it in that state and what that is about: the event that moved it there, and the items that
event came from or names, followed up to three hops, each said by its own words (a thread's first message, an
incident's title) with when and who, every one a link; no click needed to read it. An item in an unremarkable state
shows little or nothing there. Every design's item page draws it (it is `current`'s item page's first panel).

| # | I do | I expect to see | The question it answers |
|---|---|---|---|
| 1 | open the team | "Incident since 14:02", then what moved it: the thread, in its own words, who started it and where | Why is it in this state? |
| 2 | read the next lines | the incident that thread is about: its title, severity, when opened, its owner; the thread's latest message | What is the incident, and is it still live? |
| 3 | click a line | that thread's or incident's own page | Where do I go to act on it? |
| 4 | open a team that is quiet | nothing above its life, or one quiet line | Is anything the matter? (no) |

## Why the item page cannot say it today

Story 7 gave an item four graphs, and each piece of this is there, but no step puts them together:

- `items | lineage` says, for its `state`, the event that last set it, its writer, rung, run and when. One row: the
  event's type, not what it is about.
- `items | causes` follows the `causedby` of its newest 200 events up through runs and events about no item, four
  steps: every cause of every event, not the cause of this state, and never the items an event names in its data
  (a message event carrying `thread: T-881` names the thread without causing anything on it).
- `items | relations`, `with`, `follow`, `neighbours`: one hop each, through declared relations only.
- `name:` and `its fields` (story 6) say an item in words, but the rows of `causes` and `relations` carry only the
  name, never what the item is about when its name is an id (`incident/INC-42`).

So the owner reads `lineage`, opens the event, opens the thread, opens the incident: three clicks for one sentence.

## What this asks of a model

For modelling agents (`ergostat help stories 8`). What the panel reads, so a structural change keeps it possible:

- **The reason carried with the state.** A kind of event that sets a state that matters also sets a field naming
  what it is about, from the same event: `state: set('incident')` beside `incident: data.thread`, the field a
  relation (`relations: {incident: thread}`). The cause is then one hop, read from the item's own fold, and it
  survives events that fall out of the record's window. Without it the panel follows the event's data and
  `causedby` (below), slower and bounded.
- **Each materialization says its items in words**: `name:` over a field that reads as a title or summary (a thread's
  `first_message`, folded `first`; an incident's `title`), never an id; with none, it is inferred (G2 below).
- **Ids held as the other materialization's key** (`thread: T-881`, not a URL or a channel-qualified string), so a value
  in an event's data is found as an item (story 6: a field naming another object holds that object's id).
- **Who, as a field**: a thread's `started_by`, an incident's `owner`, folded from the events (a person's id or
  name); else the panel says the writer and its rung (invariant 4).
- **Its block's runs name their cause**: a block that reads threads and records `team.state` names the message that
  moved it (`causedby`, docs/MODELLING-WELL.md section 3, *What caused what*).

The model the mockup assumes (generic, as the owner's): `message` (chat collector, key `id`, `thread`, `channel`,
`user`, `text`), `thread` (key `thread`, `first_message` folded first, `started_by`, `channel`, `last_message`,
`last_at`, relation `incident`), `incident` (incident tool's webhooks: `title`, `severity`, `opened`, `owner`), and
`team` (key `team`, state quiet, busy, incident; moved by `classify-team`, a narrow AI block reading threads). Seen
on a copy of examples/aws-sim with those four added, as story 7 added `ticket`.

## The mockup (1280 wide): a team in an incident

`/item/team/payments` (the team's page). The panel is box 0, between the head and *Its life*; the rest is story 7's
page, unchanged.

```
ergostat  System chat v   Overview  Diagrams  Query  Inbox  Goals  Agents                        [last 6h v]  Auto
──────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 chat / team / payments                                                                                Up to team
 team  payments                                                                                               (1a)
 state incident, entered 14:02 (48m ago) · first 3 Nov · latest team.state, 14:02 · runs 212
 channel #payments-oncall · members 9                                                                         (1b)

 INCIDENT SINCE 14:02                                                                                          (0)
 14:02  moved to incident by classify-team (narrow AI), from a message in thread T-881                         (0a)
 14:01  thread  "checkout API returning 500s for about a third of requests"  started by r.okafor in #payments-oncall
 14:05  incident  INC-42 "Checkout API elevated 5xx"  sev2 · opened 14:05 · owner j.mendes · open
 14:47  thread's latest message  "rollback of 4.18.2 done, error rate falling"  by j.mendes  (3 min ago)
        2 more: incident INC-42's other thread T-884 "status page update?" · deploy 4.18.2, 13:55                (0b)

 ITS LIFE  (story 7, unchanged)                                                                                 (2)
 WHO SHAPES IT · WHO DEPENDS ON IT · ITS NEIGHBOURS · ITS TIMELINE · ITS WORK LOG · ▸ More about it   (3-7)
```

The same team, quiet (`/item/team/search`):

```
 chat / team / search                                                                                  Up to team
 team  search
 state quiet, entered 09:40 (5h ago) · first 3 Nov · latest team.state, 09:40 · runs 198
 channel #search-team · members 6

 ITS LIFE  (story 7, unchanged)
```

Box 0 is `quiet`: in a state that does not matter it has nothing to say and is not drawn (question 1 offers one
quiet line instead: "quiet since 09:40, set by classify-team: no thread in 40 minutes").

| Box | Component | Query | Options | Exists? |
|---|---|---|---|---|
| 0 title | panel `says:` | `["{state} since {when\|clock}"]` from 0a's first row (hop 0) | title replaced by its words | yes (`says`) |
| 0a the cause, a line a hop | C1 Table, `quiet`, `size: full` | `all \| item $item \| items \| where matters \| cause of state within 3 \| show when, how, materialization, said, about, who, item \| first 4 \| as table` | columns `when` (`clock`), one `text` column `{how} {materialization} "{said}" {about} {who}` (`flex`), `item` (`link to item`, drawn as the line's link); no heads | **G1** `cause of`, **G2** `said`, **G3** `matters`; heads titled "": **check** |
| 0b more | C1 Table, `quiet`, the same answer's rows past 4 | the same query, `first 10`, rows 5 on | one line: "{#rows} more: ..." as `says:`, folded | G1 |
| 1a, 1b, 2 to 7 | as story 7 | as story 7 | as story 7 | yes |

No box needs SQL, PromQL or the events language. No new component or shape: a line a hop is a table of rows (S2)
drawn by C1 with one sentence column (a column's `text` template). If heads
cannot be left off a C1 table, the fallback is C8 Document, `format: fields`, `layout: row`, `repeat: row` (story 5's
*Part of a stuck goal*). A new component is not proposed.

## The gaps

Each is a model query step or column, documented in docs/QUERYING.md and the model-query proposal, tested, and read
from the item's fold, the item index and the record's indexes (by key, by event id, by `causedby`), never a scan.

**G1, `cause of FIELD within N`** (after one item; FIELD `state` unless said; N 1 to 3, 2 unless said). A row a
thing reached, walking back from the event that last set FIELD (lineage's `event` for it):

- hop 0: that event: `when`, `how` ("moved to incident by"), `who` (its writer and rung; its run's block);
- hop 1: the items that event reaches, in this order: a relation field it set with the state (the reason carried,
  above: read from the fold, no lookup); a value in its data, at a path its kind's handler reads, that is another
  materialization's key (`data.thread` is `thread/T-881`: one item-index lookup a value); its `causedby` chain (as
  `causes`: through a run's start and events about no item, not counted as hops, said in `how`: "by classify-team
  (narrow AI), from a message in");
- hops 2 and 3: from each item reached, its relations both ways (`relations`) and, when it is not finished, its
  newest event (`how`: "its latest message"), never its whole history;
- columns: `hop`, `when` (the event's time, else the item's first), `how` (the words of the link: a relation's
  name, "names", "caused", "latest"), `item`, `materialization`, `state`, `said` (G2), `about` (its representative fields,
  story 6's `its fields`, a line: "sev2 · opened 14:05 · owner j.mendes"), `who` (its `by` field when its materialization
  says one, else its writer and rung), `way` (carried, named, caused, related);
- sorted by hop, then carried before named before caused, then newest; at most 10 items a hop, 50 lookups in all,
  said in the answer's notes when cut. The same item reached twice is one row, at its first hop.

`cause of` answers `causes` narrowed to one field's setting, with `names` (values its handler reads that are keys)
added; `causes` and `caused` are unchanged. An alternative spelling the owner may prefer: `why state within 3`.

**G2, `said`: an item in its own words**, a column of every row naming an item (`items`, `relations`, `causes`,
`caused`, `neighbours`, `made`'s `title`, `cause of`). Its `name:` when that reads as words (not its key); else
inferred: the field of its materialization whose values are text (letters and spaces, 12 to 300 characters typical),
distinct in at least 90% of its items, set by its first event and rarely changed after (lineage's `changes` 0 in
most), in its index's per-field statistics (as story 6's G1 reads them); else its key. Said as inferred in the
answer's notes and on its column (invariant 11), with "declare `name:` to choose". A thread's is its
`first_message`; an incident's its `title`; a team's (its key is its words) its name.

**G3, `matters`: a state worth explaining**, a column of `items` (true or false), for `where matters` and the
panel's `quiet`. True when its state is in its materialization's declared `matters:` (question 2), or a `lost:` state, or
an alarm on it is raised; inferred when nothing is declared: a state its items spend under 10% of their time in
(`states`' stays), not its first state, entered in the window. A team in `incident` matters (rare); `quiet` does not
(most of its time).

## The model side: carry the reason with the state

The panel walks to the cause; a model can put it next to the state, so the walk is one hop from the item's own fold
and holds after the message event leaves the window:

```yaml
materializations:
  team:
    key: [team]
    fields:
      state: {values: [quiet, busy, incident]}
      incident: {type: text, description: "the thread that put it in incident"}
    relations:
      incident: thread                       # its values are threads' keys: a link on its page, a hop for `cause of`
    events:
      into-incident:
        when: type == 'team.state' and data.state == 'incident'
        team: data.team
        state: data.state
        incident: data.thread                  # set with the state, from the same event
      other:
        when: type == 'team.state' and data.state != 'incident'
        team: data.team
        state: data.state
        incident: unset()                      # cleared as it leaves
```

**How modelling2 could propose it** (a drafted change, through the judge and the Inbox as its others are): for each
kind of event that moves a materialization's state into a value, look at the paths of that kind's data whose values are
contained in another materialization's key values (the containment test it already runs for relations, SPEC section 12e2),
and that are present on most events moving into that state and rarely on others. Each is drafted as a field set with
the state (named for the other materialization: `thread`), and its relation, stamped `# inferred`. The draft says why in
the Inbox: "92% of the events that move a team into incident carry a thread's key; carry it with the state so the
team's page can say what the incident is about."

**How a materialization says its words**: `name:` already is the declaration (an expression over its fields, display
only). modelling2 drafts one where it has none, from G2's test: `name: first_message` on `thread` (with
`first_message: {fold: first}`), `name: title` on `incident`. Until it is written, G2 infers it at query time.

## What is reused

- Story 7's `lineage` (the event that set the field), `causes` (the walk of `causedby`, its bounds), `relations` and
  `neighbours`; story 6's representative fields (`its fields`, inferred) for `about`, and its inferred `show:` test
  for G2; the item page's head and every box below it.
- `says:`, a column's `text` template, `quiet`, C1's `link`.
- modelling2's containment test (relations), and `name:` as written.

## Questions for the owner

1. **An unremarkable state: nothing, or one line?** For the quiet team, either box 0 is not drawn at all (the head's
   "state quiet, entered 09:40" says enough), or one quiet line: "quiet since 09:40, set by classify-team: no thread
   in 40 minutes". Recommended: nothing; the line only for a state that matters.
2. **What makes a state matter?** Inferred only (a state its items spend under 10% of their time in, a `lost:` one,
   or an alarm raised), or also declared on the materialization: `matters: [incident]`? The inference would also flag a
   ticket in a rare but dull state (`on-hold`), and would miss a common state that matters (a team busy every
   afternoon). Recommended: both, the declaration winning, as `show:` and its inference do.
3. **The words of an item: `name:` or a new key?** `name:` is what the page calls an item (its heading). A thread
   named by its first message has a long heading. Is that what you want, or a separate `said:` (`said: title`,
   `said: first_message`) for the sentence, keeping `name:` short (`T-881`)? Recommended: `name:`, no new key; the
   page cuts a long name at the line's end.
4. **How deep, and how wide?** Three hops and four lines by default (the rest behind "2 more")? An incident with five
   threads would show one and say "4 more". Or should the incident's newest activity always be its own line, as the
   thread's latest message is in the mockup?
5. **Carry the reason: modelling2 drafts it, or the panel's walk is enough?** The field is quicker to read and
   survives the record's window, but it is one more field on every materialization with a state that matters. Should
   modelling2 draft it (waiting in the Inbox, or written under `accept: all`), or only say it as a suggestion on the
   materialization's page?
6. **The step's name:** `cause of state within 3`, or `why state within 3`? (`why` already is a column of `items`:
   why an item is not done.)

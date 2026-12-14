# Proposal: dialogs (one panel opened beside the page, with no path of its own)

> **Status: ACCEPTED (owner, 2026-12-04), revision 2, with every open question as recommended** (section 12); now part
> of the Design Bible (B3's panel form in its 5.5, *Not a component: the dialog frame* in its section 3, the chat
> layout under C18; the rule set in DESIGNING-PAGES.md section 5). **The first build (section 10a) is built**: the
> side sheet (`components/Dialog.tsx`, the address's `dialog=`), the one Escape order (`lib/escape.ts`), C18's chat
> layout with `send:`, *Open its chat* over the Blocks and Dynamics diagrams, a runs table's `did` cell; tests:
> tests/test_react_dialogs.py, tests/test_react_block_chat.py, tests/test_dialogs_check.py. Where the build differs
> from the text, the text below says so in a *Built:* line. Revision 1 (4cd958b3a) was reviewed "approve with
> changes" (section 11, 734a20c5c, kept as written); revision 2 made each of the review's eight changes (the table
> under this note says where). By the Bible's 4.4 it adds **no data shape, no component to section 3's list and no
> new behaviour**: it gives B3 (*open beside*) a second form that draws a panel instead of the side panel's code, one
> frame for it (`components/Dialog.tsx`, a new `.tsx` under `components/`, hence this proposal: 4.2's rule 2), and
> one option on C18 (the chat).

| The review's change | Where it is made |
|---|---|
| 1. B3 with a panel (`{beside: ID}`, a column's `beside:`); "dialog" the word; no B12 | sections 2, 5, 9 |
| 2. One panel for every use; the chat's queue a second query of the chat panel, drawn at its bottom | sections 2, 6 |
| 3. The rule set and its examples table first | section 3 |
| 4. Push once, replace on a second open, × and Escape replace unless this page pushed; `dialog=` checked; nothing broken when it does not resolve | section 4 |
| 5. A landmark in DOM order; focus to the title (the box only for *Open its chat*, wide); back to the opener; one Escape order; Escape in a non-empty box blurs first; widths 420/560/50%, 560 px kept for the page; no textarea focus on a phone | section 7 |
| 6. The chat layout (oldest first, a fixed-height scroller, the box pinned under it, auto-follow at the bottom, "N new turns ↓", the harness's prompt folded); the agent page's `chat` to `order: oldest` with `height:` | sections 6, 8.1; transcript-send.md section 3a |
| 7. Inline `dialogs:`, the panel-id list, `place: centre`, the `← integrator` link and the rule's own use cut; "why does it think this" as B2 on the item page and by reference elsewhere | sections 8.3, 10 |
| 8. Both placements of the chat shown for the owner's choice; the risk tests in the cost | sections 8.1, 9 |

The owner, 2026-12-04: *"It makes sense here, because it's specifically a 'chat' or 'process stdout/stderr' or 'rules
output', and that makes sense as an ephemeral dialog that isn't a URL path. It would make sense for a dialog box to be
defined as 'a single panel' with a model query to it. It might make sense for a dialog box to have two or more panels,
I'm not sure. But this is the idea here. We haven't decided this or discussed this."* Since: *"I would rather see a
chat interface as a fixed-height box and a send message thing at the bottom. It will be better in a dialog."* And:
*"Figure out what situations we would use dialog boxes vs redirects."*

The trigger: a resident's block on the Blocks view opens the side panel, whose first link is *Open its chat* (story
13, built with story 14's line). It navigates to the agent page at `#chat`, and the diagram the owner was reading is
gone. The owner would rather the chat open over the diagram.

## 1. Today (seen live, 2026-12-04)

A copy of examples/aws-sim (AI off, the router's free stand-in) and the resident test project with its scripted fake
(tests/resident_fake_claude.py), each in its own `ERGOSTAT_HOME`, one VictoriaMetrics of their own on a spare port,
screenshotted at 1280x900 (the reviewer saw the resident example again, at 1280 and 390 wide). What is dialog-like now:

| What | Where | How it behaves |
|---|---|---|
| **The side panel** (`aside.detail`, components/Detail.tsx; its content components/diagram/PartDetail.tsx) | a diagram's part, a goal, a row with `on: {click: beside}` (B3) | a column of its own at the right (`--detail-w`, 420 px), on the tinted surface, a hairline left; it takes the page's width, never covers it; one at a time; closed by ×, Escape or going to another page; no address. Its content is code, not panels. For a block (story 14): *Open its chat · Now · Its turns · Its page* and one grey line of its now |
| **The panel editor** (components/panels/editor/PanelEditor.tsx `EditorFrame`) | Edit, then a panel's Edit | the one real dialog: a portal on the body, `role="dialog" aria-modal="true"`, the page dimmed under it (`--scrim`), 1000 px from the viewport's top, a hairline and the menus' radius, no shadow; Escape cancels. It neither moves focus into itself, keeps it there, nor gives it back. Its preview draws C18's live send box, so a word typed there is sent |
| **Menus** (components/Menu.tsx) | the header's selects, `···` | under their button, a hairline, no shadow; Escape or a click outside closes |
| **Escape** | Detail.tsx, Menu.tsx, the editor's frame | three document-level listeners, all firing on one key |
| **`window.confirm`** | EditableDashboard.tsx, once: *Revert to the design's* | the browser's own box |
| **The Query page's canvas** | `/query` | kept in the address as `canvas=`, written with `replace`: the precedent for `dialog=` |
| **A run's trace** (story 14, built) | an `ergostat.run` item's page | a page: head, *Woken by*, *Saw*, *Did*, *Its conditions*, *Its output*, *Produced*, *Its loop*, *Its work log* |
| **The resident's conversation** | the agent page's `chat` panel: C18 with `send:`, `order: newest`, the box above (3905a107e) | a panel of a page, `fit: true`: three fake turns made it about 1,500 px tall, so the box and the newest turn are never on one screen; inside a turn the harness's prompt (2,000 characters of fields) reads down while the turns read up |

So the side panel answers "what is this part", the panel editor is a modal tool, and everything with a query lives on
a page. Nothing shows a panel beside a page without leaving it.

## 2. What a dialog is

**A dialog is one panel of a page, shown in the right-hand column of the page you are on, without leaving it.** It is
exactly that page's panel (Bible 4.3: a name, a query or a list of them, a kind, `draw:`, `says:`, `live:`), bound as
that page binds it, in a frame with a title, *Open as a page* and ×. It has no path of its own: the page under it keeps
its address, its window and its words.

- **Always by reference.** A dialog names a panel a page already has, by its `id`: *Open its chat* is the agent page's
  `chat`, a run's `did` cell the run page's `did`. Nothing is configured twice, and *Open as a page* is the link that
  already goes there (`/t/agents/integrator#chat`). Panels written only for a dialog (revision 1's inline `dialogs:`)
  are cut (section 10).
- **It is B3, *open beside*, with a panel.** The side panel and the dialog take the same place on screen and behave
  alike (one at a time at the right edge, the page narrowed, never covered); B3 today draws a part's side panel (code),
  and its second form draws a panel there. The owner's word **dialog** is the thing on screen and in the address
  (`dialog=`); there is no new behaviour (no B12).
- In the model algebra's terms ([model-algebra.md](../../proposals/model-algebra.md), 9.8, 12.8): a page is a slice and
  a curated fork of renderings; **a dialog is one member of another page's fork, drawn beside this page.** A panel draws
  one rendering (D6), so a dialog does.

### One panel, or several?

| | One panel | Two to four panels of one slice |
|---|---|---|
| The chat | C18 with `send:`, its two queries (`transcript`, `queue`): what waits drawn grey at the conversation's bottom (section 6); its `says:` line "busy 4m on a batch of 3 · 2 waiting" | the transcript and story 13's queue table side by side: 900 px or more, the diagram gone |
| A program run's output, a rule's evaluation | the run page's `did`, which already draws by rung (output, conditions, prediction, state before and after) | the trace's five parts: that is the run's page, which exists |
| A field's lineage | that item page's `lineage` (a row per field, who set it), its row chosen | the lineage and the run's *Did*: the second is a link |
| What it costs | the frame holds one PanelBox | a layout inside the frame, a second dashboard grid: a page without an address, which CLAUDE.md *The page* rules out |

**One panel, for every use.** The one real second panel (story 13's *Waiting for its next turn*: the owner must see
their message land) goes inside the chat panel as its second query, where a chat shows it anyway. A thing that needs
more than one panel has a page, one click away.

## 3. Dialog, page or side panel: the rules

The owner asked when a dialog and when a redirect. One test, applied in this order:

1. **A page** (navigate; B1) when you are **going to a thing**: you click its name or its row; it is an object (an id,
   a history); you might come back to it or share it; or it needs more than one panel. **Lists of objects always
   navigate.**
2. **The side panel** (B3, as today) when you ask **what is this part of the diagram**: its kind, definition, loops,
   links. Code, one per click on a shape. It is where dialogs on a diagram are opened from.
3. **A dialog** (B3 with a panel) only when **all three** hold:
   - (a) **one panel** of some page answers it;
   - (b) the place you are reading **holds state you would lose** and still matters while you look (a diagram's pan,
     zoom and live values; the Query page's result; a long table scrolled to a row);
   - (c) it is **about one value or one part** on that place (a cell, a node, a field), not the place's main subject.

   Fail any one: navigate. And never a dialog of a panel **on the page it is opened from**: that is a missing variable
   (B2), not a dialog (`check` refuses it).
4. **Never a dialog:** a decision (the Inbox: the owner answers decisions on the page and never approves by hand), a
   confirmation (none new), editing configuration (the panel editor is a modal tool, a separate thing), a list of
   objects, anything you would bookmark.
5. **Always a way out:** Cmd, Ctrl or Shift click navigates instead; every dialog's head has *Open as a page*.

| Where | Click | Opens | Rule |
|---|---|---|---|
| Blocks, Dynamics, Process | a node, a valve, a stock | the side panel | 2: what is this part |
| a resident's side panel | *Open its chat* | **dialog**: the agent page's `chat` | 3: one panel; the diagram is the state; about this node |
| the side panel | *Its page*, *Now*, *Its runs* | page | 1: going to the agent; *Now* is its page's first screen |
| the agent page | its own `chat` panel | in place (a panel) | 3: never a dialog of the page's own panel |
| a block's runs table | the row, its time | page (the run's trace) | 1: an object; its trace is several panels |
| a block's runs table | the `did` cell | **dialog**: the run page's `did` | 3: one panel about one value; the list keeps its scroll |
| a run's or an episode's trace | *Woken by*'s commander, *Produced*'s items | page | 1: following a chain of objects; Back walks it |
| a run's *Its output* | *Show all 212 lines* | in place (B6 fold) | more of the same panel |
| an item's page | a field's value | B2: sets a variable the page's `lineage` table (*Each field, and who set it*) filters by | 3: the panel is on this page already |
| a table of items elsewhere (a materialization's, the Query page's) | a field's value | **dialog** (later): that item page's `lineage`, its row chosen | 3: one panel, about one value; the table is the state |
| the Inbox | an entry's verbs | in place (C12 answers) | 4: a decision is never a dialog |
| the Inbox | an entry's evidence (*its loop*) | **dialog** (later): the goal page's `loop` | 3: one panel, looked at beside the question |
| the Query page | an id in the result | page | 1: the query is in the address (`q=`); Back restores it |
| a table of sessions (any page) | a row | page (the session) | 1: the owner, 2026-11-29: never a transcript beside the list |

The browser tests name the rule each use follows.

## 4. The address

The owner's words are "isn't a URL path"; the trade-off is Back, refresh and sharing.

| | No trace in the address | A query string, `dialog=` (recommended) | A path of its own |
|---|---|---|---|
| Refresh | closes it | reopens it | reopens it |
| A copied link | the page without it | the page with it open | something that is not a page |
| Back | leaves the page | closes the dialog, then leaves the page | the page under it is lost |

**A query string, never a path**, as the Query page keeps its canvas (`canvas=`) and a table its sort (`sort=`):
`/t/diagrams?view=blocks&dialog=/t/agents/integrator%23chat`. The rules:

- **The first open pushes one history entry**, marked in its history state (`{dialogPushed: true}`); **a second open
  while one is open replaces it**. Back always closes the dialog in one step, then leaves the page, as phones expect.
- **× and Escape** go back when this page pushed the entry, and otherwise (a shared or refreshed link, where the dialog
  is the tab's first entry) remove `dialog=` with `replace`. Closing never leaves the page.
- **Its value is checked**: an in-app path the router resolves to a known page whose design has that panel `id`.
  Anything else (another origin, an unknown page or id, a design without it after the Design select changed) opens
  nothing and says one grey line in the page's notice place ("that conversation is not on this design's agent page"),
  never an error state. Tested.
- **No other word** goes into the address: the target page's words are in its path.

## 5. How it is configured

**In code**: the side panel's *Open its chat* (PartDetail.tsx `BlockLine`) opens its target `#chat` beside instead of
going there; the Dynamics view's valve panel says the same. Ordinary reviewed code.

**In YAML** (designs' JSON, an owner's `dashboards:`, a project's `pages:`), B3's second form:

```yaml
# a table's row: the panel `did` of the row's page, beside this page (the row's page's words: $item = the run)
on: {click: {beside: did}}

# a column: its cell opens beside (a link drawn in the accent, saying what it opens on hover); the row still navigates
draw:
  columns:
    - {name: did, format: link, to: item, beside: did}
```

`{beside: ID}` names a panel by its `id` on the page the row or link goes to (lib/hrefs.ts builds that page, as B1
does, and gives its words without navigating). `check` refuses an id that page's design does not have, and an id of a
panel on the page it is opened from (`bad-dashboard`, naming the page and its panel ids). The frame's size is the
target panel's (`s` 420 px; `m` 560 px; `l` and `full` half the width at most); nothing else is configured.

## 6. The chat (the owner's layout): an option on C18, turned on by `send:`

Same shape (S10, *transcript* profile), same rendering; a different scroll and box placement. That is an option (4.2),
not a component. In Transcript.tsx and [transcript-send.md](transcript-send.md) (its section 3a), and wherever the
panel is drawn (the agent page or the dialog):

- **With `send:`, the transcript is a chat:** oldest at the top, newest at the bottom. `check` refuses `order: newest`
  with `send:`; the agent page's `chat` panel goes back to `order: oldest` (undoing 3905a107e's newest-first, box-above).
- **A fixed-height scroll box**, the conversation scrolling inside it, the box **pinned under it**, outside the
  scroller: on a page `height: 560` by default (a `height:` draw option; the panel's `fit` ignored for a chat); in the
  dialog the sheet's height less its head and the box.
- **Opened at the newest**, scrolled to the bottom on its first draw. It **follows new turns only while the reader is
  within 48 px of the bottom**; scrolled up, one line pinned at the scroller's bottom, **"2 new turns ↓"**, jumps to
  the latest. The *Follow* toggle goes. Following measures the scroll box, not the window (today's `atEnd` reads
  `window.innerHeight` and would never follow in a sheet).
- **What waits is at the bottom, in grey.** The chat panel has two queries, each with an id: `transcript` (as today)
  and `queue` (`all | where kind = block and name = $agent and resident | queue | as table`, story 13's G4). After the
  last turn, each message from the owner still waiting is drawn grey, its words and "waiting for its next turn · 1
  ahead of it"; a sent message lands there at once, and becomes its turn when the turn starts. Waiting is grey, never
  amber (it is not a warning). A C18 option reading a second query by id, as C1's sparkline column and `says:`'s `from`
  do.
- **The harness's turn prompt folds to one line**: "woken by 2 events · your message", the owner's own words quoted
  under *you*, the batch a click away. The owner's messages and the agent's answers are the conversation; the batch is
  context.
- **The live region** says "N new turns below" politely, never the turns themselves.
- **Escape in a non-empty box blurs it** (the draft kept); a second Escape closes the dialog.
- **In the panel editor's preview the box is inert**: "sends when on the page". Built before the chat appears in more
  places.
- Without `send:`, C18 is unchanged.

## 7. Look and behaviour (invariant 13)

**The side sheet (recommended; built).** At the right edge, under the header, the full height of the page's area, on
the tinted surface with a hairline at its left: the side panel's look, wider. It **takes the width and never covers
the page**: the canvas narrows, keeps its zoom (no re-fit), stays live, pannable and zoomable, and pans the opener into
view (the browser test asserts the opener's box is inside the canvas). No shadow, no scrim, no radius, no coloured
stripe; *busy* and *ready* are words, never dots; the accent only for *Open as a page*, links and focus. Tokens only,
light and dark.

- **Its head**: the kind small and grey (*Conversation*, *What a run did*), the panel's name at 17/600, its `says:`
  line grey under it; at the right *Open as a page* and ×. Then the panel, scrolling inside the sheet.
- **Widths**: the panel's size, `s` 420 (the side panel's), `m` 560 (the chat's), `l` half the width at most; the page
  always keeps 560 px. A narrower window, and a phone (under 760 px), gets the whole width under the header; Back
  closes it.
- **One thing at the right edge.** The dialog replaces the side panel; a click on another part opens that part's side
  panel in its place (Back reopens the dialog). No dialog on a dialog: a `beside:` inside one replaces it, a page link
  closes it and goes. × returns to the page; a click on the part reopens its side panel (no back link: it could not
  survive a refresh).
- **A landmark, not a modal.** `<aside role="complementary" aria-labelledby=TITLE>`, like `aside.detail`, in DOM order
  right after the page's main region (no portal), so Tab reaches it from the page and back; no focus trap.
- **Focus**: on open, to the sheet's title (`tabindex="-1"`); to the box only when the opener was *Open its chat* on a
  wide screen (on a phone the keyboard would cover the conversation). On close, back to the opener, or to the diagram's
  canvas when the opener is gone (a refreshed link).
- **One Escape order for the app**, innermost first, each handler stopping the rest: an open menu or completion
  popup, then a modal (the panel editor), then a non-empty send box (blurs), then the dialog, then the side panel.
  Replaces the three document-level listeners; tested.
- **Over it**: the header's menus and the window select; the panel editor over everything. The narrowed diagram's
  hover detail draws inside the canvas, never under the sheet.
- **Live**: the panel's own `live:` and the window of the page under it (the same moment as the diagram); it stops
  asking when closed (unmounted) and shares the window's tick.

**The centred box (shown for the owner's choice, section 8.1; not built).** A box over the middle of the diagram,
640 px wide, the chat's height, a hairline and the menus' 6 px radius, no shadow and no scrim, the diagram visible and
live around it but covered where the box is. It would be a different behaviour from B3 (it covers), so it would be
named B12 and need its own focus rule (non-modal over content, or a modal that traps focus).

## 8. Mockups (text, 1280 wide)

### 8.1 The resident's chat over the Blocks diagram: the two placements

Blocks, its integrator clicked, then *Open its chat*. The address in both:
`/t/diagrams?view=blocks&dialog=/t/agents/integrator%23chat`.

**A. The side sheet (recommended).** 560 px; the diagram keeps 720 px, narrowed, nothing under the sheet, the
integrator panned into view.

```
ergostat  System t v   Overview  Diagrams  Query  Inbox  Goals  Agents                    [Since start v]  Auto
────────────────────────────────────────────────────────────────────┬────────────────────────────────────────────────
 Dynamics · Blocks · Process        Everything v   ···              │ Conversation         Open as a page   ×   (A)
                                                                    │ Its conversation
   r ─►(Σ)─ e ─►[ C integrator ]─ u ─►[ P 1/s ]──┬── y ►            │ busy 4m on a batch of 3 · 2 waiting       (B)
         −▲      AI agent, resident               │                 │ ┌──────────────────────────────────────────┐
          └──────────[ H ready-changes ]◄─────────┘                 │ │ events  woken by 1 event (change/1) ›  1 │ (C)
                                                                    │ │ integrator  Waiting on the owner's hold. │
   [ the rest of the diagram, live, pannable, zoom kept ]           │ │ events  woken by 1 event (change/2) ›  2 │
                                                                    │ │ integrator  Both held.                   │
                                                                    │ │ you     hold merges until the flaky …  3 │
                                                                    │ │ integrator  Holding merges to main.      │
                                                                    │ │ you     merge change/2 when it is green  │ (D)
                                                                    │ │         waiting for its next turn ·      │
                                                                    │ │         1 ahead of it          (grey)    │
                                                                    │ │                       2 new turns ↓      │ (E)
                                                                    │ └──────────────────────────────────────────┘
                                         −  Fit  +  Values          │ ┌──────────────────────────────────────────┐
                                                                    │ │ Say something to integrator              │ (F)
                                                                    │ └──────────────────────────────────────────┘
                                                                    │ ⌘↵ sends                             Send
────────────────────────────────────────────────────────────────────┴────────────────────────────────────────────────
```

**B. A centred box (for comparison; not recommended).** 640 px, over the diagram's middle, no scrim; the diagram
around it live, but the loop under it hidden until the box is moved or closed.

```
ergostat  System t v   Overview  Diagrams  Query  Inbox  Goals  Agents                    [Since start v]  Auto
─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 Dynamics · Blocks · Process        Everything v   ···
                  ┌─────────────────────────────────────────────────────────────┐
   r ─►(Σ)─ e ─►[ │ Conversation                         Open as a page   ×     │ ──┬── y ►
         −▲       │ Its conversation                                            │   │
          └───────│ busy 4m on a batch of 3 · 2 waiting                         │───┘
                  │ ┌─────────────────────────────────────────────────────────┐ │
   [ the diagram, │ │ … the same conversation, oldest first, the waiting       │ │  partly hidden ]
     live around  │ │   message grey at the bottom, "2 new turns ↓" …          │ │
     the box ]    │ └─────────────────────────────────────────────────────────┘ │
                  │ ┌─────────────────────────────────────────────────────────┐ │
                  │ │ Say something to integrator                             │ │
                  │ └─────────────────────────────────────────────────────────┘ │
                  │ ⌘↵ sends                                              Send  │
                  └─────────────────────────────────────────────────────────────┘
                                         −  Fit  +  Values
─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
```

**Why the sheet:** it hides nothing of the diagram (invariant 9: the diagram is primary), so the loop the resident
holds stays readable, live, beside its conversation; it is where a click on the diagram already opens things, so a
person who has used the side panel knows where to look; and it needs no new behaviour (B3). The centred box is what
"dialog" usually means and puts the conversation in the middle of the eye, but it covers the part being talked about,
and a box that covers yet does not dim is neither modal nor beside (its focus rule would be new). The choice is open
question 1.

| Box | What | Configuration | Exists? |
|---|---|---|---|
| A head | the kind word, *Open as a page* (`/t/agents/integrator#chat`), × | the frame | **new** (the frame) |
| B the line | the chat panel's `says:`, its map form with a query of its own (`… and resident \| show now \| as table`) | a `says:` added to the agent page's `chat` | `says:` and `now` yes |
| C the conversation | the agent page's `chat`: C18, `live`, oldest first, a fixed-height scroller, the harness's prompt folded to a line | none: by reference; the chat layout (section 6) | C18 yes; the layout **new** (an option) |
| D what waits | the panel's `queue` query, drawn grey at the bottom | a second query on `chat` | `queue` yes (story 13's G4); its drawing **new** (the option) |
| E the jump | "2 new turns ↓", while scrolled up | the option | **new** |
| F the box | C18's `send:`, pinned under the scroller | none | yes (minimal) |

### 8.2 What a run did, from a block's runs

`train` (a program block, story 14's 2a). On its page, *Its runs*; the row opens the run's page (B1), the `did` cell
the run page's `did` panel beside, `m`. For a program it draws its output; for a rule its conditions and the branch; for
narrow AI its prediction; for a controller its state before and after: the run page's own rung alternatives, one panel.

```
 train                                       │ What a run did             Open as a page   ×
 program · farm · serves model-good          │ Did
 Now  running for 2m 10s …                   │ 13:41, took 3m, ran · its output, the last 40 of 212 lines
 History ▕█▏ ▕██▏  ▕█▏ ▕▒▒                   │ ───────────────────────────────────────────────────
  started took woken by      did             │ epoch 5/5  loss 0.088
  14:03    —   keep-good on  running         │ corrected flower/f-101 (setosa -> versicolor)
  13:41    3m  keep-good on  [retrained…] ◄──┤ …
  12:58   41s  keep-good on  error: no …     │ retrained on 7, wrong 7 -> 1
                                             │ Show all 212 lines
```

```yaml
- id: its-runs                                   # the agent page's, as today, one column changed
  draw:
    columns:
      - {name: did, format: link, to: item, beside: did}   # the run page's `did` panel
```

A rule's run shows the same panel drawing its conditions (term, value, branch): no use of its own.

### 8.3 "Why does it think this?" from an item's field

**On the item's own page it is not a dialog** (rule 3: the panel is on this page). The *Fields* table's value cell sets
a variable, `on: {click: {set: which, from: field}}`, with `which: {values: none}` (not `field`, a word the page
binds), and the page's *Each field, and who set it* (`lineage`) table filters by it (`where field = $which`, all while
none is chosen), the chosen field said in its head with × (B2, built).

```
 flower/f-117 · versicolor
 Fields                                         Each field, and who set it          which species ×
  species    [versicolor]  ◄── click             field    value       set by          rung     event             run
  checked     true                               species  versicolor  train           program  flower.corrected  run of train 13:41
  petal width 1.4
```

**From a table of items elsewhere** (a materialization's list, the Query page's result), later: the value cell opens that
item page's `lineage` beside, with its row chosen (the target page's variable in the dialog's path,
`/t/flower/f-117?var-which=species#lineage`).

## 9. What is new, exactly (4.4's step 1)

**Tried first:**

| | Would it do? | Why not |
|---|---|---|
| C1 to C18 | each draws what goes inside | none is a frame; a dialog draws no shape of its own |
| B3, the side panel | the right place and behaviour | its content is code (PartDetail), no panel drawn in it: this proposal gives B3 the panel form |
| B1, a link | today's *Open its chat* | leaves the diagram: the owner's complaint |
| `EditorFrame` | a dialog frame that exists | modal, dims and hides the page, no address, no focus handling |
| a `#ID` link (story 13's G2) | reaches the panel | still navigation |

**New:**

1. **`components/Dialog.tsx`**, the frame: the side sheet, its head, focus in and back, sizes, narrow widths, the
   address (`dialog=`, push once, replace), and a PanelBox inside it. About 200 lines and its CSS (tokens only). Not a
   component in section 1's sense (it draws no shape): recorded beside *Not a component: actions are not queries* as
   **Not a component: the dialog frame**.
2. **B3's panel form**: `on: {click: {beside: ID}}` (C1's rows, C5's spans) and a C1 column's `beside: ID`, in
   spec/dashboards.py `ON_EVENTS` and the column keys, offered by `GET /api/panel-kinds`; `check` refuses an unknown id
   and a panel on the opening page.
3. **One Escape order** for the app (Detail, Menu, the editor, the send box, the frame).
4. **C18's chat layout**, turned on by `send:` (section 6): its `queue` query, `height:`, the jump line, the folded
   prompt, the inert preview.
5. In code: `BlockLine`'s *Open its chat* opens beside.

**Not new:** no shape, no section 3 component, no behaviour number, no endpoint (the panel asks `/api/query` as any
panel does), no query word.

**Uses** (4.4 asks two): the resident's chat over Blocks and Dynamics (story 13); what a run did, from a block's runs
(story 14, 2a and 2b); later, a field's lineage from a table elsewhere, and the Inbox's evidence.

**Cost and tests:** the frame and its CSS; B3's form in spec/dashboards.py and the editor; lib/hrefs.ts giving a
target page's words without navigating; the chat option. Tests:
- unit: `check` refusing a dangling `beside:` id and one on the opening page, and `order: newest` with `send:`;
- browser, the fake resident: Blocks, the integrator, *Open its chat*, the sheet with the diagram drawn and the
  opener's box inside the canvas; send, the message grey at the bottom, then a turn; scrolled up, "N new turns ↓";
  Escape in a non-empty box blurs, a second closes, focus back on the opener; Back closes in one step; refresh reopens;
  × on a refreshed link stays on the page; a bad `dialog=` opens nothing and says so in grey;
- browser, aws-sim: a run's `did` from *Its runs*; a row click outside the cell still navigates;
- the risks: an agent page opening another agent's chat (`$agent` bound to the dialog's, the page's untouched); the
  sheet's panel stops asking once closed; the editor preview's box is inert;
- all at 1280 in light and dark, and at 390 wide.

## 10. Alternatives considered, and what is cut

- **Navigation only (today).** Back works and every view has a page; but the diagram, its zoom and its values are lost
  for every look at a chat or a log. Kept for lists and everything with more than one panel (rule 1).
- **A centred box** (section 8.1 B). The owner's choice; recommended against (it covers the diagram; a new behaviour).
- **A new behaviour, B12 "open over".** Revision 1's; the sheet opens beside, which is B3 (the review's issue 1).
- **A bottom drawer.** Takes the height a diagram and a conversation both need; a transcript reads down.
- **A popover at the node.** Too small for a conversation; hover detail (B10) gives a value's words.
- **A split view of two pages.** Heavier: two headers, two sets of words.
- **A fork of panels in the dialog.** Section 2: a fork is a page.

**Cut from revision 1** (the review's issue 8): inline `dialogs:` on a dashboard (hidden configuration; its one use is
B2 on the item page, or by reference elsewhere; re-proposed only with two uses no page's panel answers); the list of
fallback panel ids (`did` already draws by rung); `place: centre`, and moving `window.confirm` and `EditorFrame` onto
the frame (when the editor moves, it moves to a modal that traps focus); the `← integrator` back link; the rule's
conditions as a use of their own.

## 10a. The first build

**Built first:**

1. **The frame** (side sheet only), with `dialog=` (push once, replace, checked), the landmark, focus in and back, the
   widths and the phone's full width.
2. **The chat over Blocks and Dynamics**: *Open its chat* in the side panel (and the valve panel) opens the agent
   page's `chat` beside; the chat layout of section 6 on C18 with `send:`, on the agent page too (`order: oldest`,
   `height: 560`), its `queue` drawn grey at the bottom, "N new turns ↓", the harness's prompt folded.
3. **The runs table's `did` cell**: a C1 column's `beside: did` on the agent page's *Its runs*.
4. **The one Escape order** across the app.
5. **The inert preview**: C18's box in the panel editor's preview says "sends when on the page" and posts nothing
   (first of all: it is a live write today).

**Not built** (cut, or later with a use): inline `dialogs:`; panel-id lists; the centred box (unless the owner
chooses it: then it replaces 1's sheet and is named B12); moving the panel editor or `window.confirm` onto the frame;
the side panel drawn as a dialog of a part's panels; the Inbox's evidence and a lineage from other tables beside.

## 10b. Open questions for the owner

1. **The side sheet or a centred box** (section 8.1, A and B)? Recommended: the sheet: it hides none of the diagram and
   needs no new behaviour.
2. **In the address?** Recommended: `dialog=` in the query string, one history entry (section 4); never a path.
3. **One panel always?** Recommended: yes; the chat's queue inside the chat panel, at the bottom.
4. **The rule set** (section 3)? Recommended: adopt it as written, into DESIGNING-PAGES.md beside the page's look, and
   the browser tests naming the rule each use follows.
5. **The chat layout on the agent page too** (oldest first, fixed height, the box under it), undoing 3905a107e's
   newest-first? Recommended: yes; one chat, the same wherever it is drawn.
6. **The harness's prompt folded to one line** in a resident's chat? Recommended: yes, the batch a click away.
7. **The side panel as this frame later**, drawing a part's head panels? Recommended: yes, once the frame is built, so
   there is one thing at the right edge in one look.

## 11. Review

**Reviewer:** an independent session that did not write this proposal, 2026-12-04, against the Bible (sections 1 to 4,
5.5), CLAUDE.md *The page* and invariant 13, DESIGNING-PAGES.md, stories 13 and 14, transcript-send.md and
model-algebra.md (9.8, 12.6, 12.8), and the owner's words since it was written (below). **Seen live:** a copy of
examples/resident-integrator with the scripted fake (tests/resident_fake_claude.py, three turns, one owner's message),
its own `ERGOSTAT_HOME` and VictoriaMetrics on spare ports, at 1280x900 and 390 wide: Blocks with the integrator's side
panel, *Open its chat* to the agent page's `chat` panel, the agent page whole, a run's page (`/item/ergostat.run/…`),
the panel editor's dialog, the Query page. (aws-sim was not run: the runs table and a run's trace were seen on the
resident example, which has both.)

### Verdict: **approve with changes**

The core is right and should be built: **one panel, by reference to a panel a page already has, shown in the right-hand
column without leaving the page, kept in the query string.** It adds no shape and no component, it keeps the diagram
primary (invariant 9), and it matches the model algebra (a panel draws one rendering, D6; a fork is a page). But the
proposal carries more than its first use needs (inline `dialogs:`, a list of fallback panel ids, a centred variant, a
back link to the side panel), it names its behaviour for what it does not do ("open over", when the sheet opens
*beside*), its history rule makes × and Back fight, and it must be revised for the owner's new word on the chat: a
conventional chat, oldest at the top, newest at the bottom, the box pinned under a fixed-height conversation. Each
issue below has the change I recommend.

### What the owner has said since (weighed)

1. *"I would rather see a chat interface as a fixed-height box and a send message thing at the bottom. It will be
   better in a dialog."* Mockup 7.1 already draws oldest first with the box at the bottom, but the agent page's `chat`
   panel (current.json, `order: newest`, commit 3905a107e) and transcript-send.md put the box on top and the newest
   first. Live, that reads in two directions at once: the turns are newest first, but **inside a turn** the harness's
   prompt is on top and the answer under it, so the eye reads down a turn and up the conversation. And the panel is not
   a box: three turns of the fake made it about 1,500 px tall (`fit: true`), so the box and the newest turn are never on
   one screen together. Issue 6 settles this.
2. *"Figure out what situations we would use dialog boxes vs redirects."* Section 3 has the right instincts but no
   test a builder or a reviewer can apply. Issue 7 gives one, with examples across the page.
3. *"A single panel with a model query; maybe two or more panels, unsure."* One panel holds (issue 2), with the one
   real exception (the chat's queue) folded into the panel, not beside it.

### Issues and recommended changes

**1. Soundness against the Bible: the frame is not a component (agreed); B12 should be B3 with a panel, not a new
behaviour named "open over".**
The frame draws no shape and fetches nothing; the panel inside does both (via `/api/query`). Recording it beside *Not
a component: actions are not queries* as *Not a component: the dialog frame* is right, and 4.2 rule 2 (a new `.tsx`
under `components/`) is why it needed this proposal. No shape or component is missing: C18 draws the chat, C7/C8 the
output, C1 the conditions.
But section 5 makes the sheet a column of the page that **takes the width and never covers** it: in the side panel's
place, one thing at the right edge, replacing the side panel. That is B3's place and B3's behaviour ("open beside"),
with a panel instead of PartDetail's code. Two behaviours for one place on screen is the duplication 4.2 rule 4 warns
about, and "open over" misdescribes it.
*Change:* spell it as B3's second form: `on: {click: beside}` (the part's side panel, as today) and
`on: {click: {beside: PANEL_ID}}`, a column's `beside: PANEL_ID`. Keep the owner's word **dialog** for the thing on
screen and in the docs (and `dialog=` in the address, issue 3), but do not add a B12. Question 8 (the side panel as
this frame drawing a part's head panels) then falls out without a rename later. If the owner prefers a centred box
over the diagram after seeing both (issue 4), *then* it is a different behaviour and B12 is the right name.

**2. One panel: agreed; the chat's queue goes inside the chat panel, not beside it.**
Each of the owner's cases is one rendering of one thing, and model-algebra D6 says a panel draws one rendering; a
two-to-four-panel dialog is a page without an address, which is what CLAUDE.md *The page* rules out. The one real
second panel is story 13's *Waiting for its next turn*: in a chat the owner must see their message land, and today it
lands in a separate table (D) that the dialog would not show. A conventional chat shows a sent-but-undelivered message
at the bottom of the conversation, marked as waiting. *Change:* the chat panel gets two queries (4.3 already allows a
list, each with an `id`): `transcript` and `queue`, the latter the existing `… | queue | as table`; C18 with `send:`
draws the queue's messages from the owner after the last turn, in grey, "waiting for its next turn · 1 ahead of it",
until each becomes a turn. That is a C18 option reading a second query by id (as C1's sparkline column and `says:`'s
`from` already do), ordinary reviewed code. The frame's `says:` line ("busy 4m on a batch of 3 · 2 waiting") stays,
from the `now` reading. So "one panel" holds for every use, and section 2's table should say so for the chat.

**3. The address: a query string, yes; but replace, don't push a second dialog, and × must never leave the page.**
`dialog=` in the query string is right, and has a precedent the proposal should cite: the Query page keeps its open
canvas as `canvas=` with `replace`. Problems with the rules as written:
- *"Closing it goes back"* breaks on a shared or refreshed link: the dialog is then the first history entry of the
  tab, and `history.back()` leaves the app (or the page before it). *Change:* × and Escape remove `dialog=` with
  `replace` unless this page pushed the entry itself (keep a flag in history state: `{dialogPushed: true}`), in which
  case they go back.
- *Opening a second dialog pushes again*: Back then reopens dialogs one by one, and × after two opens reopens the
  first. *Change:* the first open pushes one entry; a second open while one is open replaces it. Back always closes the
  dialog in one step and then leaves the page, as phones expect.
- *The value is a path inside a URL.* *Change:* accept only an in-app path the router resolves to a known page whose
  design has the named panel id; anything else (another origin, an unknown page or id, a design without it after a
  switch) opens nothing and says one grey line in the page's notice place, never an error state. Test it.
- *`← integrator` back to the side panel* cannot survive a refresh (the side panel has no address), so it works only
  some of the time. *Change:* cut it from the first build; × returns to the page, and a click on the part reopens its
  side panel. (When the side panel becomes this frame, question 8, its own `dialog=` value gives the back link for
  free.)
- *Inline* `dialog=why&row=species` adds page-level words to the address that collide with variables (`row` is a word
  the page owns, 5.5). Moot if inline is cut (issue 8).

**4. Side sheet, widths, the phone, stacking.**
The side sheet that narrows the diagram is the right default (it keeps the diagram live: invariant 9), but the owner
said *dialog*, which most people picture as a centred box. *Change:* put both in front of the owner as screenshots of
mockup 7.1 at 1280 (sheet at 560 px; centred box with no scrim, the diagram visible around it), and record the choice;
build the sheet only.
- Widths: at 1280, `l` = min(960, 60%) = 768 px leaves the diagram about 480 px, too little to read a loop. *Change:*
  `s` 420 (the side panel's), `m` 560, `l` 50% of the width at most; the chat's default `m`; never let the page keep
  less than 560 px (at a narrower window the sheet takes the full width as on a phone).
- The canvas narrows but keeps its zoom (no re-fit) and pans the opener into view: agreed, and the browser test
  should assert the opener's box is still inside the canvas.
- Phone (under 760 px): a full-screen sheet under the header, Back closes it: agreed. Do not focus the textarea on
  open there (the keyboard covers the conversation); focus the title.
- Stacking: the header's menus and the window select open over the sheet; hover detail from the narrowed diagram
  must not draw under it; the panel editor (modal) over everything. Today three document-level Escape listeners
  (Detail.tsx, Menu.tsx, the editor's frame) all fire on one key. *Change:* one Escape order, innermost first (an open
  menu or completion popup, then a modal, then the sheet, then the side panel), each handler stopping the rest; tested.

**5. Focus and accessibility.** "No focus trap" is right for a non-modal sheet, but the rest needs tightening against
WAI-ARIA practice:
- `role="dialog"` with `aria-modal="false"` is announced as a dialog and leads screen-reader users to expect
  containment the sheet does not have. *Change:* the side sheet is a landmark, `<aside role="complementary"
  aria-labelledby=TITLE>` (as `aside.detail` is), in DOM order right after the page's main region so Tab reaches it
  naturally from the page and back (no portal to the end of `body`). Keep `role="dialog" aria-modal="true"` for a
  modal only, which then **must** trap focus and give it back (the panel editor's frame does neither today: fix it
  when it moves onto the frame, not before).
- On open, focus the sheet's title (`tabindex="-1"`), not the textarea, except when the opener was *Open its chat* on
  a wide screen, where the box is the obvious next step; on close, focus back to the opener, or to the diagram's
  canvas if the opener has gone (a refreshed link).
- Escape inside a non-empty send box must not close the sheet and lose the draft: first Escape blurs the box, the
  second closes.
- Live turns: one polite live region for "N new turns below" only, never the turns themselves.

**6. The chat layout (the owner's ask): an option on C18, implied by `send:`; not a variant.**
Same shape (S10, *transcript* profile), same rendering, a different scroll and box placement: that is an option by
4.2, not a component. *Change, in transcript-send.md and Transcript.tsx, and this proposal's 7.1:*
- **With `send:`, the transcript is a chat:** oldest at the top, newest at the bottom; `check` refuses `order: newest`
  with `send:` (drop the "box above when newest first" rule and the agent page's `order: newest`).
- **A fixed-height scroll box**, the conversation scrolling inside it, the box **pinned under it**, outside the
  scroller: on a page, `height: 560px` by default (a `height:` draw option; the panel's `fit` ignored for a chat); in
  the sheet, the sheet's height less its head and the box.
- **Opened at the newest**, scrolled to the bottom on first draw; follows new turns only while the reader is within
  48 px of the bottom; scrolled up, a line pinned at the scroller's bottom, *"2 new turns ↓"*, jumps to the latest.
  The *Follow* toggle goes (auto-follow at the bottom is the convention). Today's following measures against the
  *window* (`atEnd` uses `window.innerHeight` and listens to window scroll): it must measure the scroll box, or it
  will not work in the sheet at all.
- **Sent messages land at the bottom at once**, grey, "waiting for its next turn" (issue 2), then become the turn.
- **The harness's turn prompt** (the "Turn 3 of integrator (woken by: event) … Items you are responsible for …" block,
  2,000 characters of JSON fields live) folds to one line ("woken by 2 events · your message"), with the owner's own
  words quoted under *you*; the owner's message is the conversation, the batch is context. This is most of why the
  owner called it "a bad chat interface".
- Without `send:`, C18 is unchanged (a session's page reads a finished session as a document, oldest first).

**7. Dialog, page or side panel: a rule set.** Section 3 should open with this, and the browser tests should name
the rule each use follows.

- **Page** (navigate; B1) when you are *going to a thing*: you click its name or its row, it is an object (an id, a
  history), you might come back or share it, or it needs more than one panel. Lists of objects always navigate.
- **Side panel** (B3) when you ask *what is this part of the diagram*: its kind, definition, loops, links. Code, one
  per click on a shape; it is where dialogs on a diagram are opened from.
- **Dialog** (B3 with a panel, issue 1) only when **all three** hold: (a) **one panel** of some page answers it;
  (b) the place you are reading **holds state you would lose** and still matters while you look (a diagram's pan, zoom
  and live values; a Query page's result; a long table scrolled to a row); (c) it is **about one value or one part on
  that place** (a cell, a node, a field), not the place's main subject. Fail any one: navigate.
- **Never a dialog:** a decision (the Inbox), a confirmation (none new), editing configuration (the panel editor is a
  modal tool, a separate thing), a list of objects, anything you would bookmark.
- **Always an escape:** Cmd, Ctrl or Shift click navigates; *Open as a page* in every dialog's head.

| Where | Click | Opens | Why |
|---|---|---|---|
| Blocks / Dynamics / Process | a node, a valve, a stock | side panel | what is this part |
| side panel of a resident | *Open its chat* | **dialog**: the agent page's `chat` | one panel; the diagram is the state; about this node |
| side panel | *Its page*, *Now*, *Its runs* | page | going to the agent; *Now* is its page's first screen |
| agent page | its own `chat` panel | in place (a panel) | the page's own subject: no dialog from the page it lives on |
| a block's runs table | the row, the time | page (the run's trace) | an object; the trace is several panels |
| a block's runs table | the `did` cell | **dialog**: the run page's `did` | one panel about one value; the list keeps its scroll |
| a run's or an episode's trace | *Woken by*'s commander, *Produced*'s items | page | following a chain of objects is navigation; Back walks it |
| a run's *Its output* | *Show all 212 lines* | in place (B6 fold) | more of the same panel |
| an item's page | a field's value | B2: sets a variable (`values: none`) the page's `lineage` table (*Each field, and who set it*) filters by | the panel is already on the page: a dialog from the page it lives on is a missing variable, not a dialog |
| a table of items elsewhere (a materialization's, the Query page's) | a field's value | **dialog**: that item page's `lineage`, `$row` bound | one panel, about one value; the table is the state |
| the Inbox | an entry's verbs | in place (C12 answers) | a decision is never a dialog |
| the Inbox | an entry's evidence (*its loop*) | **dialog** (later): the goal page's `loop` | one panel; you look back and forth between the question and its evidence |
| the Query page | an id in the result | page | the query is in the address (`q=`); Back restores it |
| a session's table (any page) | a row | page (the session) | the owner, 2026-11-29: never a transcript beside the list |

**8. Cut from the first build.**
- **Inline `dialogs:` on a dashboard.** It is hidden configuration (panels a reader cannot see until a click), a new
  dashboard key, a second binding route (`with:`), and its only use (7.4) is answered without it: the item page already
  has a `lineage` table (a row per field, who set it, from which event and run), so on the item page it is B2 on that table, and from elsewhere it is a dialog by reference to
  it. Re-propose it with two uses no page's panel answers.
- **`dialog: [output, conditions, did]`** (the first that is not quiet): it asks up to three queries to choose one,
  and the run page's `did` panel already draws by rung. Use `beside: did`.
- **`place: centre`** and moving `window.confirm` and `EditorFrame` onto the frame: no use needs them now; when the
  editor moves, it moves to a modal that traps focus (issue 5).
- **The `← integrator` back link** (issue 3).
- **7.3's rule conditions** as its own use: `did` covers it.
- *Keep:* the frame (sheet only), B3 with a panel id (in code for *Open its chat*, and as a C1 column key), `dialog=`,
  `check` refusing an unknown panel id, the chat layout (issue 6), and the two uses: the chat over Blocks and Dynamics,
  the runs table's `did` cell.

**9. Invariant 13.** The sheet as specified complies: the tinted surface, a hairline at its left, no shadow, no
radius, no scrim, the kind word small and grey, the title 17/600, the accent only for *Open as a page*, the focus ring
and links; tokens only, light and dark. Keep it that way in the build: no drop shadow "to lift it", no coloured top
stripe, the waiting message grey (not amber: a message waiting is not a warning), *busy* and *ready* words, never dots.
The centred box's scrim (if ever built) is acceptable as the editor's already is: a wash, not a shadow.

**10. Risks.**
- *Two ways to the same panel:* `beside: chat` from a diagram and the panel on the agent page must stay one panel by
  reference, never copied into a design; `check` should refuse a dialog whose target is a panel on the same page.
- *Live cost:* a live transcript in a sheet plus a live diagram doubles polling on a busy page; the sheet's panel must
  stop asking when closed (unmounted) and share the window's tick.
- *The editor preview writes:* the panel editor's preview draws C18's live send box (seen live), so a word typed in a
  preview is sent to the resident. Make the box inert in the preview ("sends when on the page") before dialogs put the
  same panel in more places.
- *Discoverability of a cell that opens beside while its row navigates:* the cell is drawn as a link (the accent) and
  says what it opens on hover (B10); test that a row click outside it still navigates.
- *The words a reference binds* (`$agent`, `$item`) shadow the page's own inside the sheet: test a page whose own
  `$agent` differs from the dialog's (an agent page opening another agent's chat).

### Changes for the author (short list)

1. Spell the behaviour as B3 with a panel (`{beside: ID}`, a column's `beside:`), keep "dialog" as the word; no B12.
2. Section 2: one panel holds for every use; the chat's queue is a second query of the chat panel, its waiting
   messages drawn at the conversation's bottom.
3. Section 3: open with the rule set and examples table of issue 7.
4. Section 3's address: push once, replace on a second open, × and Escape replace unless this page pushed; validate
   `dialog=` against the router and the design; say nothing broken when it does not resolve.
5. Section 5: `role="complementary"` landmark in DOM order, focus to the title (the box only for *Open its chat* on a
   wide screen), back to the opener; one Escape order across the app; Escape in a non-empty box blurs first; widths
   420/560/50% with 560 px kept for the page; no textarea focus on a phone.
6. Section 7.1 and transcript-send.md: the chat layout of issue 6 (oldest first, fixed-height scroller, box pinned
   under it, auto-follow at the bottom, "N new turns ↓", the harness's prompt folded), and the agent page's `chat`
   panel to `order: oldest` with `height:`.
7. Cut inline `dialogs:`, the panel-id list, `place: centre`, the `← integrator` link and 7.3 from the first build;
   redo 7.4 as B2 on the item page and by reference elsewhere.
8. Add screenshots of 7.1 as a sheet and as a centred box for the owner's choice; add the risk tests of issue 10 to
   section 8's cost.

## 12. The owner's decision

**Approved, 2026-12-04, with every open question as recommended** (recorded in NOTES.md, *Dialogs*, and in the Design
Bible's decisions):

1. the **side sheet**, not a centred box;
2. the dialog in the address as **`dialog=`**, one history entry (a second open replaces it), never a path;
3. **always one panel** (the chat's queue a second query of the chat panel);
4. the **rule set** adopted into DESIGNING-PAGES.md (section 5, *Dialog, page or side panel*), the browser tests naming
   the rule each use follows;
5. the **chat layout on the agent page too** (oldest first, `height: 560`, the box under it), undoing 3905a107e's
   newest-first, box-above;
6. the harness's long turn prompt **folded to one line** in a resident's chat;
7. **later**, the side panel itself made this frame (not now).

**Built (the first build, section 10a), 2026-12-04:**

- *The frame*: `components/Dialog.tsx` (with `components/dialogContext.ts`, the handle a cell or a side panel's link
  opens it by, apart from the panels it draws). B3's panel form as a C1 column's `beside: ID` and as `on: {click:
  {beside: ID}}`; `check` refuses an id no page design has on the row's page (spec/dashboards.py `_dialogs`, reading
  the designs' panel ids) and one of the page it is opened from. A page the model declares in that page's place (a
  `page: agent` dashboard, a materialization's own show) is drawn from there, as Resolve.tsx draws the page. Its width is
  the panel's size (`s` 420, `m` 560, `l` and `full` half the window); the page keeps 560 px, else (and under 760 px)
  the whole width under the header. Closing focuses the opener, else the part it was about, else the diagram's canvas
  (made focusable, `tabindex="-1"`: a part's `g` takes no focus). It is drawn outside the side panel's provider, so a
  `{click: beside}` (the side panel form) inside a dialog does nothing yet.
- *The address*: as section 4. The entry this page added is known by react-router's history index, kept in memory:
  after a refresh, × replaces (as a shared link's does).
- *The one Escape order*: `lib/escape.ts` (a menu 50, a modal 40, a send box with words 30, the dialog 20, the side
  panel 10), replacing Menu.tsx's, Detail.tsx's and the panel editor's own listeners; a completion popup that took the
  key (its default prevented) is left alone.
- *The chat*: C18 with `send:` (Transcript.tsx `ChatLayout`; kinds/general.tsx `TranscriptAsked`); `height:` a draw
  option; the agent page's `chat` two queries (`transcript`, `queue`) and `kind: transcript` written (no one `as` says
  it). A waiting message already said in a turn is not drawn twice. The *Follow* control is left out of a chat.
- *Open its chat*: BlockLine (PartDetail.tsx) opens beside; the Dynamics view's valve panel draws the same line for each
  resident block next to its flow (`all | around flow.F within 0 | where kind = block and resident`; the part API's
  `agent`, which the panel's "filled by" reads, is never set for a block, so it could not be used). The part clicked is panned into the narrowed canvas (DiagramCanvas.tsx, an
  `ergostat:reveal` event), the zoom kept.
- *The runs tables*: the agent page's *Its runs* and *Its history* (`episodes`), each `did` cell `beside: did` and the
  row `on: {click: link}`.
- *The inert preview* (item 5) landed apart, 99c96bf12; the Query page's drawn answer was then made live again (it is
  an answer, not a preview), its canvas while edited still a preview.

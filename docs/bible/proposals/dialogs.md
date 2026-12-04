# Proposal: dialogs (a panel opened over the page, with no path of its own)

> **Status: PROPOSED (2026-12-04)**, a document only; nothing here is built. By the Bible's 4.4: what a dialog is, what
> was tried, the recommendation, its uses, its cost. It adds **no data shape and no component to section 3's list**: it
> adds one behaviour (B12, *open over*) and one frame that holds an ordinary panel (`components/Dialog.tsx`, a new
> `.tsx` under `components/`, hence this proposal: 4.2's rule 2). Waiting for a reviewer who did not write it (section
> 11), then the owner (section 12).

The owner, 2026-12-04: *"It makes sense here, because it's specifically a 'chat' or 'process stdout/stderr' or 'rules
output', and that makes sense as an ephemeral dialog that isn't a URL path. It would make sense for a dialog box to be
defined as 'a single panel' with a model query to it. It might make sense for a dialog box to have two or more panels,
I'm not sure. But this is the idea here. We haven't decided this or discussed this."*

The trigger: a resident's block on the Blocks view opens the side panel, whose first link is *Open its chat* (story
13, built with story 14's line). It navigates to the agent page at `#chat`, and the diagram the owner was reading is
gone. The owner would rather the chat open over the diagram.

## 1. Today (seen live, 2026-12-04)

A copy of examples/aws-sim (AI off, the router's free stand-in) and the resident test project with its scripted fake
(tests/resident_fake_claude.py), each in its own `ERGOSTAT_HOME`, one VictoriaMetrics of their own on a spare port,
screenshotted at 1280x900. What is dialog-like now:

| What | Where | How it behaves |
|---|---|---|
| **The side panel** (`aside.detail`, components/Detail.tsx; its content components/diagram/PartDetail.tsx) | a diagram's part, a goal, a row with `on: {click: beside}` (B3) | a column of its own at the right (`--detail-w`, 420 px), on the tinted surface, a hairline left; it takes the page's width, never covers it; one at a time; closed by ×, Escape or going to another page; no address. Its content is code, not panels. For a block (story 14): *Open its chat · Now · Its turns · Its page* and one grey line of its now |
| **The panel editor** (components/panels/editor/PanelEditor.tsx `EditorFrame`) | Edit, then a panel's Edit | the one real dialog: a portal on the body, `role="dialog" aria-modal="true"`, the page dimmed under it (`--scrim`), the box 1000 px wide from the viewport's top, a hairline and the menus' radius, no shadow; Escape cancels. The frame neither moves focus into itself, keeps it there, nor gives it back |
| **Menus** (components/Menu.tsx) | the header's selects, `···` | under their button, a hairline, no shadow; Escape or a click outside closes |
| **`window.confirm`** | EditableDashboard.tsx, once: *Revert to the design's* | the browser's own box, outside the page's look |
| **The Inbox's entries** (C12) | `/inbox` | decisions on a page, flat between hairlines: not dialogs, and not to become them |
| **A run's trace** (story 14, built) | `/…/run/ID` (an `ergostat.run` item's page) | a page: head, *Woken by*, *Saw*, *Did*, *Its conditions* (a rule's), *Its output* (a program's, `log-tail`), *Produced*, *Its loop*, *Its work log* |
| **The resident's conversation** | the agent page's `chat` panel: C18 with `send:` | a panel of a page; reaching it from the diagram leaves the diagram |

(The stylesheet still holds the vanilla page's split-pane rules, `body.split-on`; no React code sets them.)

So the side panel answers "what is this part", the panel editor is a modal tool, and everything with a query lives on
a page. Nothing shows a panel over another page.

## 2. What a dialog is

**A dialog is one panel, shown over the page you are on, without leaving it.** It is exactly a panel (Bible 4.3: a
name, a query, a kind inferred from its `as`, `draw:` options, `says:`, `live:`), in a frame with a title, a close and
a link to where it lives for good. It has no path of its own: the page under it keeps its address, its window and its
words, and the dialog reads them.

Two ways to name what it shows:

1. **By reference (the main form): a panel of another page.** *Open its chat* opens the agent page's `chat` panel,
   bound as that page would bind it (`$agent = integrator`), over the diagram. Nothing is configured twice: the chat is
   the agent page's panel, the output is the run page's `output` panel, and "open it for good" is the link that
   already goes there (`/agents/integrator#chat`, story 13's G2).
2. **Inline: a panel written where it is opened**, for an answer no page has as a panel (section 7's "why does it think
   this?" is one field's lineage, one row of the item page's table). Its durable place is the Query page with its query.

In the model algebra's terms ([model-algebra.md](../../proposals/model-algebra.md), 9.8 and 12.8): a page is a slice and
a curated fork of renderings; **a dialog is one member of some slice's fork, drawn without its slice's address.** By
reference, the slice is the target page's (`all | block integrator`); inline, the opener's.

### One panel, or a small fork?

| | One panel | A small fork (two to four panels of one slice) |
|---|---|---|
| The chat | C18 with `send:`; its `says:` (the map form, a query of its own) gives the line "busy 4m on a batch of 3 · 2 waiting" | the transcript and story 13's queue table side by side: needs 900 px or more, which hides the diagram |
| A program run's output | `output` (`log-tail`, live) | the trace's five parts: that is the run's page, which exists |
| A rule's evaluation | `conditions`, its `says:` the branch | the same: the run's page |
| "Why does it think this?" | one fields document: value, set by (block, rung), event, run, when, why that block does it | the lineage and the run's *Did*: two hops, the second is a link |
| What it costs | the frame holds one PanelBox; its size is the panel's | a layout inside the frame (rows, widths), a second dashboard grid, and a reason to make dialogs into hidden pages |

**Recommended: one panel.** Each of the owner's cases (a chat, a process's stdout and stderr, a rule's output) is one
rendering of one thing. When one panel is not enough, the thing has a page and the dialog's *Open as a page* goes there;
a dialog that wants a fork is a page that has not been written yet. The frame's head line is the panel's own `says:`,
so the one number that would have been a second panel ("2 waiting") is a sentence over it.

## 3. When to use a dialog, and when not

**Use a dialog to keep what you are reading in view** while you look at one more thing about a part of it:

- over a **diagram** (invariant 9: the diagram is primary; leaving it to read a chat or a log loses the place, the zoom
  and the values the owner was following);
- from **one value** on any page (a field, a cell, a state), for the one panel that says where that value came from.

**Not a dialog:**

| Instead | When |
|---|---|
| **A page** | anything you would link to, come back to, or read for more than one panel: an object (CLAUDE.md, *The page*: what the owner cares about is an object with a page, a history and a query). A run, an episode, a session, an item, an agent each has its page; a dialog only ever shows a panel of one, or a query |
| **The side panel** (B3) | "what is this part": its kind, its definition, its loops, its links. It stays the first thing a diagram's click opens, and the dialog is opened from it |
| **A row's link** (B1) | a list of runs, sessions or items: a row opens its page. The owner, 2026-11-29: a table of a block's sessions opens the session's page, *never a Transcript beside the list* (Bible C18). This proposal keeps that rule |
| **The Inbox** (C12) | a decision. Never a dialog that asks the owner something: "for you" is decisions on the Inbox, and the owner never wants to approve or retry by hand |
| **A panel on the page** | something the page should always show. A dialog that is opened from the same page every visit is a missing panel |
| **Hover detail** (B10) | a value's few words (a reading, its age): no click, nothing opens |

**Confirmations.** Ergostat has one (`window.confirm` before *Revert to the design's*). A confirmation has no query and
no panel, so it is not this proposal's dialog. Recommended: no new confirmations; when the frame exists, that one uses
it (`place: centre`, below) so it looks like the page; better still, the revert says what it does on its button and is
undone by its own *Revert*.

### Durability: promoting a dialog

- **Open as a page** (always, in the frame's head): by reference, the target page at the panel (`…#chat`); inline, the
  Query page with the dialog's query and words. Following it closes the dialog and navigates, as a link does.
- **Keep as a panel** (edit mode only, inline dialogs): the panel copied onto the page under it, as *Copy as a custom
  panel* copies a compiled query today (not linked; D5). By reference there is nothing to keep: the panel is already
  on its page.

### Does it get an address?

The owner's words are "isn't a URL path", and the trade-off is Back, refresh and sharing:

| | No trace in the address | A query string, `?dialog=…` (recommended) | A path of its own |
|---|---|---|---|
| Refresh | closes it | reopens it | reopens it |
| A copied link | opens the page without it | opens the page with it open | opens something that is not a page |
| Back | leaves the page (the dialog with it) | closes the dialog, then leaves the page | the page under it is lost |
| The page under it | yours | yours | gone: it is navigation again |

**Recommended: a query string, not a path.** Opening a dialog pushes one history entry with `dialog=` added to the
address (`/t/diagrams?view=blocks&dialog=/t/agents/integrator%23chat`); Back closes it, closing it goes back, refresh and
a shared link reopen it over the same page. This is how the address already keeps a table's sort (`sort=`), a variable
(`var-NAME=`) and a scroll (`#chat`): state of the page, not a page. An inline dialog's value is its name and its bound
words (`dialog=why&row=species`), never query text. Opening a second dialog replaces the first (section 5) and pushes
again, so Back steps back through them without any stacking on screen.

## 4. How it is configured

Everything in the YAML a dashboard already holds (designs' JSON, an owner's `dashboards:`, a project's `pages:`).

**B12, open over**, one new behaviour beside B1 (link) and B3 (beside):

```yaml
# a table's row: its page's panel `output` over this page, its words the row's page's ($item = the run)
on: {click: {dialog: output}}

# a link column: the link opens over the page instead of going (Shift or Cmd click still goes)
draw:
  columns:
    - {name: run, format: link, to: item, dialog: did}
```

`{dialog: ID}` names a panel by its `id` on the page the row or link goes to (lib/hrefs.ts builds that page, as B1
does); `check` refuses an id that page's design does not have (`bad-dashboard`, naming the page and its panel ids).

**Inline dialogs**, declared on the dashboard beside `variables:` and opened by name:

```yaml
dialogs:
  why:                                     # a panel, every key as a panel's (4.3), plus the frame's
    name: "Why {field} is {value}"         # a template of the bound row, as says: is
    query: {model: "all | item $item | items | lineage | where field = $row | as document"}
    draw: {format: fields}
    size: s
panels:
  - name: Fields
    query: {model: "all | item $item | items | fields | as table"}
    draw:
      columns:
        - {name: field, format: code}
        - {name: value, dialog: {name: why, with: {row: field}}}   # the cell opens it, $row the row's field
```

**The side panel's links are code** (PartDetail.tsx `BlockLine`, ordinary reviewed code): *Open its chat* opens its
target `#chat` over the diagram instead of going there; *Now* and *Its runs* stay links to the page (they are the page's
first screen). The Dynamics view's valve panel says the same.

**The frame's own keys** (nothing else; every other key is the panel's):

| Key | Words | Default |
|---|---|---|
| `size` | `s` (420 px, the side panel's width), `m` (640 px), `l` (min(960 px, 60% of the width)) | the target panel's: `s`, `m`, `l`, `full` read as `s`, `m`, `l`, `l` |
| `place` | `side`, `centre` | `side`; `centre` only for a confirmation |

## 5. Look and behaviour (invariant 13)

**A side sheet, in the side panel's place.** It opens at the right edge, under the header, the full height of the
page's area, on the tinted surface with a hairline at its left: the side panel's look, wider. Like the side panel, it
**takes the width, never covers the page**: the diagram's canvas narrows and stays live, pannable and zoomable; hover
detail still works on it. The part it was opened from is kept in view (the canvas pans it into what is left, never
re-laid out). No shadow, no scrim, no radius on the sheet (it is a column of the page, not a card on it).

- **Its head**: the kind in small grey (as the side panel's: *Conversation*, *Output of a run*), the panel's name at
  17/600, the panel's `says:` line under it in grey; at the right, *Open as a page* (a link, the accent) and ×. Then the
  panel as a PanelBox draws it, at the sheet's width, scrolling inside the sheet.
- **One thing at the right edge.** The dialog replaces the side panel it was opened from; its head says *← integrator*
  (back to that side panel). A click on another part of the diagram opens that part's side panel in its place (the
  dialog closes; Back reopens it).
- **No dialog on a dialog.** A dialog link inside a dialog replaces it (and pushes, so Back returns); a page link closes
  it and goes. The one exception: a `centre` confirmation may sit over a side sheet, since it is answered at once.
- **Non-modal.** The page stays usable beside it, so there is no focus trap: on open, focus moves into the sheet (its
  first control: the send box of a chat, else its title); Escape closes it from anywhere in it and gives focus back to
  what opened it; Tab leaves it for the page as from any column; `role="dialog"`, `aria-labelledby` its title,
  `aria-modal` false.
- **`place: centre`** (a confirmation only): modal, the page dimmed by `--scrim` (the panel editor's), the box centred
  at 480 px with a hairline and the menus' 6 px radius, no shadow (the scrim separates it, as it does the editor); focus
  trapped, Escape is its *Cancel*, focus given back.
- **Live**: the panel's own `live:` (B11) and the page's window: a dialog asks with the window of the page under it,
  so a log or a conversation reads the same moment as the diagram. The window select still works while it is open.
- **Narrow** (under 760 px): the sheet is the whole screen under the header (a full-screen sheet), its head the same;
  Back closes it, as phones expect.
- **Light and dark**: the tokens only; nothing in the frame writes a colour. The accent for its links and focus alone.
- **Motion**: the side panel's 0.14 s slide, none under `prefers-reduced-motion`.

## 6. Its words: the context it was opened from

A dialog's query reads words as a page's does (5.2), **bound from where it was opened, over the page's**:

- **By reference**: the target page's words, from the link (`$agent` for an agent page, `$item` for a run, an episode
  or any item, `$goal` for a goal), exactly as navigating there would bind them, plus the window of the page under it.
  Inside the dialog these replace the page's own words of the same name; outside it nothing changes.
- **Inline**: the page's words, plus `$row` (and the row's other columns by name) from `with:`, as a repeated panel
  binds them (B9). A diagram part's id is not a word today; an inline dialog opened from a diagram reads `$agent` or
  `$goal` (a block or a goal), the only parts with pages.

No new word is needed for the four uses below; `$part` and `$run` are not proposed (a run is an item: `$item`).

## 7. Mockups (text, 1280 wide)

### 7.1 The resident's chat over the Blocks diagram

Blocks, its integrator clicked, then *Open its chat* (story 13's first ask). The sheet at `size: m` (640 px), the
diagram on the left 640 px, the integrator still in view.

```
ergostat  System t v   Overview  Diagrams  Query  Inbox  Goals  Agents                       [Since start v]  Auto
─────────────────────────────────────────────────────────┬──────────────────────────────────────────────────────────
 Dynamics · Blocks · Process        Everything v   ···   │ ← integrator                    Open as a page   ×  (A)
                                                         │ Conversation
   r ─►(Σ)─ e ─►[ C integrator ]─ u ─►[ P 1/s ]──┬── y ► │ Its conversation
         −▲      AI agent, resident               │      │ busy 4m on a batch of 3 · 2 waiting              (B)
          └──────────[ H ready-changes ]◄─────────┘      │                                        turn  cost
                                                         │ events     change.ready change/1          1  $0.01  (C)
   [ the rest of the diagram, live, pannable ]           │ assistant  Waiting on the owner's hold.  1
                                                         │ events     change.ready change/2          2  $0.02
                                                         │ assistant  Both held.                     2
                                                         │ you        hold merges until the flaky…   3
                                                         │ assistant  Holding merges to main.        3  $0.01
                                                         │ ┌───────────────────────────────────────────────┐
                                     −  Fit  +  Values   │ │ Say something to integrator                   │ (D)
                                                         │ └───────────────────────────────────────────────┘
                                                         │ ⌘↵ sends                                     Send
─────────────────────────────────────────────────────────┴──────────────────────────────────────────────────────────
 address: /t/diagrams?view=blocks&dialog=%2Ft%2Fagents%2Fintegrator%23chat
```

| Box | What | Configuration | Exists? |
|---|---|---|---|
| A head | back to the side panel, the kind word, *Open as a page* (`/t/agents/integrator#chat`), × | the frame | **new** (the frame) |
| B the line | the panel's `says:`, its map form with a query of its own (`… and resident \| show now \| as table`) | a `says:` added to the agent page's `chat` panel | `says:` yes; the reading `now` yes (story 14) |
| C | the agent page's `chat` panel: C18, `live`, `order: oldest`, `follow` | none: by reference | yes |
| D | C18's `send:` | none | yes (minimal, transcript-send.md) |

The side panel's *Open its chat* opens `{dialog: chat}` on its target, in code (`BlockLine`).

### 7.2 A program run's output, from the agent page's runs

`train` (a program block, story 14's 2a). On its page, *Its runs*; the `did` cell of a row opens the run's `output`
panel over the agent page, `size: l`. The row itself still opens the run's page (B1).

```
 train                                     │ ← its runs                          Open as a page   ×
 program · farm · serves model-good        │ Output of a run
 Now  running for 2m 10s …                 │ Its output
 History ▕█▏ ▕██▏  ▕█▏ ▕▒▒                 │ 13:41, took 3m, ran · 212 lines, the last 40
  started took woken by      did           │ ───────────────────────────────────────────────────────
  14:03    —   keep-good on  running       │ epoch 5/5  loss 0.088
  13:41    3m  keep-good on  [retrained…]◄─┤ corrected flower/f-101 (setosa -> versicolor)
  12:58   41s  keep-good on  error: no …   │ …
                                           │ retrained on 7, wrong 7 -> 1
                                           │ Show all 212 lines
```

```yaml
- id: its-runs                                   # the agent page's, as today, one column changed
  draw:
    columns:
      - {name: did, format: link, to: item, dialog: output}   # the run page's `output` panel
```

The frame's line is the run page's `output` panel's `says:` (added there: `"{started|time}, took {took|duration},
{outcome} · {lines} lines, the last 40"`), so the page gains it too.

### 7.3 A rule's evaluation

`train-when` (a rule, story 14's 2b). The same column opens the run page's `conditions` panel (C1: term, value,
branch), `size: s`; its `says:` the branch taken.

```
 │ ← its runs                          Open as a page   ×
 │ Evaluation of a rule
 │ Its conditions
 │ max took its first argument: 1
 │ term                         value   branch
 │ fb                               1
 │ arriving                         3
 │ min(1, arriving)                 1
 │ max(fb, min(1, arriving))        1   first
```

A run of a block of another rung has no `conditions`; the column's `dialog:` may be a list, the first panel the target
page draws (not quiet) opened: `dialog: [output, conditions, did]`. So one column serves every rung, as the run
page's quiet alternatives do.

### 7.4 "Why does it think this?" from an item's state

An item's page (`flower/f-117`); its *Fields*' value cell opens the inline dialog `why` of section 4, `size: s`,
bound `$row = species`.

```
 flower/f-117 · versicolor                        │ ← flower/f-117                 Open as a page   ×
 Fields                                           │ Lineage of a field
  species      versicolor   ◄─────────────────────┤ Why species is versicolor
  checked      true                               │ set 13:43 by a run of train
  petal width  1.4                                │ value     versicolor (was setosa)
                                                  │ set by    train, program block
                                                  │ event     flower.corrected  9c1e…
                                                  │ run       run of train 13:41          (a link: its page)
                                                  │ why       train corrects flowers model-good says are wrong
```

The run link inside goes to the run's page (and closes the dialog); `dialog: did` on it would replace this
dialog with that run's *Did* instead. *Open as a page* opens the Query page with
`all | item flower/f-117 | items | lineage | where field = species | as document`.

## 8. What is new, exactly (4.4's step 1)

**Tried first:**

| | Would it do? | Why not |
|---|---|---|
| C1 to C18 | each draws what goes inside | none is a frame; a dialog draws no shape of its own |
| B3, the side panel | the right place, at the right edge | its content is code (PartDetail), 420 px, and no panel or query is drawn in it; making the side panel a dashboard is a larger change (section 9) |
| B1, a link | today's *Open its chat* | leaves the diagram: the owner's complaint |
| `EditorFrame` | a dialog frame that exists | modal, dims and hides the page, 1000 px, no address: the opposite of what a dialog over a diagram needs |
| a `#ID` link (story 13's G2) | reaches the panel | still navigation |

**New:**

1. **`components/Dialog.tsx`**, the frame: the side sheet and the centred box, its head, focus in and back, Escape,
   sizes, narrow widths, the address (`dialog=`, one history entry), and a PanelBox inside it. About 200 lines and its
   CSS (tokens only). It is not a component in section 1's sense (it draws no shape), so it is recorded beside *Not a
   component: actions are not queries* as **Not a component: the dialog frame**, and the panel editor's `EditorFrame`
   moves onto it later (`place: centre`, a size of its own).
2. **B12, open over**: `on: {click: {dialog: ID}}` (C1's rows, C5's spans, C11's states: those whose click already
   links), and a column's `dialog: ID | [IDs] | {name, with: {NAME: COLUMN}}` on C1 (a column key, not the old `open`, which `on:` replaced) and a fields document's
   links; in spec/dashboards.py `ON_EVENTS` and the column keys, offered to the editor by `GET /api/panel-kinds`.
3. **`dialogs:`** on a dashboard (inline dialogs, at most 8, each a panel's keys plus `size` and `place`), checked as
   panels are; `check` refuses a reference to a panel id the target page has not.
4. In code: `BlockLine`'s *Open its chat* opens over (ordinary reviewed code).

**Not new:** no shape, no section 3 component, no endpoint (the panel inside asks `/api/query` as any panel does), no
query word.

**Uses today** (4.4 asks two): the resident's chat over Blocks (story 13), a run's output or conditions from a block's
runs (story 14, 2a and 2b), a field's lineage (story 14, mockup 4).

**Replaces:** navigating away from a diagram to read a chat; `window.confirm`'s one use (later); the editor's own frame
(later).

**Cost:** the frame and its CSS; B12 and `dialogs:` in spec/dashboards.py and the editor's form; lib/hrefs.ts giving a
target page's words without navigating; tests: a unit test of `check` (a dangling `dialog:` id, an inline dialog's
keys), a browser test with the fake resident (Blocks, the integrator, *Open its chat*, the sheet with the diagram still
drawn, send, Escape gives focus back, Back closes, refresh reopens), one with aws-sim (a run's output from *Its runs*),
both at 1280 in light and dark and at 390 wide.

## 9. Alternatives considered

- **Navigation only (today).** Back works and every view has a page; but the diagram, its zoom and its values are lost
  for every look at a chat or a log. Kept for lists (B1) and for everything with more than one panel.
- **Widen the side panel and put panels in it.** The same place on screen, and the side panel could later be panels
  itself (a part's page panels, quiet). But it would make the side panel two things (what a part is, and any panel
  about it), and it is code today. Recommended later, as convergence: the side panel drawn as a dialog of the part's
  page's head panels, once the frame exists.
- **A bottom drawer** (as browsers' developer tools). Keeps the diagram's width, but takes the height a 1280x900 diagram
  and a conversation both need; a transcript reads down, not across.
- **A centred modal for everything.** Hides the diagram under a scrim: the opposite of the ask. Kept for confirmations.
- **A popover at the node.** Too small for a conversation or a log; hover detail (B10) already gives a value's words.
- **A split view** (two pages side by side, as the vanilla page's `split-on` once did). Heavier: each pane a page with
  its own header and words; the owner asked for one thing over the diagram, not two pages.
- **A fork of panels in the dialog.** Section 2: a fork is a page.

## 10. Open questions for the owner

1. **One panel, or a small fork?** Recommended: one panel; its `says:` line carries the one number a second panel
   would. A thing that needs more has a page, one click away.
2. **In the address?** Recommended: a query string (`dialog=`), one history entry: Back closes it, refresh and a shared
   link reopen it, and the path stays the page under it. Never a path.
3. **By reference, inline, or both?** Recommended: both, reference first: a dialog normally shows a panel a page already
   has, so nothing is configured twice and *Open as a page* always has somewhere to go. Inline only for an answer no
   page has as a panel, its durable place the Query page.
4. **A side sheet that takes the width, or one over the diagram?** Recommended: it takes the width, as the side panel
   does: nothing of the diagram is hidden, only narrowed, and the opened part is kept in view.
5. **Lists keep their links.** The owner's 2026-11-29 rule (a sessions table opens the session's page, never a
   transcript beside it) stays: a row opens its page; only a single cell (`did`, a field's value) opens over.
   Recommended: yes.
6. **Confirmations.** Recommended: none new; the one `window.confirm` moves onto the frame's `centre` when it is built,
   and no dialog ever asks the owner a decision (that is the Inbox).
7. **Which uses first.** Recommended: the resident's chat over Blocks and Dynamics (the ask), then the runs table's `did`
   cell (output, conditions); "why does it think this?" when story 14's G8 (`set by`) is on every field.
8. **The side panel as a dialog later.** Recommended: yes, once the frame exists: the side panel becomes the frame
   (`size: s`) drawing a part's head panels, so there is one thing at the right edge in one look.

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
| a table of items elsewhere (a projection's, the Query page's) | a field's value | **dialog**: that item page's `lineage`, `$row` bound | one panel, about one value; the table is the state |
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

*(Recorded here and in NOTES.md.)*

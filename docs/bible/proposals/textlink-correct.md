# Proposal: the owner corrects a link in the chat's margin (`correct:` on C18's notes)

> **Status: PROPOSED (2026-12-05)**, for the text links (research/textlink, round 9). By the Bible's 4.2 and 4.4: it
> needs a write a panel would call, so it stops here. What was tried, the recommendation (an option on C18 and one
> more action set, not a new component), two uses, the cost. Waiting for a reviewer who did not write it (section 6),
> then the owner (section 7). Nothing of the page is built; the event and how the linker reads it are
> (`ergostat/chatlink`, `corrections`).

The owner, 2026-12-05: *"I want the text messages to be associated somehow ... very difficult to determine if it's
accurate or not."* The chat's margin draws what each text refers to, inferred and in italic (C18 `notes`, **refers
to**). The owner is the one reader who can say a link is right or wrong; his word is the one link that is declared
(invariant 11), and the measure the linker most needs (research/textlink, source d: none yet).

## 1. What was tried

| Way | Would it do? | Why not, or what it needs |
|---|---|---|
| C18's notes as they are | draws each link, its item a link, how it was found | reads only: no way to say "not this" |
| **the events intake**, `POST /api/events` (push_api.py) | records any event, `ergostat.textlink.corrected` included | it admits whoever carries the state directory's token (`intake.token`), which the page does not hold and must not (any script on the page could then push any event); what it records says `source: push`, never the owner (the page's writes say who made them: `webaccess.acting`). It is for programs outside ergostat, not for the page |
| `POST /api/message`, `/api/remark` | the owner's words, recorded as his | a correction is not words to the work or a remark on a page: it is a verdict on one link, and it would be read back out of free text |
| C12 Decisions, `answer: inbox` | the owner's answers, as buttons | an Inbox entry is a decision waiting on the owner; nothing waits on a correction (the owner: no approvals; decisions are what he answers), and asking him to confirm links would fill the Inbox with questions he did not ask |
| the CLI, `ergostat event --add ergostat.textlink.corrected ...` | works today (README) | not on the page, where he reads the link |

A new component was not considered: the notes are C18's, and a correction is a small write on what it draws.

So: **an option on C18's notes, and one more action set** (the Bible's *Actions are not queries*: a configuration names
an action set, never a URL), as `send:` added `message` (transcript-send.md).

## 2. The action set `correct`

- `spec/dashboards.py` `ANSWERS` gains `correct`.
- The page posts `{set: correct, session, event, message | thinking, item, says: right | wrong}` to the page's own
  gated write (`do_POST`: the page's token, its origin, a public reader refused), a route of a few lines
  (`web/textlink_api.py`, or a branch of the generic `post`), which records one event:
  `ergostat.textlink.corrected`, item the session, data `{event, message | thinking, item, says}`, `by` the viewer
  (`acting(who)`). `says: undo` removes the viewer's latest correction of that text and item (an event too: the record
  is append-only; the latest wins, as now).
- Nothing else: no new store, no projection. The linker already reads these events (`chatlink.corrections`) and the
  margin's `refers` applies them: a link said wrong is not drawn, one said right is drawn as `refers to, you said`
  (upright: declared), confidence 1. A thinking's link is corrected by its index, as a message's is (built round 9).

## 3. The option

On C18 Transcript, `notes:` gains a form:

```yaml
draw:
  notes: {shown: true, correct: true}     # (the plain `notes: shown` stays as it is: no correction)
```

With `correct: true`, an inferred **refers to** note (only those: a link by id is exact, a frame is not a link) gains
two words of its own on hover or keyboard focus, `right · not this`, in the note's own small type, muted, no button
chrome (invariant 13: no chips, no pills). A correction redraws the note at once: said right, upright,
`refers to, you said`; said wrong, the line goes and `undo` stands in its place until the page is left. Mockup, at
1280, a message and its margin:

```
FIXER-AI, AI AGENT
This one is the same double-save problem as        issue/1  refers to, field
Ana's draft report, so I'm declining it as a        issue/4  refers to, cue      right · not this
duplicate.
▸ mcp__actions__decline issue/4                     issue/4  by id, its action
                                                      state  new → declined
```

After `right` on issue/4: `issue/4  refers to, you said`. After `not this` on issue/1: the line goes, `undo` in its
place. Adding a link the words did not give (select words, name an item) is **not** in this proposal: it needs an item
search in the margin, a larger thing; the CLI does it meanwhile (`says: right` on an item no method found).

## 4. Uses

1. **An agent's chat** (an AI block's page, *Its conversation*; the chat dialog): the owner reads a resident's words
   and the items the margin says they are about, and corrects the one he disagrees with.
2. **A session's own page** (`session/...`, C18 on `all | sessions | where id = $item | events | as log`): an observed
   Claude Code session's texts, linked to its files, test commands, todos and commits (round 9).
3. (Not a page:) the bench's source (d): the corrections, read from the record, scored apart from every other
   source, and the measure to calibrate each method's confidence on (research/textlink/README.md, *Next*).

## 5. Cost

- The page: an option read in `components/Transcript.tsx` `Notes` (two words and an undo per inferred note, the
  redraw), its declaration for the editor; no new `.tsx` file.
- The server: the `correct` action set and a route of about 30 lines; a test that the event is recorded as the
  viewer's and that a public reader is refused.
- Tests: a browser test (right, not this, undo; the note redrawn; the event in the record); `test_chatlink.py`
  already checks what the linker does with the events (a message's and a thinking's).

## 6. Review

(Waiting: a reviewer who did not write it, against sections 2 and 3.)

## 7. The owner's decision

(Waiting.)

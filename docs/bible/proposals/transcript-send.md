# Proposal: a message box on the conversation (`send:` on C18 and C7)

> **Status: PROPOSED (2026-12-04)**, for story 13 ([a chat with a resident agent](../../stories/13-a-chat-with-a-resident-agent.md)).
> By the Bible's 4.4: what was tried, the recommendation (an option and an action set, not a new component), two
> uses, the cost. Waiting for a reviewer who did not write it (section 6), then the owner (section 7).
>
> **Built minimal (2026-12-04, at the coordinator's word for the owner, who asked for the chat):** `send:` on C18 only
> (`components/Transcript.tsx` `SendBox`; checked by spec/dashboards.py `_send_problem`), posting to `POST
> /api/message` directly (the box under the conversation, a chat: section 3a) rather than through a named action set (`ANSWERS` is unchanged: `answer:` stays the
> buttons'). The word it is about is one its query reads (the page's words reach a panel through its query). Not
> built: `send` on C7 (use 2). Tests: tests/test_react_block_chat.py.

The owner, 2026-12-04: *"It would be extra amazing if I could open a chat interface by clicking on an AI agent
controller node in a control diagram."* A chat is two things: the conversation so far, and a place to say the next
thing. The Bible draws the first (C18 Transcript); nothing in it writes the second.

## 1. What was tried

| Component | Would it do? | Why not, or what it needs |
|---|---|---|
| C18 Transcript | draws the conversation: user and assistant turns, tool calls one line each, a margin a turn, a live tail | it only reads; it has no input. **An option** (`send:`) adds one: this proposal |
| C12 Decisions | writes, through an action set (`answer: inbox`), with buttons and their `input` | its rows are decisions waiting on the owner; a chat is not a decision, and the owner's words are free text, not a verb |
| C1 Table, an `actions` cell | writes a row's verbs | the same: verbs, not text; and a table is not a conversation |
| C8 Document | draws text | reads only |
| C7 Log | draws an item's events, live | reads only; the same option fits it (use 2) |
| the Query page's box, the page drafter's question box | text inputs | page code, not components: neither a panel nor configurable, and neither posts to the work |

A new component (a "C19 Chat": a transcript and a box) was considered and is **not** recommended: it would draw turns
again, twice the code of C18 for the same shape (S10, *transcript* profile), and two ways to show a session. A
stand-alone "message box" component (an input alone, its conversation in another panel) was considered too: it
separates what you say from where its answer appears, so a reader cannot see a sent message land; and it is a
component whose data is no shape (it draws nothing it was given).

So: **an option on the components that already draw the conversation, and one more action set.** The Bible's 4.2
calls a new option ordinary reviewed code; it is written up here because it is the first option that makes a
reading component write, and because it adds an action set (the fixed list in the server).

## 2. The action set `message`

The Bible's *Actions are not queries*: a configuration names an action set, never a URL. `message` is one of the
writes ergostat already has: `POST /api/message` (`ergostat/web/messages_api.py`; SPEC §12h), which records the
owner's words verbatim as an `ergostat.message` item, routes it to the work it is about, and delivers it: to a running
Claude Code session as its next turn, to a block's next run as context, or as a follow-up on finished work. The
message is then an object with a page, a history and a query (CLAUDE.md, *The page*), measured as every message is
(`ergostat.messages.*`).

- `spec/dashboards.py` `ANSWERS` gains `message` (beside `inbox` and `control`).
- The component posts `{set: message, about: ABOUT, text: TEXT}`; the server writes `{text, about}` to the message
  route, `via: page`, `by` the viewer. `about` is a part (`block.integrator`) or an item (`review/2041`), from the
  option (below), never typed by the viewer.
- A public reader is refused, as every write is.

## 3. The option

On **C18 Transcript** and **C7 Log**:

```yaml
draw:
  send:
    about: agent          # what the message is about: a page's word (agent: block.NAME; item: the item; session: the
                          # session's block), or a column of the answer's head; required
    placeholder: "Say something to {agent}"   # the box's grey words, a template of the page's words (none: "Say something")
    when: running         # running (none): the box only while the session runs, else a line saying why not
                          # ("Its session ended 14:03: a message now goes to its next run"); always: the box always
```

What it draws, in the textbook look (invariant 13):

- Under the conversation (always: `send:` makes the transcript a chat, oldest first, section 3a): one box the
  conversation's full width, aligned with it: a hairline frame (the control border token, the page's background, no
  fill or shadow) holding a borderless textarea of two lines that grows with the words to eight, then scrolls; inside
  the frame under the words, at the left "⌘↵ sends" in grey, at the right a plain **Send** (disabled while the box is
  empty). Enter is a new line; Cmd or Ctrl+Enter sends. The accent colour only for focus: the whole frame takes it
  while the textarea has focus. In a preview the frame is dashed on the chrome, the textarea off, and the grey words
  say "Sending is off in a preview." (built 2026-12-04, the owner: "I wish the textbox looked better").
- On send: the box empties and keeps focus; one grey line under it says what the write answered ("Sent: waiting for
  its next turn, 1 ahead of it", "Sent: routed to pr/212's run", from the route's answer); the panel asks its query
  again, and so does any panel of the page whose query reads the same block's `queue` or messages, so the message is
  seen landing (first waiting, then a turn). On a refusal, the server's words under the box, the text kept.
- No bubbles, no avatars, no colours by role: the message, once delivered, is a turn like any other, its role the word
  in the left column (`who: {user: you}`).
- Nothing else of C18 or C7 changes; without `send`, neither draws a box.

Its options are declared in `DRAW` for the editor (`send: {about, placeholder, when}`), and `check` refuses a `send`
whose `about` names a word the page does not have (as a query's `$WORD` is refused).

## 3a. With `send:`, the transcript is a chat (approved and built 2026-12-04, with [dialogs.md](dialogs.md))

The owner, 2026-12-04: *"I would rather see a chat interface as a fixed-height box and a send message thing at the
bottom. It will be better in a dialog."* The same shape and rendering with a different scroll and box placement: an
option, turned on by `send:` (dialogs.md section 6 has it in full, and the dialogs review's issue 6):

- oldest at the top, newest at the bottom; `check` refuses `order: newest` with `send:` (undoing 3905a107e's
  newest-first with the box above, on the agent page's `chat`);
- a fixed-height scroll box (`height:`, 560 by default on a page; the sheet's height in a dialog; `fit` ignored), the box
  pinned under it, outside the scroller;
- opened at the newest; follows new turns only while within 48 px of the bottom, else one line "N new turns ↓" jumps
  there; the *Follow* control goes; following measures the scroll box, not the window;
- a second query, `queue` (story 13's G4), its owner's messages still waiting drawn grey after the last turn, "waiting
  for its next turn · 1 ahead of it", until each is a turn (a sent message lands there at once);
- a resident's harness prompt folded to one line ("woken by 2 events · your message"), the batch a click away;
- a resident's reply drawn as what it says, not as its JSON lines (the owner, 2026-12-04: "I don't want to read
  JSON"; read on the server by the wrapper's own reader, `ergostat/resident/protocol.py`, into each message's
  `reply`): its words under the agent's name; an `answer` its words, as the reply to the owner's message it names
  ("answering your ..." when that message was in an earlier turn); a `status` one line (the item a link, done, now
  its state / waiting on whom / declined, what it says, and the verdict of the claim it became as a word: verified in
  ink, unchecked or checking grey, contradicted red with the word); an `ask` the question it put; a line that does not
  read stays in the words as written; the lines themselves a click away under each reply ("show raw", opened by
  Expand all);
- Escape in a non-empty box blurs it first; one polite live region says "N new turns below";
- inert in the panel editor's preview ("sends when on the page"): today a word typed there is sent.

*Built* (2026-12-04; the owner approved dialogs.md with every question as recommended): as above, `height` a draw
option (160 to 2000 px), the agent page's `chat` panel with its two queries; the preview's box says "Sending is off in
a preview." (99c96bf12). The box sits under the conversation always now (the rule "above it when newest first" is
gone).

## 4. Two uses

1. **A resident's conversation** (story 13, its mockup 2's box C): the agent page's *Its conversation*,
   `all | where kind = block and name = $agent and resident | sessions | sort -started | first 1 | events | as
   transcript`, `send: {about: agent}`. A message waits in the resident's queue (*Waiting for its next turn*) and
   is then its next turn.
2. **An item's work** (story 4, its work log): an item's page whose work is in flight (a review a session is running
   on), a Log of its events, `send: {about: item, when: always}`: "use the other config file" reaches the run working
   on it now, or is a follow-up when it is finished, as `ergostat message --about ITEM` does today from the terminal.

A third, later: a session's own page (`send: {about: session}`), while that session runs.

## 5. What it replaces, and its cost

- **Replaces:** `ergostat message TEXT --about X` typed in a terminal beside the page; nothing on the page today.
- **Code:** the box (a small shared piece used by `Transcript.tsx` and the Log, about 80 lines, under the panel kinds,
  not a new file under `components/`), `message` in `ANSWERS` and the answer route's one branch, `send` in `DRAW` and
  `DRAW_OFFERS`, the template check of `placeholder`. No new endpoint: `POST /api/message` exists.
- **Tests:** a unit test of the action set (a message recorded about the part, refused for a public reader); a browser
  test with the fake AI (story 13: open the chat from a diagram node, send, see it waiting, then as a turn); `check`
  refusing an unknown `about`; the editor's form offering `send`.

## 6. Review

*(A reviewer who did not write this: approve, reject, or "an option on C-N instead", with the reasons.)*

## 7. The owner's decision

*(Recorded here and in NOTES.md.)*

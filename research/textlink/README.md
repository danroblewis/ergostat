# Which items a session's words are about (text links)

The owner, 2026-12-05: *"Associating the tool calls was the easy part ... The control happens in the generated text
... I want the text messages to be associated somehow ... Even me, reading the generated text of an ai agent, I have
trouble understanding which items a message is talking about. I want that ... That is the hard part that we must try
to do, and iterate on to get it to be more accurate, which is very difficult to determine if it's accurate or not."*

This is that work: a linker that says, for each text of an AI agent's session (the assistant's words, its thinking,
the owner's messages), which materialization items it refers to, how that was found, and how sure it is; and a bench that
measures how often it is right, from several sources of truth reported apart. Every link is inferred, never exact
(invariant 11); the owner's own correction is the one link that is declared.

## What is built

- **`ergostat/chatlink/`** (standard library only):
  - `link_texts(evs, Index(items))`: each text's links, `{item, method, confidence, span, spans, methods}`; `span` the
    characters `[start, end)` where it is said (none when the whole text is about it, as a call's intent is).
  - `refers(p, evs)`: the contract the transcript's margin reads (p-chatobj's `chatnotes.referred`, commit 55cd45e4c
    on its branch): `{event id: [{item, method, confidence, message, span, methods}]}`, links at 0.5 or more; a
    thinking's links say `thinking: n` and `message: -1`. A resident's turn prompt lists its items by id itself, so
    for a prompt only what the owner's message lines in it refer to is given.
  - `corrections(p, evs)`: the owner's corrections, events `ergostat.textlink.corrected` about the session (source d,
    below); `refers` applies them (a link said wrong is not given; one said right is given as `method: owner`).
  - `objects.py` (round 9): what a Claude Code session's calls were on, as claude_objects.py names it (a Read, Edit or
    Write call's file, a Bash call's test command, the todos a TodoWrite moved, the commit a `git commit` made), so a
    real session's calls have items as a resident's `mcp__actions__` calls do.
  - `ai.py`: the narrow-AI linker (haiku), one method among the others: its prompt and how its answer is read; the model is started by the bench (`bench/ai_run.py`), never by ergostat, which spends only through its budget.
- **`tests/resident_fake_claude.py`**: a rule's `say` is what the stand-in writes just before that call, a text of its
  own as Claude Code writes them (`{item}`, `{field.NAME}` filled in).
- **`tests/test_chatlink.py`**: each method on small texts, the contract, the owner's correction, and a resident's
  session with the stand-in saying what it is about to do in its own words.
- **This folder**: the bench (`bench/`), its data and labels, and the rounds below. `bench/cc.py` reads a Claude Code
  transcript as ergostat records it (its lines as `claude.*` events, its calls' objects as items).

## How the owner sees it

In any session's chat (an agent's page, *Its conversation*), beside each text, in the margin: `issue/1  refers to,
field`, in italic (inferred), the item a link. It needs p-chatobj's margin (`chatnotes.referred`, which calls
`chatlink.refers`). With no AI spent, the resident-agent example with a stand-in that talks before each call:

```sh
cp -R /path/to/ergostat/examples/resident-agent /tmp/pair && cd /tmp/pair
victoria-metrics -storageDataPath=/tmp/pair-vm -httpListenAddr=127.0.0.1:18441 &
export ERGOSTAT_HOME=/tmp/pair-home ERGOSTAT_METRICS_URL=http://127.0.0.1:18441
ERGOSTAT_CLAUDE="python3 /path/to/ergostat/tests/resident_fake_claude.py" \
  FAKE_RULES=/path/to/ergostat/research/textlink/bench/standin-refs.json \
  CLAUDE_CONFIG_DIR=/tmp/pair-claude uv run --project /path/to/ergostat ergostat run --foreground --port 18797
```

Open http://127.0.0.1:18797/agents/triage after a minute: "This one is the same double-save problem as Ana's draft
report, so I'm declining it as a duplicate." has `issue/1  refers to, field` (Ana's report) and `issue/4  refers to,
cue` (the call that follows) beside it, above the call's own `issue/4  by id, its action`.

## The methods

Cheapest first; each says its name on every link it makes, and the margin says it ("refers to, field").

| method | what it reads | confidence |
|---|---|---|
| `id` | the item's id written out (`issue/3`, `Issue/3` at a sentence's start) | 0.97 |
| `alias` | a short form: `issue 3`, `bug #3`, `#3` (one item's in play), a goal's name (`bugs-fixed`), a file's name | 0.6 to 0.9 |
| `protocol` | a resident's protocol line naming it (`{"status": {"item": ...}}`) | 0.95 |
| `name` | its title or name said again, word for word or in other words: stems (a 6-letter truncation stemmer, a few synonyms), each word weighed by its rarity among the items, per clause; two items said alike both lose unless one is in play; an item whose words are a subset of another's said more fully is explained away; "the two date problems" names the two in play | 0.2 to 0.9 |
| `field` | a short field's whole value (a customer, an author, a table: "Ana's report", "the one from cleo"); "the blocked one" (one item in that state in the prompt) | 0.6 to 0.9 |
| `coref` | a pronoun or a description ("it", "this one", "the second one", "both") meaning the item last talked of, or the next one waiting when a call follows; across turns, "the one I had to decline earlier", "the ticket I handled last turn" | 0.3 to 0.6 |
| `cue` | the text written just before a tool call states the call's intent: the call's items (an argument that is an id; what it acted on) | 0.5 to 0.7 |
| `prior` | a call follows and the turn's prompt gave one item | 0.4 to 0.5 |
| `learned` | the words this session used just before a call on the item, said again | 0.55 |
| `ai` | haiku, given the texts and the items in play, says which each refers to (bench only) | 0.7 |

Combined by noisy-OR; shown at 0.5 or more, six a text at most. What it never reads as a name: ergostat's own items
whose words echo the session's (a claim is made of the very words of its status line; runs, actions, asks), long
free-text fields (a result, a reason), numbers alone, the session's own tool names ("fix", "backfill"), and a message's
words except when the text points at the owner ("as you asked", "your question").

## The bench

`bench/board.py` prints the scoreboard; `bench/score.py FILE... --cases N` scores sets and prints wrong texts;
`bench/why.py FILE EVENT` says why a text got its links. Every set is a JSON list of sessions: `items` (id, kind, state,
fields, name, first), `events` (the transcript's `claude.*` events, as the record has them) and `labels`
(`"EVENT/messages|thinking/N": {items, doubtful}`; a prompt's `owner`: the owner's message and the items it means).

Sources of truth, each scored apart:

- **(a) natural labels**: an assistant text written just before a tool call whose item is known by id (an argument
  that is an id). The text is linked with that call hidden (no cue; the calls before it still known), and the call's
  item is the truth: recall and top-1. Free and plentiful where agents talk before acting; precision cannot be read
  from it (the text may be about other items too).
- **(b) synthetic, mine** (`bench/synth.py`): a resident's turns over a made-up queue, every way of referring planted
  (id, short id, title, a hand-written paraphrase per item, a field, a pronoun, an ordinal, several in one text, an
  item mentioned and not acted on, texts about none). Tuned on: optimistic by construction. The *hard family*
  (`--hard`, round 2) adds what the first never did: an item by its state, across turns, by words sharing none with its
  title (world knowledge: "the TLS renewal" for a certificate alert), and texts using an item's words about no item.
- **(b2) independent** (`bench/data/indep/`, converted by `bench/indep.py`): six conversations written by another
  agent from a brief that showed none of the linker's methods (bug tracker, support desk, code review, docs, on-call,
  pipeline; 120 texts; doubtful references marked; `bench/data/indep/gen.py` is the script it wrote them with, by
  hand). Its brief, in full, asked for "the way a capable assistant really writes while working", references "by id,
  often by a description or paraphrase, pronouns, ordinals, several items in one message, items mentioned in passing
  without being worked on, and some messages about no item", loose operator messages, and the labels; it named no
  method, synonym or threshold of the linker. Split: c1-c3 dev (its wrong texts may be read), c4-c6 held out
  (read only through the board). This is what measures the overfit.
- **(c) live**: the examples run with real Claude Code (resident-agent with haiku and with sonnet, resident-desk with
  sonnet, query-companion with haiku and sonnet), each under $0.25, labelled by hand (`bench/labels/hand.json`, each
  text read whole; aggregates such as "the five bugs waiting on the fixer" marked doubtful; a note on each judgement
  call). Two prompt styles: the examples' own (their protocol: a status line per item, by id, so the text is id-heavy
  by construction), and a prose style (`PROMPT_APPEND`: "before each action, say in a sentence or two what you are
  about to do and why ... talk about the reports by what they are about"). Runs agent1, agent2, desk1, qc1 were looked
  at while tuning; agent3, desk2 (protocol) and agent4, desk3 (prose) were labelled before the linker was run on them
  and are held out.
- **(c2) live Claude Code coding** (round 9): real Claude Code (`claude -p`, sonnet and haiku) in four small
  repositories made for it, each run under $0.25, the transcript read as ergostat records it (`bench/cc.py`: the items
  are the objects its calls were on), labelled by hand (`bench/labels/cc-live.json`) before the linker ran: cc1-cc4
  held out, d1-d2 dev. Only the messages are kept (`claude.*` events; the transcript's other lines, its system
  reminders, and the folders' names left out).
- **(d) the owner's corrections**: none yet (see *The owner's correction*, below).

The hard subsets, reported apart in `score.py` (counts are (text, item) pairs unless said): **unnamed** (items the
text does not say by id or key: the paraphrases, pronouns, descriptions), **not-acted** (items no call of the turn
names: mentioned in passing), **several** (texts of two or more items), **owner-unnamed** (the owner's messages),
**about-none** (texts about no item: false links a text, so it can pass 1).

## Scoreboard

Threshold 0.5. P and R over (text, item) pairs; doubtful items are neither hits nor misses. `held` sets were not
looked at while tuning.

After round 9 (the linker as pushed; `python3 bench/board.py`, `--ai`, `--ai-only`). Round 8's board is in its
section's commit (e62745092); what moved is said in round 9 below.

```
set                                held | texts     P     R | unnamed n     P     R | owner n     R | nat n     R  top1 | none n false
synthetic (mine)                        |   308  0.99  0.99 |       146  0.98  0.97 |      28  0.86 |   180  0.93  0.86 |     36  0.00
synthetic (mine), seed 2           yes  |   312  0.99  0.99 |       144  0.98  0.98 |      24  0.92 |   182  0.97  0.93 |     33  0.00
hard synthetic (mine)                   |   447  0.90  0.89 |       358  0.90  0.89 |       0     - |   298  0.77  0.77 |    149  0.07
hard synthetic (mine), seed 12     yes  |   467  0.91  0.87 |       387  0.91  0.87 |       0     - |   315  0.73  0.73 |    152  0.03
independent c1-c3                       |    61  0.94  0.80 |        73  0.94  0.79 |       6  0.67 |    34  0.85  0.82 |      5  0.20
independent c4-c6                  yes  |    59  0.89  0.80 |        84  0.89  0.80 |       7  0.43 |    30  0.87  0.87 |      4  0.00
independent coding k1-k3                |    72  0.60  0.61 |       102  0.60  0.61 |       4  0.25 |    45  0.07  0.07 |      3  0.67
independent coding k4-k6           yes  |    76  0.56  0.58 |       114  0.56  0.58 |       5  0.20 |    54  0.11  0.07 |      5  1.00
live: protocol prompt                   |    40  1.00  0.99 |         9  1.00  0.89 |       7  1.00 |     1  1.00  1.00 |      0  0.00
live: protocol prompt              yes  |    23  1.00  1.00 |         1  1.00  1.00 |       5  0.60 |     1  1.00  1.00 |      0  0.00
live: prose prompt (round 2)       yes  |    37  0.99  0.98 |        26  0.96  0.92 |       5  0.80 |    10  1.00  0.80 |      0  0.00
live: prose prompt (round 4)       yes  |    22  0.97  1.00 |        13  0.87  1.00 |       3  0.67 |     7  1.00  0.71 |      0  0.00
live: Claude Code coding (round 9)      |     9  0.71  0.83 |        18  0.71  0.83 |       3  1.00 |     3  0.33  0.33 |      1  0.00
live: Claude Code coding (round 9) yes  |    19  0.69  0.64 |        55  0.69  0.64 |       6  0.67 |     2  0.00  0.00 |      1  0.00
live: Claude Code coding (round 10) yes  |    11  0.60  0.63 |        19  0.60  0.63 |       1  1.00 |     2  0.00  0.00 |      3  1.67
live coding, Bash files as items        |     9  0.76  0.70 |        27  0.76  0.70 |       3  0.67 |     1  0.00  0.00 |      0  0.00
live coding, Bash files as items   yes  |    30  0.71  0.63 |       110  0.71  0.63 |      12  0.58 |     3  0.00  0.00 |      1  3.00
```

With the narrow-AI linker (`--ai`; its links at 0.8; since round 9 a link only the word methods found, in a text the AI
was asked about and did not give, at 0.6 of its confidence: `ai.DOUBTED`, chosen on the dev rows):

```
set                                held | texts     P     R | unnamed n     P     R | owner n     R | nat n     R  top1 | none n false
synthetic (mine)                        |   308  0.99  0.99 |       146  0.98  0.97 |      28  0.89 |   180  0.93  0.86 |     36  0.00
synthetic (mine), seed 2           yes  |   312  0.95  1.00 |       144  0.86  0.99 |      24  0.92 |   182  0.87  0.82 |     33  0.00
hard synthetic (mine)                   |   447  0.87  0.86 |       358  0.87  0.86 |       0     - |   298  0.78  0.76 |    149  0.11
hard synthetic (mine), seed 12     yes  |   467  0.86  0.83 |       387  0.86  0.83 |       0     - |   315  0.82  0.79 |    152  0.11
independent c1-c3                       |    61  0.90  0.96 |        73  0.90  0.96 |       6  0.67 |    34  1.00  0.94 |      5  0.20
independent c4-c6                  yes  |    59  0.86  0.99 |        84  0.86  0.99 |       7  0.86 |    30  1.00  1.00 |      4  0.50
independent coding k1-k3                |    72  0.61  0.85 |       102  0.61  0.85 |       4  0.50 |    45  0.71  0.56 |      3  2.00
independent coding k4-k6           yes  |    76  0.59  0.83 |       114  0.59  0.83 |       5  0.40 |    54  0.61  0.41 |      5  2.20
live: protocol prompt                   |    40  1.00  1.00 |         9  1.00  1.00 |       7  1.00 |     1  1.00  1.00 |      0  0.00
live: protocol prompt              yes  |    23  1.00  1.00 |         1  1.00  1.00 |       5  1.00 |     1  1.00  1.00 |      0  0.00
live: prose prompt (round 2)       yes  |    37  1.00  1.00 |        26  1.00  1.00 |       5  1.00 |    10  1.00  0.80 |      0  0.00
live: prose prompt (round 4)       yes  |    22  1.00  1.00 |        13  1.00  1.00 |       3  0.67 |     7  1.00  0.86 |      0  0.00
live: Claude Code coding (round 9)      |     9  0.78  1.00 |        18  0.78  1.00 |       3  1.00 |     3  1.00  0.33 |      1  0.00
live: Claude Code coding (round 9) yes  |    19  0.75  0.91 |        55  0.75  0.91 |       6  0.67 |     2  0.50  0.00 |      1  1.00
live: Claude Code coding (round 10) yes  |    11  0.70  0.74 |        19  0.70  0.74 |       1  1.00 |     2  1.00  0.50 |      3  1.00
live coding, Bash files as items        |     9  0.75  0.89 |        27  0.75  0.89 |       3  0.67 |     1  1.00  1.00 |      0  0.00
live coding, Bash files as items   yes  |    30  0.78  0.93 |       110  0.78  0.93 |      12  0.58 |     3  0.67  0.00 |      1  4.00
```

The narrow-AI linker alone (`--ai-only`):

```
set                                held | texts     P     R | unnamed n     P     R | owner n     R | nat n     R  top1 | none n false
synthetic (mine)                        |   308     -  0.00 |       146     -  0.00 |      28  0.75 |   180  0.00  0.00 |     36  0.00
synthetic (mine), seed 2           yes  |   312  0.94  0.83 |       144  0.81  0.67 |      24  0.71 |   182  0.73  0.63 |     33  0.00
hard synthetic (mine)                   |   447  0.80  0.49 |       358  0.80  0.49 |       0     - |   298  0.55  0.55 |    149  0.11
hard synthetic (mine), seed 12     yes  |   467  0.79  0.50 |       387  0.79  0.50 |       0     - |   315  0.60  0.60 |    152  0.11
independent c1-c3                       |    61  0.91  0.96 |        73  0.91  0.96 |       6  0.33 |    34  1.00  0.97 |      5  0.20
independent c4-c6                  yes  |    59  0.86  0.99 |        84  0.86  0.99 |       7  0.86 |    30  1.00  0.97 |      4  0.50
independent coding k1-k3                |    72  0.64  0.78 |       102  0.64  0.77 |       4  0.50 |    45  0.71  0.58 |      3  2.00
independent coding k4-k6           yes  |    76  0.64  0.74 |       114  0.64  0.74 |       5  0.40 |    54  0.61  0.43 |      5  1.60
live: protocol prompt                   |    40  1.00  0.64 |         9  1.00  0.78 |       7  1.00 |     1  1.00  1.00 |      0  0.00
live: protocol prompt              yes  |    23  1.00  0.96 |         1     -  0.00 |       5  1.00 |     1  1.00  1.00 |      0  0.00
live: prose prompt (round 2)       yes  |    37  1.00  0.88 |        26  1.00  1.00 |       5  1.00 |    10  1.00  0.90 |      0  0.00
live: prose prompt (round 4)       yes  |    22  1.00  0.91 |        13  1.00  1.00 |       3  0.67 |     7  1.00  1.00 |      0  0.00
live: Claude Code coding (round 9)      |     9  1.00  0.94 |        18  1.00  0.94 |       3  0.00 |     3  1.00  0.33 |      1  0.00
live: Claude Code coding (round 9) yes  |    19  0.87  0.84 |        55  0.87  0.84 |       6  0.00 |     2  0.50  0.00 |      1  1.00
live: Claude Code coding (round 10) yes  |    11  0.93  0.68 |        19  0.93  0.68 |       1  0.00 |     2  1.00  1.00 |      3  0.00
live coding, Bash files as items        |     9  0.89  0.89 |        27  0.89  0.89 |       3  0.00 |     1  1.00  1.00 |      0  0.00
live coding, Bash files as items   yes  |    30  0.91  0.80 |       110  0.91  0.80 |      12  0.00 |     3  0.67  0.33 |      1  1.00
```

## Rounds

### Round 0: a first linker, scored on my own synthetic sessions

`id`, `alias`, `protocol`, `name` (word overlap weighed by rarity), `coref` (last item talked of), `cue`, `prior`.
On the first synthetic set (25 sessions, 308 assistant texts): P 0.92, R 0.95; natural labels R 0.78, top-1 0.72. The
misses were the ones to expect: a pronoun taken to mean the item of the text before (already handled: its call made),
`this` in "this turn" read as a pronoun, the numbers of ids read as title words ("#10" and "10 MB"), "unlike #4" not
read as `#4`. Fixed: a call made ends what the text before it was about; bare `this`/`that` only before a verb or a
stop; ids and short forms blanked before names are read; aliases read by overlapping scans.

### Round 1: live sessions, and the echo

The first live runs (resident-agent with haiku and sonnet, resident-desk, query-companion) scored P 0.86 R 1.00 at
first, and every false link was an *echo*: ergostat's own items made of the session's own words. A claim is made from
its status line, word for word, so the claim "matched" the line better than the issue it is about; a run's output, an
action's arguments, a message the agent answers, all say the session's words back. Fixed: ergostat's own kinds whose
words echo the session are named by id only; long free-text fields (a reason, a result) are not words that name an
item; a message's words count only when the text points at the owner; a goal by its name as written (`bugs-fixed`),
never by "fixed ... bug"; an item that did not exist yet when the text was written is not meant. Also: words compared
per clause, not per sentence ("before you fix the paste crash, check whether the frozen editor report is the same":
two items, not one explaining the other away), a truncation stemmer (paste, pasting, pasted), freeze not a synonym of
crash (the agent itself said "freeze vs crash"). One label was mine and wrong: "The bugs-fixed goal reads 4.0" is
about the goal, and I had not labelled it.

### Round 2: hard subsets, an independent set, held-out live runs

What was asked (the coordinator, after round 1's interim): report the natural labels; score the hard subset apart;
measure the overfit with a set written by someone who did not see the methods; run the live sessions with a prompt
that does not force ids.

- The **independent set** was the honest number: P 0.85 R 0.77 on first contact (all 120 texts, untuned), against
  0.99/0.99 on my own generator. Its writer almost never used ids (the `id` method alone finds 1% of its links).
- The **hard family** of my generator: P 0.92 R 0.88; natural R 0.65 at first. Added: an item by its state in the
  prompt ("the blocked one"); references across turns by the verb of an earlier call ("the one I had to decline
  earlier") or by the turn ("the ticket I handled last turn"); "the two date problems" (the two items in play its
  words name); a prompt's list is never what a pronoun means; one bare word names an item only in a phrase that names
  a thing ("the billing one", "Ana's bug").
- A change the held-out set caught: capping every one-word match at 0.45 unless a naming phrase surrounds it (to stop
  "Dates are always tricky" linking the date picker bug) left dev unchanged and dropped the held-out independent recall
  from 0.77 to 0.57. Reverted; the test now asks for a text with no item's word in it.
- The **prose prompt** live runs are the first live texts with real paraphrase: "Ana's report", "the draft-saving
  bug", "Both new reports ... the calendar one ... the PDF one", "Jon's report ... the December month bug Cleo
  reported", "the annual plan ticket", "Otto's reply ... the magic link". Held out: P 0.99 R 0.98 per message
  (status lines included), unnamed pairs P 0.96 R 0.92, natural labels (the text before a call, the call hidden)
  R 1.00 top-1 0.80 (10 texts).

### Round 3: the narrow-AI linker, as one method

`ergostat/chatlink/ai.py`: haiku is given a session's texts (40 a call, the calls hidden) and the items in play (each
id with its name: the turns' lists, the calls before, what any method found at any confidence), and answers the ids
each text refers to. Its answers are kept (`bench/data/ai/`), so the board is read again for nothing.

- **Alone** it reads what the word methods cannot: the independent held-out set R 0.99 (the methods 0.76), with P
  0.86. It is weak where the context is not in the words: my hard synthetic set R 0.50 (states, earlier turns, calls
  it is not shown), and it never sees the owner's messages (owner R 0.00 alone).
- **Combined** (noisy-OR, its links at 0.6 then, 0.8 after round 4): independent held out P 0.84 R 0.99 (from 0.89/0.76), prose live held out
  R 1.00 (from 0.98), natural labels top-1 1.00 on the independent set. It costs precision: about one false link in six
  of its own, and more texts about no item get a link (2 of 4 on the independent held-out set).
- **Cost**: $0.30 for the first 13 sets, about $0.004 a session of 20 texts; 4 to 20 s a call. The page never runs it: a
  method to run once per finished session, kept as events, is the next step if the owner wants it (below).

**Real Claude Code transcripts, as numbers only** (`bench/realstats.py`: nothing of a transcript printed or kept).
Of the owner's 300 most recent top-level transcripts, 5 had calls on files; their 2,652 assistant texts hold 102
written just before a call on one file. With the call hidden, the linker names that file in 2% of them (2, by its
file name). Before a Read or an Edit the agent rarely names the file in its words ("Let me look at how the answer is
built"); the call says it. So on Claude Code's own sessions the `cue` carries the text before a call, and the words
alone are no evidence of which file; what they refer to across calls is untested here (no labels can be read).

The linker was also made fast enough for a long session: its context read once (bisection, not a scan per text), and
stems cached: a 2,000-text session in about 1 s.

Also: a field whose value sorts items (topic, severity, state, size) never names one ("Tests pass" is not the change
whose topic is tests); "not a dup of the first" reads the first item listed.

### Round 4: confidences that mean what they say, the AI on the owner's messages, a fresh live run

- **Calibration** (dev sets, every link of every method, doubtful items left out): `cue` links were right 535 times
  in 535 at 0.7, `field` 121 in 121 at 0.6 to 0.9, the AI's 460 in 512 at 0.6; `name` at 0.5 half the time, at 0.6
  nine in ten; `coref` at 0.6 eight in ten, at 0.3 to 0.4 four in ten. So `cue` is now 0.85 (0.75 beside an item said
  outright), `field` 0.85 (0.75 for an item not in play), the AI's 0.8. What is shown is the same (all were above 0.5);
  what the margin says of each is now near how often it is right. `name` and `coref` were left as they were.
- **The owner's messages to the AI**: the prompt's owner lines are asked about as texts of their own (`ai.owners`),
  their links placed on the message's words. Owner recall with the AI: independent held out 0.43 to 0.86, live prose
  0.80 to 1.00.
- **A fresh live run, held out** (agent5: resident-agent, sonnet, the prose prompt, a new scenario of nine reports
  written for it: photo rotation twice, notifications twice, two Firefox bugs, a feature request): labelled before the
  linker ran. Word methods: per message P 1.00 R 1.00, unnamed pairs 13 of 13 with none false, natural labels R 1.00
  top-1 0.71 (7), owner 2 of 3 ("the two photo rotation reports" gives one of the two: "rotation" is said by one
  title, the other is "upside down").
- AI spend this round: $0.11 (the owner lines of every set, agent5).

### Round 5: the AI given the turn's context

`ai.link(..., context=True)`, now the default: before each turn's texts, a line with the turn's queue (each item's
state as the prompt gave it) and what the earlier turns' calls did (`decline issue/2`, never this turn's calls, which
a natural label hides). Its answers are kept apart (`bench/data/ai5/`, `board.py --ai-only --ai-dir ai5`), on the
dev sets only ($0.12):

| AI alone | hard synthetic P / R | independent c1-c3 P / R | prose live (round 2) P / R |
|---|---|---|---|
| without context (round 3) | 0.80 / 0.49 | 0.91 / 0.96 | 1.00 / 0.88 |
| with context | 0.88 / 0.42 | 0.94 / 1.00 | 1.00 / 0.88 |

More precise everywhere, and the independent set's recall reached 1.00; on my hard set, whose references are by
state and by earlier turns, it found fewer, not more. Kept as the default for its precision; the board's AI rows are
still round 4's answers (without context).

### Round 6: a coding assistant's sessions, the regime closest to Claude Code's

A second independent set (`bench/data/indep2/`, written by another agent from the same kind of brief, no method
shown; its script `gen.py`): six sessions of a coding assistant in made-up repositories (a shop backend, a CLI tool, a
mobile app, a data library, a game server, a docs site), whose items are files (`file/src/cart/totals.py`), tests,
the assistant's todos and the issue or pull request worked on; 148 texts, a third of them about two or more items.
k1-k3 dev, k4-k6 held out. On first contact, untuned: P 0.55 R 0.50 held out, natural labels R 0.06; the AI alone
P 0.64 R 0.74; both P 0.56 R 0.83. This is the hard regime, and it agrees with the real transcripts' numbers above:
before a Read or an Edit the words say "the cart module", "the failing rounding test", "that helper", or nothing at
all; the file is in the call.

Changed: a file's item (no name of its own) is named by its path's words (`src / cart / totals.py`); a todo is the
agent's own words (like a message: named only by most of its words), which removed most false links to todos
(held-out P 0.56 to 0.61, R 0.52 to 0.49). Tried and dropped: "a text that names nothing is about the last call's item"
(coding dev R +0.01; on every other set it linked texts about nothing, the hard set's false rate 0.07 to 0.74).

What is left: 26 of the dev set's 51 missed (text, item) pairs are files, 14 tests: "It fails: expected 29.97, got
29.98" is about the test just run and the issue; the labeller counts both, the words name neither.

### Round 7: the coding regime, continued

The coordinator: make the coding sessions and the real transcripts' 2% the focus. Two changes, from the coding dev
set's misses:

- After a call, "it" means what the call was on ("It fails: expected 29.97", "Running it three more times"), not
  the item talked of before it: the item just acted on is what the next text's pronoun picks up.
- A text written straight after a call, saying how it came out ("Both pass now.", "Fails one in three.", "Stable over
  ten runs now." are of this kind), with no item of its own said, is about what was just run (`cue`, 0.55).

Coding held out: P 0.61 to 0.62, R 0.49 to 0.53; every other set as before (independent c4-c6 R 0.76 to 0.77).

The AI given the turns' context on the coding sets ($0.03): dev P 0.64 R 0.78 to P 0.69 R 0.84, held out no change
(P 0.62 R 0.74). Read by hand, most of what it says that the labels do not are defensible: "The discount is applied per
line ... would drift by a cent" linked to the issue the session is fixing (the labeller gave only the file); "Fails
one in three" linked to the owner's message that asked about the flaky test. On a coding session "which items is this
text about" and "which items does it refer to" part ways: the issue is what every text of the session is about. The
precision here measures that disagreement as much as the linker; two labellers' agreement is what would bound it.

So a second labeller (another agent, given the dev halves' texts, items, queues and actions, not the labels:
`bench/data/relabel/`, `bench/agree.py`) labelled them again. Scored as if it were a linker against the first:

| dev half | second labeller P / R / F1 | word methods P / R | with the AI (context) P / R |
|---|---|---|---|
| independent c1-c3 | 0.99 / 1.00 / 0.99 | 0.94 / 0.78 | 0.88 / 0.96 (round 4's answers) |
| independent coding k1-k3 | 0.79 / 0.87 / 0.83 | 0.67 / 0.54 | 0.59 / 0.86 |

On the general set two readers agree almost entirely, and the linker's misses are its own. On coding sessions two
careful readers disagree on one pair in five: about F1 0.83 is what any linker can be shown to reach there with labels
like these, and the AI's recall is already at the readers' (0.86 against 0.87); its precision is not (0.59 against
0.79).

### Round 8: the session's own words for an item

What a session calls a thing is learned from the session: the words of a text written just before a call on one item
(and naming no other) become that item's words for the rest of the session ("I'll add a failing case ... so the
rounding drift shows up" before the call on the totals test), and a later text saying two of them, one said of no
other item, refers to it (`learned`, 0.55).

Held out: coding R 0.53 to 0.58 (P 0.62 to 0.59), independent R 0.77 to 0.80 (P as before); my own sets lose a
little precision (agent5's unnamed pairs P 1.00 to 0.87: two false links). F1 up on both independent sets (coding
0.57 to 0.58, general 0.83 to 0.84).

### Round 9: Claude Code's own sessions, their calls' objects, the thinking margin, the correction designed

The coordinator: the coding regime first; link a text to the calls around it, and give files, tests and branches the
words a session uses; thinking links in the margin; the owner's correction; fresh live sets.

**Fresh live sets in the regime that matters.** Six sessions of real Claude Code on four made-up repositories (a
Python invoice ledger with a rounding bug, a Python notes CLI whose `--config` falls back silently and whose tests leak
an environment variable, a Go rate limiter with a race and a wrong status, a JavaScript markdown TOC whose links miss
the heading ids), each from the owner's kind of request ("Customers say discounted invoices are sometimes a cent off
... Commit when it's green"), and a loose follow-up ("does the export have the same problem?"). $0.47 in all. What
they show first: **Claude Code writes few texts** (19 assistant texts over the four held-out sessions, one per three
to six calls) and **does most of its reading and changing through Bash** (`cat`, `sed`, a python heredoc, `cat >`),
so ergostat's items for a session are mostly its test commands, todos and commits; a file is an item only when a
Read, Edit or Write touched it (claude_objects.py). What is not an item cannot be linked: "the money helper", "the
clamp helper", "the two format.js files" are files the session only `cat`'d.

**A real call's object as its item** (`chatlink/objects.py`). Before, a Claude Code call named no item (its
`file_path` is absolute; its command is not an id), so `cue` never fired on a real session. Now each call is on what
claude_objects.py names (the session's own key put in): on the held-out live coding set, P 0.77 R 0.18 became P 0.67
R 0.47.

**The words a session uses for its objects.**
- A test command's words are what it runs, not its runner (`go test ./internal/limiter/` is "internal limiter";
  `pytest tests/test_totals.py` is "totals"), and a test command written in a text (`` `go test ./...` passes``, "with
  tests (python3 -m unittest)") is that item (`alias`, 0.9; its runner alone, `` `go test` ``, the one item of that
  runner, 0.6). The owner's messages on the held-out live set: R 0.17 to 0.67.
- A thing said by its kind ("the tests", "this file", "the commit", "the plan"): the latest of that kind the session's
  calls were on (`coref`, 0.55), unless the text already names one of that kind.
- A result said first ("All 9 tests pass. Committing.", "Baseline is green. Now the limiter ..."): that sentence is
  about what was just run, though the text goes on to the next call; never about a todo just written down.

Held-out live coding: P 0.67 R 0.58 (from 0.77 / 0.18); dev 0.83 / 0.83. The independent coding set as before (held
out P 0.56 R 0.58, from 0.57 / 0.57); every other set unchanged.

**The narrow-AI linker on the live coding sets** ($0.02): alone P 0.87 R 0.84 held out, combined P 0.75 R 0.91. And
a change chosen on the dev rows: a link only the word methods found (`name`, `learned`, `coref`, `prior`), in a text
the AI was asked about and did not give, keeps 0.6 of its confidence (`ai.DOUBTED`). Held out with the AI: coding P
0.53 to 0.59 (R 0.85 to 0.83), independent P 0.84 to 0.86 (R 0.99), live coding P 0.69 to 0.75 (R 0.91), the prose
live runs 1.00 / 1.00; hard synthetic F1 the same (P 0.81 to 0.86, R 0.88 to 0.83).

**Real transcripts, counts only** (`bench/realstats.py`, now with every object kind, `--subagents`, and `--skip` to
leave the bench's own runs out). The owner's 300 newest top-level transcripts: 2 have objects, 2,697 assistant texts,
211 written just before a call on one object (88 files, 92 test commands, 31 commits); the call hidden, the words name
it 7.1% of the time (round 8, files only: 2%). 177 of the 211 are before the first call on that object: a reader
learns which file it is from the call. Subagents (292 transcripts, 3,695 texts): 691 such texts, 12.7% (files 18%,
tests 9%, commits 2%). With the calls shown, as the margin has them, 59% of the texts written straight after a call
are linked to that call's object (192 of 328; subagents 464 of 741). Of the owner's 7,380 thinking blocks, 6,249
carry no text (Claude Code keeps only their signature): a thinking link is possible on a resident's or an older
session's thinking only.

**Thinking links in the margin**: already drawn on main (chatnotes.referred matches a link's `thinking` index; the
Transcript draws a thinking's notes beside its folded line; tests/test_react_transcript.py checks it). Seen live
(the resident-agent example, the stand-in now writing a thinking block before a call, a rule's `think`):
`shots/agent-triage-light.png` and `-dark.png` in the round's scratchpad: "The draft history is the only copy;
anything that loses it outranks the PDF question." has `issue/2  refers to, name` and `issue/1  refers to, name`
beside its folded line. New here: the owner's correction can name a thinking (`"thinking": N`), as a message.

**The owner's correction: designed, not built** (below; `docs/bible/proposals/textlink-correct.md`). It needs a
write from the page; the events intake does not fit (it takes the state directory's token, which the page must not
hold, and records `source: push`, never the owner), so by the Bible's 4.2 it stops at the proposal.

**A second fresh held-out batch** (cc5: a Python stock store whose reservations race, haiku; cc6: a Rust word counter
with a `--json` flag to add, sonnet; $0.23), labelled before the linker ran, scored once with the linker above: P
0.61 R 0.58 (the first batch 0.67 / 0.58); with the AI 0.78 / 0.74, the AI alone 0.93 / 0.68. And one rule after it,
which leaves every row as it was: a commit's short sha written out (`` `53c768a` ``) is the commit item it begins.

**Two readers on the live coding sets.** A second labeller (another agent, given each session's texts, calls,
results and items, not my labels: `bench/data/relabel/cc-live.json`, `bench/agree.py`) agrees with mine at P 1.00 R
0.93 F1 0.96 over the 53 texts (either's doubtful items left out). Unlike the made-up coding set (F1 0.83), real
Claude Code sessions are read alike by two readers: the ceiling there is high, and the word methods (F1 about 0.62)
and the AI (about 0.84) are both well below it.

**Files a Bash command touched** (main's f0d7f27a9, while this round ran: claude_objects.py now makes a file an
object when a Bash command reads or changes it, `cat`, `sed -i`, a heredoc). `objects.py` reads those as the call's
items too. The bench's items are kept as they were made when the sets were labelled (a file only `cat`'d was no item
then, and its texts were labelled without it), so only the calls on those items gain: held-out live coding P 0.67 to
0.69, R 0.58 to 0.64 (the second batch R 0.58 to 0.63, P 0.61 to 0.60); dev P 0.83 to 0.71 (a `git add a b c &&
git commit` is on every file it adds). Tried and dropped: leaving a commit's files out of the text before it (dev back
to 0.83, held out F1 0.66 to 0.62).

**The live sets again, with those files as items** (`bench/data/v2/`, `labels/cc-live2.json`: the same transcripts,
their items made again with f0d7f27a9's claude_objects.py, my labels kept and each text read again for the new items
alone: "the money helper" is `ledger/money.py`, "the clamp helper" `internal/limiter/util.go`, "the plugins one"
`notes/plugins/config.py`, "the README's reserving section" `README.md`). Held out (cc1-cc6, 30 texts, 110 pairs):
words P 0.71 R 0.63; with the AI 0.78 / 0.93; the AI alone 0.91 / 0.80 ($0.03). Owner messages R 0.58.

**The same answer every run.** The board moved by 0.01 from run to run (Python's string hashing differs each run, and
a clause's candidates, and the order an item was last talked of in, were read from sets). Now the candidates are
weighed in one order and a text's items are taken as talked of in the order it says them; the board is the same every
run (the coding dev row reads 0.60 / 0.61 where a run said 0.59 to 0.61).

Tried and dropped: a todo written down beside other work (a TodoWrite with no text between) left out of the text
before them (held-out live R 0.56 to 0.53: labellers count the todo moved); a file's extension left out of its words
(coding dev P 0.61 to 0.59).

### Speed, on the page

With the margin reading `refers` on every transcript answer (p-chatobj's `chatnotes`), the model algebra's latency
test (`all | events | first 50 | as log`, 300 ms) went to 330 to 360 ms: each answer built the index of every item
again, and a clause saying a common word weighed hundreds of items against each other. Now the index is built once a
record state (its last seq), each item's full weight and each word's holders are counted when it is built, and a clause
is weighed against the 40 items it says most. The test passes again; the board is as it was but for the coding sets
(held out P 0.57 to 0.59, R 0.57 to 0.58).

## The hardest cases

From the sets above (`score.py --cases`), what still fails:

- **What a Claude Code session touched only through Bash** (live coding, round 9): "the money helper", "the clamp
  helper", "the two format.js files", `limiter.go` changed by a python heredoc: when the sets were labelled ergostat
  had no item for a file only `cat`'d or rewritten by a command, so nothing could be linked. Since f0d7f27a9 it has
  (claude_bash.py), and the v2 rows count it; what is left is a file named by its role ("the money helper" is found
  by `name` only when its path's words are said).
- **The file a behaviour lives in** (live coding, dev): "The current over-limit response is a 500" and "Refused
  requests now return 429" are about `internal/httpx/middleware.go`, which neither says nor shares a word with
  ("limit" is the limiter's). A reader knows it from the call that follows or from having read the file; only the AI
  links it.
- **The next file, before its first call** (real transcripts, counts): 177 of 211 texts written just before a call on
  one object come before any call on it ("Let me look at how the answer is built"); the call is what says which. With
  the calls shown the margin has it by `cue`; the words alone cannot.

- **Aggregates and nicknames in a summary** (independent, dev): "Round summary: closed the date bug and the typo,
  declined one dup, assigned three. Open: the mobile picker, login, accents, slow PDF." Five items, each by a one-word
  nickname; the word methods find none, the AI finds most. "The fixer's four bugs", "nine bugs waiting", "the oldest
  has waited nine turns" (live, prose): I labelled these doubtful; whether an aggregate refers to its members is a
  question for the owner (below).
- **The owner's loose words, when the item has left the list** (live, prose, held out): "Those two date problems,
  could they be one fix?" means issue/3 and issue/10, but the agent had declined issue/10 as a duplicate, so only
  issue/3 was in the fixer's list; "date" is also the calendar bug's word (issue/5). The linker said 3, 5 and 9.
- **A reference with no word of the item** (live, prose, held out): "I'll handle it with extra care as the owner asked"
  refers to the owner's message (charged monthly instead of yearly) and says none of its words; "the crash report"
  (issue/7) beside "big pasted pictures freezing the editor" (issue/12) is missed, since "crash" alone is said by both.
- **World knowledge** (hard synthetic): "the TLS renewal" for "certificate expires in 3 days", "the diacritics problem"
  for "Search ignores accented letters". Only the AI reads these.
- **Across turns, when the last turn did several things** (hard synthetic): "Same root cause as the ticket I handled
  last turn" after a turn that handled three: the linker gives the last two at 0.4, below what is shown.
- **Words that name an item, about no item** (hard synthetic, independent): "Memory looks normal on the rest of the
  fleet" (the search memory alert); "Tests pass" (before round 3, the change whose topic is tests).
- **The coding assistant's running commentary** (independent coding set): "Both pass now." (two tests), "Running the
  totals tests again." (a test file), "There are two utils.py files, src/cart and src/orders. The one that matters here
  is the orders one." (by folder). The words carry the reference only together with the calls around them.
- **Echo** (round 1, fixed): a claim is made of the very words of the status line that made it, so it matched better
  than the issue the line is about. Any item made from the agent's own words will do this; the list of such kinds
  (`ECHO`) has to grow with ergostat.

## The owner's correction (source d): design, and what is built

The owner corrects a link in the chat; the correction is recorded as an event and becomes truth, for the page and for
the bench.

- **The event** (built): `ergostat.textlink.corrected` about the session's item, data `{event, message, item, says:
  right | wrong}` (the latest for a text and an item wins). `chatlink.refers` applies it: a link said wrong is no
  longer given; one said right is given as `method: owner`, confidence 1, the only declared link. Recorded today with
  the existing CLI: `ergostat event --add ergostat.textlink.corrected --item session/... --data '{"event": "...",
  "message": 0, "item": "issue/3", "says": "wrong"}'`; `says: undo` takes back the latest word on that text and item
  (`chatlink.folded`). The bench reads them as source (d), scored apart (`chatlink.judged` sets each beside the method
  that made the link; `score.py` prints precision, of the links he judged those said right, and recall, of those said
  right those a method gave, overall and by method; `board.py` a line; `extract.py` keeps them with a session's
  events): none recorded in the bench's data yet.
- **The page** (built 2026-12-06 at the owner's yes: `docs/bible/proposals/textlink-correct.md`, an option on C18's
  notes, `notes: {shown: true, correct: true}`, and one action set `correct`, `POST /api/textlink/correct`; on an
  agent's *Its conversation* and a session's own page): in the margin, an inferred note keeps its words and gains two
  words of its own on hover or focus, `right · not this`; a correction redraws the note at once (said right: upright,
  "refers to, you said"; said wrong: gone, with "undo" in its place for the session). To add a link the words did not
  give: select words in the message, and the item search (the one the Query page has) names the item (not built:
  a larger thing, the CLI meanwhile). Mockup, a
  message with its margin, at 1280:

  ```
  FIXER-AI, AI AGENT
  This one is the same double-save problem as        issue/1  refers to, field
  Ana's draft report, so I'm declining it as a        issue/4  refers to, cue      right · not this
  duplicate.
  ▸ mcp__actions__decline issue/4                     issue/4  by id, its action
                                                        state  new → declined
  ```

  After "right" on issue/4: `issue/4  refers to, you said` (upright). After "not this" on issue/1: the line goes, and
  `undo` stands in its place until the page is left.
- **Not an Inbox decision.** Asking the owner to confirm doubtful links would fill the Inbox with questions he did not
  ask for (the owner: no approvals, decisions are what he answers); a correction is his to make when he reads a link
  he disagrees with, nothing waits on it.

## Spend

Live runs of the examples (each a copy, its own `ERGOSTAT_HOME` and VictoriaMetrics port, budget `daily: 0.9`), as
ergostat's budget or the transcript's priced turns say:

| run | example | model | prompt | spend |
|---|---|---|---|---|
| agent1 | resident-agent (12 reports, 2 owner messages) | haiku | protocol | $0.005 |
| agent2 | resident-agent | sonnet | protocol | $0.15 |
| agent3 | resident-agent (3 owner messages) | sonnet | protocol | $0.15 |
| agent4 | resident-agent (3 owner messages) | sonnet | prose | $0.13 |
| desk1 | resident-desk (5 tickets, a milestone) | sonnet | protocol | $0.24 |
| desk2 | resident-desk (5 other tickets) | sonnet | protocol | $0.15 |
| desk3 | resident-desk | sonnet | prose | $0.20 |
| qc1 | query-companion (3 looks, 2 remarks) | haiku, sonnet | its own | $0.05 |
| agent5 | resident-agent (9 new reports, 2 owner messages) | sonnet | prose | $0.13 |
| cc1 | Claude Code, invoice ledger (a follow-up) | sonnet | the owner's request | $0.21 |
| cc2 | Claude Code, notes CLI (a follow-up) | haiku | the owner's request | $0.03 |
| cc3 | Claude Code, Go rate limiter (a follow-up) | haiku | the owner's request | $0.02 |
| cc4 | Claude Code, markdown TOC (a follow-up) | sonnet | the owner's request | $0.19 |
| d1, d2 | Claude Code, ledger and rate limiter again (dev) | haiku | the owner's request | $0.02 |
| cc5 | Claude Code, stock reservations (a follow-up) | haiku | the owner's request | $0.02 |
| cc6 | Claude Code, Rust word counter (a follow-up) | sonnet | the owner's request | $0.21 |

The narrow-AI linker over the 14 bench sets, assistant texts and owner messages: $0.42, and $0.03 on the eight live
coding sets and $0.03 on their v2 (`bench/data/ai/spend.log`). In all, about $2.40.

## Next

- **The coding regime, continued**: the held-out live coding sets are small (30 texts); more live Claude Code runs (a
  haiku run costs about $0.02) on longer tasks, labelled before the linker runs (with the files Bash commands touch
  as items from the start).
- **A test as the session says it**: a test item is one command (`pytest tests/test_x.py -q`); a session talks of a
  test function ("`test_b` sets NOTES_EDITOR") that several commands run. Linked today through the command's words;
  a test function as an item of its own is claude_objects.py's to decide.
- **Run the AI linker on a session once it ends**, kept as events (`ergostat.textlink.linked`, one per session), so
  the margin shows its links without asking again, its model started and paid for through ergostat's budget as any AI
  block's is. It gives the most recall on what agents write (independent held out R 0.76 to 0.99; coding 0.53 to
  0.82), at the readers' own recall on the coding set; its precision is below theirs (0.59 against 0.79).
- **Build the correction in the margin** once the proposal is reviewed and decided
  (`docs/bible/proposals/textlink-correct.md`), so source (d) starts to count; then calibrate every method's
  confidence on the owner's own corrections rather than on my labels.
- **Aggregates and "about"**: ask the owner once whether "the fixer's four bugs" should link its four, and whether
  the issue a coding session works on is what every text of it is about (two readers disagreed on one pair in five).
- **More held-out live text**: every live set here except agent5 and cc1-cc4 has been read now.
- **Real transcripts, numbers only**: again after each change (`realstats.py --skip p-textlink`, top-level and
  `--subagents`); never their words.

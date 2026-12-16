# Where should this package be split? A research system, run as a control system

The code domain of [docs/proposals/research-as-control.md](../../docs/proposals/research-as-control.md): questions
about where a Python package should be split, answered the ACH way (Heuer's Analysis of Competing Hypotheses), with the
system reading its own evidence. The hypotheses are candidate splits of a package's modules; the documents are the
modules, each read by a tiny program; a cell rates one module against one split, mechanically; the leads are the
modules not read yet. The point is the stopping rule: the loop stops reading when what is left could not change the
answer, and a held-out check reads everything to say whether stopping early was right.

It is pointed at ergostat's own package, read-only (the folder named in `./package`: one line, a path; any Python
package works). There is **no AI** in it: every part is a program, a fold or a rule. Nothing is fetched over the
network.

## The questions and their hypotheses

`questions.jsonl`, one question a line: its words, its scope (a dotted package), whether only the files directly in it
count (`flat`), and the rules that propose its hypotheses.

| Question | Scope | Hypotheses (rules) |
|---|---|---|
| Where should ergostat/spec be split in two? | the 78 files of `ergostat/spec` | `prefix` (the largest name-prefix group apart: `item*`), `mincut` (inferred), `none` |
| Where should ergostat/query be split in two? | the 25 files of `ergostat/query` | `prefix` (none qualifies: no prefix has 3 members), `mincut`, `none` |
| Which of ergostat's top-level modules belong together (in two groups)? | the 76 files directly in `ergostat/` | `prefix` (`claude*`), `mincut`, `none` |
| Is ergostat/web separable from the engine, and how many call sites cross? | all 793 modules | `apart:ergostat.web`, `apart:ergostat.web,ergostat.cli`, `helpers:ergostat.web` (web with the modules only web is seen to use: inferred), `none` |

- **A split's measure** is its conductance on the uses read so far: the uses that cross it over the uses touching its
  smaller side (the textbook normalized cut), with one use's worth of doubt added (a side with nothing read measures
  0.5). 0 is two parts that never use each other; 1 is a smaller side whose every use crosses.
- **`none` (do not split)** measures `split-worth` (0.2): a split leads it only when at most 20% of its smaller side's
  uses cross.
- **`mincut`** is inferred, by one program on the graph read so far: a spectral sweep (the Fiedler vector by power
  iteration) and then single moves while they lower the measure, each side holding at least 10% of the uses. It is
  proposed again after every pass that read something, and says how far it moved (one less the Rand index of its old
  and new sides).
- **A use** is one reference in a module to a name from another module of the package (a call, an attribute, a name
  passed on), counted with `ast`; imports of other packages are left out.

## The parts

| Part | Materialization | One item is | Made by |
|---|---|---|---|
| Question | `question` (key `question`) | the question, its leader, margin, what is left, its verdict (a state) | the owner (`questions.jsonl`, `ask`) |
| What is due | `review` (key `question`) | whether a question's splits are due to be proposed again, or it is due to be ranked again (a state: `propose`, `rank`, `done`) | folds of reads, changes, listings and proposals |
| Hypothesis | `hypothesis` | one candidate split: the modules apart, its measure, crossing uses, ACH inconsistency, rank; `inferred` for `mincut` and `helpers` | `propose-splits` (a program), `rank` |
| Document | `module` (key `module`) | one `.py` file: its hash now, the hash read, its uses of other modules with counts; `stale` when its hash changed since it was read | `list-modules`, `read-module`, `git-changes` |
| Lead | `lead` | a module one question has not read (or that changed since), its threat and place | `rank` |
| Cell | `cell` | one module read, rated against one split: CC (at most 10% of its in-scope uses cross), C (at most half), I (more than half), II (90% or more), NA (no uses in the scope) | `rank` (mechanical) |

The verdicts are the question's states, worked out by the model from what `rank` says, never set by a program:

- **answered**: the margin (the runner-up's measure less the leader's) is at `margin-needed` (0.05) or over, and what is
  left could not close it: the threat of every module not read, added up, is under the margin, or no module left is
  worth reading;
- **contested**: under the margin with nothing left worth reading (or the leading inferred split still moving when
  nothing is left): it goes to the owner;
- **absent**: nothing read bears on it (no uses within the scope);
- **blocked**: the package cannot be read (`package-up` reads 0: the read block takes nothing new, and a failing run
  spends no attempt).

**A lead's threat** is how far reading that module is expected to move the margin: its uses (its lines times the uses
per line read so far, from a prior of 0.05 worth 2,000 lines) crossing each of the top two splits at the rate the
modules read on its side cross it (from even odds worth 50 uses), moved toward the share of the uses into it that cross
(a module on the boundary between the top two first); for a split inferred from what was read, which crosses little
there by construction, at even odds. A split with nothing read on its smaller side threatens 1 for every module there.
**What is left** is the sum of the threats, all against the leader, plus how far an inferred leader still moved. A lead
is **wanted** while what is left could close the margin and its own threat is at least `least-threat` (0.005), or the
leading split is still moving, or the question is under its margin; only the first `reads-per-pass` (4) by threat are
wanted at once (most imported first among equals), then the question is ranked again. This is crab-kb's rule (a gap is
worth filling only if it could change the leader), made cumulative and expected rather than per cell and worst case:
the per-cell worst case read nearly everything, and the per-cell expected case stopped after 4 to 8 modules and was
wrong (see *What I tried*).

## The loops

| Loop | Goal | Measures | Holds | Acts |
|---|---|---|---|---|
| Settle | `settled`, `leads-made` | questions researching; leads wanted | 0 | `read-module` reads the wanted leads, highest threat first, four at a time |
| Rank | `ranked-in`, `asked-ranked` | questions due a ranking (`review` in `rank`) | 0 | `rank`: cells, ACH inconsistency, each split's measure, the leader and margin, every lead's threat and place |
| Hypotheses | `hypotheses-current` | questions with modules read since their splits were proposed (`review` in `propose`) | 0 | `propose-splits` proposes them again (the mincut moves as more is read) |
| Freshness (the outer loop) | `fresh` | modules changed (git) since they were read | 0 | `git-changes` (every minute) says each changed file once per new content; the module turns `stale`, its lead is wanted again whatever its threat, it is read again, the margin moves, and an answered question reopens |
| Held-out check | `checked` | verdicts not yet checked against reading every module | 0 | `full-read` reads every module of the question's scope and measures its hypotheses, and the least-crossing split of the whole graph, on all of it |
| Agreement | `agrees` | of the verdicts checked, the share the full read does not give | 0 (±0.1) | the owner (a person block): look at the question, or change `margin-needed` or `least-threat` |
| Contested | `none-contested` | questions contested | 0 | the owner decides |

**Agreement**, the held-out check: an answered question agrees when its leader, measured on the whole graph, is within
`margin-needed` of the best split the full read finds (its own hypotheses, or the full graph's mincut: a candidate the
loop never proposed). So "as good as reading everything, by the question's own standard". A contested question agrees
when the full read leaves its best two within `margin-needed` too. The loop never reads the full read's result.

## The programs: one thing each

| Program | What it does | Run |
|---|---|---|
| `ask` | prints the owner's questions (`questions.jsonl`) | every 10 min |
| `list-modules` | lists every module of the package: its dotted name, file, git blob hash and lines (find, `git hash-object`) | daily |
| `git-changes` | lists the package's files changed since its last look (the commits since its mark, and edits not committed), each once per new content, naming the questions there are | every minute |
| `read-module` | one module, with `ast`: the package's modules it imports and how many times it uses a name from each | per lead wanted |
| `propose-splits` | one question's candidate splits on the graph read so far (prefix, subpackages apart, mincut, helpers, none) | per question, when modules were read for it |
| `rank` | one question: the measure of each split, the cells, the leader and margin, each lead's threat and place | per question, when something changed |
| `full-read` | held out: one question, every module of its scope read and measured | per verdict |
| `package-up` | 1 while the package can be read | every minute |

`splits.py` is what `propose-splits`, `rank` and `full-read` share (the scope, the graph, the measure, the mincut).
The deciding (which module next, when to stop, what a verdict is, when a lead is worth reading) is the model's: the
question's, review's and lead's states are `from:` expressions on the fields the programs print, with the parameters.

## Running it

Needs Python 3, `git`, `jq` and VictoriaMetrics.

```sh
cd examples/code-split
victoria-metrics -httpListenAddr=127.0.0.1:18951 -storageDataPath=/tmp/code-vm &
export ERGOSTAT_HOME=/tmp/code-home ERGOSTAT_METRICS_URL=http://127.0.0.1:18951
ergostat check && ergostat run --port 8982
ergostat item --materialization question     # the verdicts; hypothesis, lead, cell for the rest
```

To point it at another package, put its folder in `./package` and its questions in `questions.jsonl`.

## What a run showed

Run on 2026-12-15 against ergostat at `b5a60ba49` (793 modules, 238,000 lines), AI off, cost $0. One run is left going
on port 8982; the table is five more fresh runs, each from an empty record, to show how much a verdict depends on the
order the modules happen to be read in (four reads at once, so the order differs a little from run to run). Each run
reached all four verdicts in about 25 seconds: reading a module is a 30 ms `ast` parse, so here the stopping rule saves
reads, not time. It matters where a read is dear (an AI reader, a rate-limited API).

| Question | Verdict (5 runs) | Modules read | The answer | Held-out check (every module read) |
|---|---|---|---|---|
| Where should ergostat/query be split? | answered 5 of 5 | 12 of 25 each time | the AI drafting part apart: `assistant`, `drafter`, `pagedesigner`, `pagedrafter`, `previews`; **2 crossing uses** of 337 (measure 0.017 against 0.2 for not splitting; margin 0.18) | agrees 5 of 5: the full read's best split is the same five modules (Rand 1.0) |
| Is ergostat/web separable from the engine? | answered 5 of 5: **do not split** | 148 to 173 of 793 (75 to 81 for its own leads, the rest read for the other questions) | web/ apart measures 0.78: 78% of the uses touching web/ cross into the engine (570 crossing uses counted when it stopped). web/ and cli/ apart, 0.70; web/ with the modules only web/ is seen to use, 0.70 | agrees 5 of 5: in full, web/ apart crosses **684 uses** (measure 0.80), web/ and cli/ 1,740 (0.71) |
| Where should ergostat/spec be split? | **contested** 5 of 5 | 35 to 44 of 78 | its best split, the item and materialization folding layer apart (28 or 29 modules: `items`, `itemindex`, `itemgraph`, `modelitems`, `runitems`, `materializations`, `relations`, `handlers`, `changes`, `emit`, ...), measures 0.16 to 0.17 against 0.2 for not splitting: a margin of 0.035, under the 0.05 asked for. The `item*` prefix split measures 0.60 | agrees 5 of 5: in full the best split (29 modules, 199 crossing uses of 1,672) measures 0.175, and not splitting 0.2: contested too |
| Which top-level modules belong together? | answered 3, contested 2 | 24 to 41 of 76 | answered: a small group apart (`activity`, `blockdiagram`, `fold`, `marks`, `sensing`, and twice `session`, `sessionlog`), about 10 crossing uses; contested: a 33-module split read from only 24 modules, within 0.04 of the `claude*` prefix | agrees 3 of 5. The three answers measure 0.032 to 0.042 in full, within 0.01 of the full read's best (20 modules: the Claude Code session watchers, `claude_*`, `transcripts`, `chatnotes`, with `activity`, `blockdiagram`, `fold`, `marks`, `sensing`, `vclock`, ..., 17 crossing uses); the two contested runs stopped at 24 modules where the full read would answer (margin 0.11). The agreement goal went off, and the owner is asked |

So 18 of 20 verdicts agreed with reading everything, while reading about half of each small package and a fifth of the
whole. What the stopping rule saved, per run: 13 of 25 modules of query/, 34 to 43 of 78 of spec/, 35 to 52 of 76 at
the top level, and 620 to 645 of 793 for the web/ question.

**The answers, in words.** `ergostat/query` has a clean seam: the AI page-drafting modules use the query engine through
two references; split it there. `ergostat/web` is a thin layer, not a separable part: four fifths of the uses touching it cross to or from the engine, so moving it out would cut 684 uses. `ergostat/spec` has no seam worth cutting: its best split,
the item folding layer from the compiler and loader, still crosses a sixth of that layer's uses, close to the 20% at
which a split stops being worth it, and reading every file does not change that. The top-level files are a loose
forest (few uses between them); the one group that stands apart is the Claude Code session watchers.

### The outer loop: a commit reopens an answer

Run on a scratch clone of the repository (the same model, its `package` pointed at the clone), questions spec and query:

1. query/ answered after 12 of 25 modules (the drafting part apart, margin 0.194).
2. A commit added 30 uses of the engine to `drafter.py`. The loop had never read `drafter.py` (its threat was 0.003, under
   `least-threat`), so the change was seen (`module.changed`) and the question ranked again, but nothing was read: the
   answer stood. A change to a module the loop chose not to read is weighed only by its size.
3. A second commit added the same 30 uses to `pagedrafter.py`, which it had read. Within a minute `git-changes` said it,
   the module turned stale, was read again, and the margin fell from 0.194 to 0.109 (18 crossing uses); the question
   reopened, read 8 more modules (20 of 25), and settled **contested** at 0.039 (the drafting split now crosses 41 uses:
   0.161 against 0.2). The full read agrees: its best split is 0.18, within the margin of not splitting.

## What I tried first, and why it changed

The stopping rule is the whole point, and the first three were wrong in instructive ways:

| Rule | What happened |
|---|---|
| crab-kb's, per lead and worst case: a module is worth reading if all its uses crossing the leader could close the margin | read everything (78 of 78, 25 of 25): a worst case for each module is never small |
| the same, with every lead wanted at once | the reads ran ahead of the ranking (25 modules read between two rankings), so nothing was decided between reads |
| four reads a pass, per lead, worst case on an average module | stopped after 4 to 8 modules, and was wrong: query/ answered "do not split" from a mincut proposed on 4 modules |
| four a pass, **expected** change, **added up** over every module left, at even odds for a split inferred from what was read, and not while the inferred split still moves | the table above |

The hard case is the inferred split. A mincut fitted to the modules read crosses little there by construction, so its
measure on a partial read flatters it; the even odds for it, and waiting until it stops moving, are what keep it
honest, and the top-level question shows they are not always enough.

## What ergostat lacked

- **A `where:` on a computed field is not looked at again when an event changes the field without changing the
  item's state.** A stock counting `{materialization: question, where: {dirty: true}}` read 0 and a block taking
  `where: {dirty: true}` took nothing, while `ergostat item` showed `dirty: true` (after a broadcast `every()`, an
  `each(...)` and a plain keyed event alike). What is due is therefore a **state** of its own materialization
  (`review`: `propose`, `rank`, `done`), which is looked at.
- `ergostat item --materialization K --json -n N` lists at most 500 items (its `total` says 793); a program must use
  `$ERGOSTAT_READ items --all`.
- A parameter is a number, so the package's path is a file (`./package`), not a parameter.
- I did not add `uses: {modelling: ...}` (check's `no-modelling-loop`): the modelling loop is not what this example is
  about.

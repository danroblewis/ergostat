# A research knowledge base on Bay Area crabs, run as a control system

A small research base about San Francisco Bay Area crabs and sport crabbing, built from the brainstorm
[docs/research/knowledge-base-control-system.md](../../docs/research/knowledge-base-control-system.md) (design C, the
ACH workbench, with parts of A and B). It keeps itself answerable, sourced, fresh and free of duplicates, and holds its
competing hypotheses to the evidence, with **no AI**: its loops are rules written in the model and small
standard-library programs (BM25, MinHash, a citation check, half-lives, Heuer's ACH). One AI block, off by default,
drafts ACH cells; what it cost and whether it paid is below.

Everything it knows is folded from events (invariant 10). `corpus/` is the researcher's record as JSON lines, read by
one collector; `corpus-next/` is a second batch to add while it runs. It runs offline: nothing is fetched at run
time.

## The topic, the questions and the hypotheses

**Practical questions** (answered by BM25 over the notes and assertions): the Dungeness size and bag limit; whether
females may be kept; whether Dungeness may be taken inside the Bay; the season; crabbing from a public pier; rock
crab limits; trap rules; whether the "crab butter" is safe; when crabs mate; bait; and a few the base cannot answer
(the best time of day on Pacifica Pier; how long a trap's cotton destruct device takes to rot).

**Two questions with competing hypotheses**, analysed by ACH (Heuer's Analysis of Competing Hypotheses):

| Question | Hypotheses |
|---|---|
| What has mostly delayed or restricted the Bay Area sport Dungeness crab trap season since 2015? | H1 domoic acid above the action level (an algal bloom); H2 whale and sea turtle entanglement risk; H3 crab too low in meat fill (quality testing); H4 too few crabs; H5 a price dispute |
| What best explains the big year-to-year swings in central California Dungeness catches? | H1 ocean conditions in the larval stage (currents, upwelling, the spring transition); H2 fishing pressure; H3 algal-bloom closures; H4 conditions in the San Francisco Bay nursery |

The research behind them (December 2026) found what I did not expect: "Zone 3" is a whale-entanglement zone, not a
season zone; sport trap restrictions for whales began in 2021-22, and every season since has opened with traps held
back off the Bay Area; domoic acid closed the Bay Area's sport season only once, in 2015-16; meat-fill testing applies
only to the commercial opener; California, unlike Oregon, lets sport crabbers keep legal-size females; Dungeness may
not be taken inside San Francisco or San Pablo Bay (since 1978); and Oregon's larval counts predict California's
commercial catch four years ahead to within about 12%.

## The corpus

| | Batch one (`corpus/`) | Batch two (`corpus-next/`) |
|---|---|---|
| Sources (primary or secondary, each with a short summary in my words and short exact quotes) | 33 | 19 |
| Assertions (one checkable statement each, with the quote it rests on from each source) | 61 | 30 |
| Atomic notes (Zettelkasten: a title, a topic, its sources, one idea in 40 to 600 characters) | 22 | 5 (one a near-duplicate) |
| Questions | 15 (2 ACH) | 2 |
| ACH: hypotheses, evidence items, rated cells | 9, 15, 66 | 0, 14, 67 |
| The owner's own events | | 3 rejected answers, 1 re-verified assertion |

The sources are agencies (CDFW's regulations, news releases and Whale Safe Fisheries pages; OEHHA; the California
Code of Regulations, Title 14, sections 29.80 and 29.85), papers (Shanks & Roegner 2007, McCabe et al. 2016, Santora
et al. 2020, Holland & Leonard 2020, Higgins et al. 1997, Dewees et al. 2004), CDFG's Fish Bulletin 172 (1983), a
Pacific Fishery Management Council review, NOAA, ODFW, and a few news stories (secondary). An AI research session
gathered them with web search: quotes from PDFs and paper abstracts were copied from their text; quotes from web pages
came through a fetch tool and were not checked character by character; three facts rest on search snippets only.
Every quote is short; no page is copied. One assertion is a planted misquote (chicken-neck bait), there to be caught.

## Running it

```sh
cp -R examples/crab-kb /tmp/crab-kb && cd /tmp/crab-kb
victoria-metrics -storageDataPath=/tmp/crab-vm -retentionPeriod=100y -httpListenAddr=127.0.0.1:18447 &
export ERGOSTAT_HOME=/tmp/crab-home ERGOSTAT_METRICS_URL=http://127.0.0.1:18447
uv run --project /path/to/ergostat ergostat run --foreground --port 18797
# ten minutes or more later, the second batch: new research arriving
cp corpus-next/*.jsonl corpus/
```

Open the page's **Research** dashboard (`/research`) and any hypothesis's page (`/item/hypothesis/...`). Start over
with `ergostat reset --yes` and `rm -rf .state` (the collector's place in each file). Its own state folder and
VictoriaMetrics, never the ones you use.

## The loops

Every one runs on a rule or a program. The control system: 15 stocks, 33 flows, 12 goals, each closed by a loop
(`ergostat check`: 12 of 12), in three systems (library, answers, ach) and the research queue between them.

| Loop | Measures (sensor) | Holds | Acts (rung) |
|---|---|---|---|
| Linking | notes not yet linked | 0 | `linker` (program): BM25 nearest notes, written as `similar` (inferred, kept apart from the links the researcher wrote), and the note template checked |
| Citation integrity | assertions not checked; resting on secondary sources only; with a broken citation | 0 each | `cite-check` (program): every source in the base, every quote found in its source, no source dated after the assertion was written; opens "find a primary" research, closes it when one comes |
| Freshness | assertions past their kind's half-life (advisories 30 days, regulations and management a year, practice three years, biology fifty) | 0 (±1) | `freshness` (program, every 5 min) ages them; `reverify-wanted` (rule) opens a re-verify; `cite-check` closes it on the re-verified assertion |
| Duplicates | near-duplicate notes waiting | 0 | `dedupe` (program): MinHash, 128 hashes over word 3-shingles, LSH in 32 bands, proposes at estimated Jaccard 0.5; `merge-quietly` (rule, `after: 10m`) merges into the survivor unless the owner kept them apart |
| Answering | questions not matched; questions waiting for research | 0 | `matcher` (program, BM25 k1 1.2, b 0.75) answers at or over the threshold, else opens research; `rematcher` (program, **level trigger**: once the live notes rise by 2) tries the waiting ones again; `accept-quietly` (rule, `after: 10m`) accepts an answer the owner has not rejected |
| Honest matching | answers the owner marked wrong that stand unreplaced | ≤ 1 | **`adapt:`** (integral action, a step per rejection) raises the BM25 threshold `match-threshold`, read by the matcher as `${match-threshold}`; a rejected answer is never offered again for that question |
| ACH coverage | empty cells that could change which hypothesis leads | 0 | `ach` (program, every minute) ranks and opens a research item for each; the researcher rates the cell |
| ACH robustness | evidence the ranking turns on, not re-verified | 0 | `ach`: sensitivity analysis opens a re-verify item; closed by a re-verification, a second primary source, or the ranking no longer turning on it |
| Research | (the goals above) | | `research`, the owner, a person: rates cells, finds primaries, re-verifies, records it in `corpus/` |

## ACH, in plain words

A **question** has several **hypotheses**, competing answers, ideally exclusive, the unlikely ones included. Each
**evidence item** rests on an assertion, and so on its sources. Each **cell** rates one evidence item against one
hypothesis: CC (strongly consistent), C, N (neutral), I (inconsistent), II (strongly inconsistent), or NA. The four
are separate materializations (`question`, `hypothesis`, `evidence`, `cell`), related by their fields.

- **Ranking by least inconsistency.** Evidence that fits a hypothesis proves little, since it may fit others too; what
  eliminates is evidence that does not fit. A hypothesis's inconsistency is the sum, over the diagnostic evidence, of
  1 for each I and 2 for each II, times the evidence's credibility (1 with a primary source, 0.7 when stale, 0.5 with
  secondary sources only, 0 when its citation is broken). Least inconsistent leads.
- **Diagnosticity** of an evidence item is how far apart its ratings are across the hypotheses (highest minus lowest).
  Evidence consistent with every hypothesis has diagnosticity 0 and does not rank (here: the Bay's unexplained crab
  catches of 2013 and 2016).
- **Sensitivity.** Take each evidence item away in turn; if the leader changes, the ranking turns on it, and it is
  re-verified.
- **The control loop.** The stock is the high-value empty cells: only the leader can lose its place (an I or II adds
  to its inconsistency), so an empty cell is high value when rating it II could take the leader past the runner-up,
  or when the top two are tied. Each becomes a research item valued 2 × credibility / (margin + 0.5); the goal holds
  the stock at 0; the researcher fills the most valuable first; the ranking updates; a gap that can no longer change
  the leader is dropped. A question is answered while its leader holds: a margin of at least 1, no high-value gap, no
  critical evidence left to re-verify.

A small worked matrix, the trap-season question after the first batch (first five rows):

| Evidence | H1 domoic | H2 whales | H3 meat fill | H4 few crabs | H5 price | Diagnosticity | Credibility |
|---|---|---|---|---|---|---|---|
| Nov 2015: CDPH warned against eating crab for domoic acid | CC | I | I | I | I | 3 | 1 |
| 2015-16: the season opened in March, not November | CC | I | N | I | N | 3 | 1 |
| 2022-23: sport traps opened restricted statewide for whales | I | CC | I | I | I | 3 | 1 |
| 2018: domoic acid delayed only commercial crab in the north | I | N | N | N | N | 1 | 0.5 |
| 2015-16: the domoic delay pushed fishing into whale season | – | CC | N | N | N | 2 | 1 |
| **Inconsistency** (all eight rows) | **1.5** | 2.5 | 4.5 | 3.5 | 3 | | |

H1 leads by 1. The empty cell (H1, the 2015-16 delay pushing fishing into whale season) could take H1 past H2 if it
were II, so it is a research item. Without the 2015 advisory H2 would lead: that evidence is critical, and a
re-verify item is opened for it. The second batch brings the 2022 to 2026 seasons, each a trap restriction for whales
(I for H1, CC for H2), and H2 leads, domoic acid 4.7 behind.

## What you would ask it, and what it shows

- **"Why is whale risk ranked first?"** The hypothesis's page (`/item/hypothesis/what-holds-traps-back--h2-whales`)
  goes down the chain: its rank and state, each with the `ach` run that set it (`lineage`, `set in`); its cells,
  inconsistent first; the evidence they rate, with diagnosticity, credibility and whether the ranking turns on it; the
  assertions that evidence rests on, with their state and primary and secondary counts; and their sources, with
  publisher, kind, date and URL. All six panels are model queries (`follow hypothesis_of | follow evidence | follow
  assertion | follow sources`).
- **"What can't it answer yet, and what should I research next?"** The Research dashboard: unanswered questions, the
  research wanted with its value (the high-value ACH cells first), the matrices, the flags.
- **"Which claims should I not trust?"** The Flags panel: secondary-only, broken, and stale assertions, each with why.

## What a replay shows

`tests/test_crab_kb_example.py` replays both batches on a virtual clock (`ergostat run --replay`, batch two 20 minutes
in), no network and no AI, in about 90 seconds, and checks:

- the leader of the trap-season question is H1 (domoic acid) after batch one and H2 (whales) after batch two; the
  catch question's is H1 (ocean conditions) throughout;
- 12 assertions flagged: 6 secondary-only, 1 broken (the planted misquote), 5 past their half-life (the test pins
  today's date with `KB_NOW`, so this holds on any later day); the duplicate note
  merged; every note linked and every assertion checked;
- the owner's three rejections raise the BM25 threshold from 3 to 5.4, and "how often must I check my crab trap?" is
  rematched to the 9-day trap rule (its first answer was the hoop-net rule); the two questions the base cannot answer
  stay researching;
- research of every kind opened, and closed: the bait question answered by the new bait note, the 2015 advisory's
  sensitivity re-verify closed, a high-value cell rated.

## The live run (2026-12-04, AI off)

A copy of this folder, its own `ERGOSTAT_HOME` and VictoriaMetrics, no AI; batch two copied in at 10 minutes.
Times from the start (04:46).

| When | What the loops did |
|---|---|
| 0 to 2 min | The collector read batch one (33 sources, 61 assertions, 22 notes, 15 questions, 9 hypotheses, 15 evidence items, 66 cells). `cite-check` passed 57 assertions (a primary source, the quote found), flagged 3 as secondary-only (each opening "find a primary" research) and 1 broken (the planted misquote: "the quoted words are not in the source"). `linker` linked all 22 notes. `matcher` answered 13 of the 13 practical questions at BM25 ≥ 3 (one of them wrongly: below); the 2 ACH questions went to research. |
| 1 to 2 min | `ach` ranked both matrices. Trap season: **H1 domoic acid leads**, inconsistency 1.5 against H2 whales 2.5. Catch: H1 ocean and H4 nursery tie at 0 (H1 leads, tested against more evidence). Two high-value empty cells opened as research (one each question, valued 4 and 1.33), and one sensitivity item: without the 2015 advisory, H2 would lead. (Three more sensitivity items opened and closed in the first minute, while assertions were still unchecked and counted at half credibility.) |
| 5 min | `freshness` aged 5 assertions past their half-life (two domoic-acid advisories at 30 days, the 2025 trap-validation price, the 2024 meat-fill policy, a 2004 estimate); the rule opened a re-verify for each. |
| 10 min | `accept-quietly` accepted the 13 answers nobody had rejected. |
| 10 min | **Batch two** (19 sources, 30 assertions, 5 notes, 2 questions, 14 evidence items, 67 cells, and the owner's 3 rejections and 1 re-verification). |
| 10 min, within 30 s | The three rejections stepped `match-threshold` from 3 to **7.8** at once (below). `ach` re-ranked: **H2 whales now leads**, 2.5 against domoic acid's 7.2, with no high-value gap and nothing the ranking turns on, so both ACH questions were answered; both cell gaps and the sensitivity item closed. The re-verified action-level assertion checked out and its re-verify closed. The two new questions were answered (8.0 and 17.0, over 7.8). |
| 12 min | `dedupe` proposed the rewritten "Keeping a Dungeness crab" note as a duplicate of the first (estimated Jaccard 0.75); `merge-quietly` merged it ten minutes later. |
| 23 min | 12 goals: 7 met; stuck are the four waiting on the researcher (6 secondary-only assertions, 1 broken, 5 stale, 3 questions it cannot answer) and `matching-honest` (3 rejected answers stand). 18 research items opened, 7 closed, 11 wanting the researcher: 6 primary sources, 5 re-verifies. about 1,600 events, about 200 program runs, $0 of AI. |

What the live run showed that the replay did not (both fixed in the committed example, the replay test covering
them):

- **A misquote answered a question.** "What bait works best for crab?" was matched (BM25 11.6) to the chicken-neck
  assertion before `cite-check` had marked it broken, and accepted by policy ten minutes later. The matcher now reads
  only assertions the citation check has passed (or found secondary-only, or stale).
- **A burst steps an integral hard.** The owner's three rejections arrived together; the `adapt:` integral took three
  steps at the full error, 3 to 7.8, where the serial replay took them one at a time, 3 to 5.4. At 7.8 the right
  answer to "how often must I check my crab trap?" (the 9-day trap rule, 5.6) cannot match, so it stayed unanswered.
  The threshold is now capped at 5.5, the ceiling this corpus's scores support.

## The AI block (off by default)

`ai.yaml` holds one `ai` block, `cell-drafter` (haiku, no tools, no search, `budget: {daily: 2, max-cost: 0.05}`). It
takes a high-value empty ACH cell's research item and drafts the rating from the brief the `ach` program put on it
(the question, the hypothesis, the evidence, the assertion and its quotes). Turn it on with `include: [ai.yaml]` in
`ergostat.yaml`.

I ran it four times on batch one (its two high-value cells), each briefly, in its own copy, home and
VictoriaMetrics, with haiku (Claude Code 2.1.333):

| Run | Drafts | Sessions | Cost | What happened |
|---|---|---|---|---|
| 1 | 2 cells | 6 | $0.0078 | each cell drafted three times: a lease bug (below) |
| 2 | 2 cells | 6 | $0.0073 | the same, with `ach` fixed but not the materialization's guard |
| 3 | 2 cells | 2 | $0.0022 | clean; but the half-weight draft closed the gap, so the trap-season question counted as answered with domoic acid leading, the answer batch two overturns, and the policy would have accepted it |
| 4 | 2 cells | 2 | $0.0022 | with drafts no longer settling a question: both questions stay open until the researcher rates the cells |

**$0.0195 in all, 16 drafts, $0.0011 to $0.0016 a draft.** Against the researcher's own ratings (the ones batch two
records), the domoic-acid cell was drafted C 7 times of 8 (agreeing; once CC); the nursery cell I 4 times and N 4
times (the researcher's is I). So 11 of 16 drafts agreed: **about $0.0018 for each draft that agreed.** Each draft
cited its quote and gave a reason worth reading.

**Did it pay?** In money, trivially: a year of drafting every high-value cell would cost cents. In use, no, not as
first built: a cheap, fluent draft at half weight was enough to close a gap and let a question be "answered" on
thin evidence, the failure the brainstorm warned of (AI items must count toward nothing until confirmed). With that
fixed it is a fair helper, one rating a cell for the researcher to confirm, a second opinion that disagreed in a third
of cases. It does not replace the judgment ACH depends on, and it is off by default. The AI that cost most here was
the research session that gathered the corpus (an AI agent with web search, outside ergostat and not metered by it).

## Which brainstorm ideas worked, and which I dropped

**Worked, and kept:**

- **Questions as items, unanswered questions as the driving stock** (rank 1): the answering loop and its research.
- **Every assertion names its sources, checked by a program** (rank 3): the quote must be in the source, the source in
  the base and not dated after the assertion was written. It caught the planted misquote, and found 6 assertions that
  rest on secondary sources only, each now a research item. The quote check needs quotes stored with each source; with
  them it costs nothing.
- **Freshness by half-life per kind** (rank 4): 5 flagged, each a re-verify; a re-verification closes it.
- **MinHash dedupe with a policy decision after a quiet spell** (rank 7): one real near-duplicate found (0.75), none
  false; `after: 10m` is the owner's window to keep them apart. The owner never has to approve.
- **The ACH matrix as items, research ordered by how much a cell could change the ranking** (rank 9, design C): the
  heart of it. Heuer's inconsistency count with credibility weights, diagnosticity, a sensitivity check, and
  value-of-information on the empty cells, all in one 200-line program. The ranking moved as evidence came, for the
  right reasons, and the trace from a hypothesis to its sources is six model queries.
- **`adapt:` on the match threshold** (L16), on the owner's rejections: it works, with the caveats above.
- **Rules where a rule does** (`type: emit` with `after:`, a level trigger on the live notes): no program for "open a
  re-verify", "accept after 10 minutes", "merge after 10 minutes", "match again when notes arrive".
- **AI only behind a cheap screen, capped, priced per use** (rank 6): the screen is the value of information; the
  AI saw only the two cells that could change a ranking, never the open web.

**Dropped, and why:**

- **Votes and Wilson-score ranking** (rank 8): one researcher, no voters. The owner's rejections did the work of
  down-votes for matching.
- **Demand-weighted coverage, entropy, capture-recapture** (ranks 5, 13): a few dozen questions in one topic give
  the divergence nothing to measure. Worth it with hundreds of questions over many topics.
- **Synthesis articles by AI** (L12): nothing here needs an article; the notes are short and the questions specific.
- **Retrieval recipes raced with `champion:`** (rank 10): too few questions with known answers to race on. The
  rejections are the start of such a set.
- **Brier scoring of predictions** (rank 12): the catch question has a natural one (the larval index predicts the
  catch four years ahead); left for a longer run.
- **The Supervisor or a resident**: nothing here needs judgment between events.
- **The modelling loop** (`use: modelling`): `check` asks for it; left out to keep the example quiet and AI-free.

## What ergostat lacked

- **No component draws a crosstab.** The ACH matrix is a table of evidence rows with columns of hypotheses; no
  component draws a text crosstab (`heatmap` wants numbers on its axes, `as pivot` needs a measure and lists one cell
  a row). The `ach` program writes each row's ratings as one text field (`H1 CC · H2 I · ...`), which reads well but is
  a workaround. A matrix rendering would be a Design Bible proposal for the owner, not built here.
- **A `share:` goal is too slow for a step per event.** `share:` is SQL read once a minute, so an `adapt:` stepping
  `each:` rejection reads the share from before it and steps by zero; I held a live count of standing false matches
  instead. And an integral stepping on a burst of events takes each step at the burst's full error (3 to 7.8 at once).
- **A guard on a taken item reads `leased`.** An event's value that tests `item.state == 'wanted'` sees `leased` while
  a run holds the item, so the run's own move was ignored, the item retried until it was a dead letter, and the AI
  billed three times. Easy to get wrong; I got it wrong twice. Something that warns would help (a `check` finding when
  a guard names a state a block takes from).
- **Programs read the base through the CLI.** Each run calls `ergostat item --materialization P --json` for each materialization
  it needs (about a second a run here); a run of `ach` reads six. Fine at a hundred items; at thousands an index or a
  query a program can ask cheaply would matter. There is no ranked search (BM25 is the example's own), as the
  brainstorm said.
- **An answer is not re-checked when what it rests on breaks.** An accepted answer whose assertion later fails its
  citation check stays accepted; a rule that reopens it would need the answer's assertions to emit a change, which a
  materialization cannot see across items (`emit:` is per item).
- **Time-travel on listings.** `ergostat item --at` did not apply to the `--materialization --json` listing; the test reads
  the ranking before batch two from the `kb.hypothesis.ranked` events instead.
- **The Blocks diagram is dense** at 12 loops with one person block serving seven goals; readable by system, not whole.
- **Who wrote it.** The researcher's events arrive through the collector, so `lineage` says the corpus's fields were
  set by `corpus` (a program), not the person who wrote them.
